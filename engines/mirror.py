import re
from datetime import UTC, datetime
from pathlib import Path
from textwrap import shorten

from pydantic import ValidationError

from engines.decision import DecisionEngine
from engines.identity import list_attributes
from engines.memory import MemoryEngine
from llm import LLM, ProviderError
from prompts.mirror import SYSTEM, user_prompt
from schemas.decision import AXES
from schemas.identity import Category
from schemas.mirror import Draft, Evidence, MirrorInput, MirrorResult, Mode
from services.retrieval import IndexUnavailable
from engines.personality import PersonalityEngine, copies_example

PRIORITY_CATEGORIES = {
    Category.VALUES,
    Category.BELIEFS,
    Category.PERSONAL_PRIORITIES,
    Category.NON_NEGOTIABLE_PRINCIPLES,
    Category.SHORT_TERM_GOALS,
    Category.LONG_TERM_GOALS,
}

FOLLOW_UP = {
    Mode.DO: "What did you do the last time you faced a similar situation, and why?",
    Mode.THINK: "What part of this situation would matter most to you, and why?",
    Mode.SAY: "How would you start a reply to this person in your own words?",
    Mode.CHOOSE: "What options are you weighing, and what would make one worth choosing?",
    Mode.REACT: "How did you feel or respond the last time something similar happened?",
}

STOP_WORDS = set((
    "what when where which would could should have this that their there they your with from "
    "about into just than then some more most were been will make might example"
).split())


def terms(text: str) -> set[str]:
    return {
        token.removesuffix("s")
        for token in re.findall(r"[^\W\d_]{4,}", text.casefold())
        if token not in STOP_WORDS
    }


def keyword_rank(scenario: str, records: list[Evidence]) -> list[Evidence]:
    query = terms(scenario)
    scores = [
        (len(query & terms(f"{record.title} {record.excerpt}")), record)
        for record in records
    ]
    scores.sort(key=lambda entry: entry[0], reverse=True)
    return [record for score, record in scores if score]


def memory_evidence(item: dict) -> Evidence:
    return Evidence(
        id=f"memory:{item['id']}",
        kind="memory",
        title=f"{item['kind'].replace('_', ' ').title()} memory",
        excerpt=shorten(item["content"], width=750, placeholder=" …"),
    )


class MirrorEngine:
    def __init__(
        self, path: Path, memory: MemoryEngine, decisions: DecisionEngine,
        personality: PersonalityEngine | None = None,
    ):
        self.path = path
        self.memory = memory
        self.decisions = decisions
        self.personality = personality

    def rank(self, scenario: str, records: list[Evidence]) -> tuple[list[Evidence], bool]:
        if not records:
            return [], False

        try:
            query, *vectors = self.memory.index.encoder.encode(
                [scenario] + [f"{item.title} {item.excerpt}" for item in records]
            )
            scored = [
                (sum(a * b for a, b in zip(query, vector)), record)
                for record, vector in zip(records, vectors, strict=True)
            ]
        except Exception:
            return keyword_rank(scenario, records), True

        scored.sort(key=lambda entry: entry[0], reverse=True)
        return [item for score, item in scored if score >= 0.28], False

    def retrieve(self, scenario: str) -> tuple[list[Evidence], str | None]:
        identity = [
            Evidence(
                id=f"identity:{item.category.value}",
                kind="identity",
                title=item.category.value.replace("_", " ").title(),
                excerpt=shorten(item.value, width=750, placeholder=" …"),
                priorities=[item.value[:250]] if item.category in PRIORITY_CATEGORIES else [],
            )
            for item in list_attributes(self.path)
            if item.confirmation_status == "confirmed"
        ]

        journal = []
        for item in self.decisions.list():
            lines = [
                f"Situation: {item.situation[:240]}",
                f"Choice: {item.selected_option}",
                f"Stated reason: {item.reasons[:300]}",
            ]
            if item.emotional_factors:
                lines.append(f"Stated emotions: {item.emotional_factors[:160]}")
            if item.tradeoffs:
                lines.append(f"Trade-offs: {', '.join(item.tradeoffs)[:160]}")

            journal.append(Evidence(
                id=f"decision:{item.id}",
                kind="decision",
                title="Decision journal",
                excerpt="\n".join(lines),
                priorities=[text[:150] for text in item.priorities[:4]],
            ))

        ranked, fallback = self.rank(scenario, identity + journal)
        profile = [item for item in ranked if item.kind == "identity"][:3]
        decisions = [item for item in ranked if item.kind == "decision"][:3]

        try:
            memories = [
                memory_evidence(item)
                for item in self.memory.list_memories(query=scenario, include_conflicts=False)
            ]
        except IndexUnavailable:
            fallback = True
            today = datetime.now(UTC).date().isoformat()
            available = [
                memory_evidence(item)
                for item in self.memory.list_memories(status="confirmed", include_conflicts=False)
                if (not item["valid_from"] or item["valid_from"] <= today)
                and (not item["valid_until"] or item["valid_until"] >= today)
            ]
            memories = keyword_rank(scenario, available)[:4]

        selected_ids = {item.id for item in decisions}
        patterns = []
        for pattern in self.decisions.report().patterns:
            label, left, right = AXES[pattern.axis]
            linked = any(
                f"decision:{item.decision_id}" in selected_ids for item in pattern.evidence
            )
            correction_matches = bool(
                pattern.correction and terms(scenario) & terms(pattern.correction)
            )
            if not (linked or correction_matches):
                continue
            if pattern.status != "emerging" and not pattern.correction:
                continue

            lines = []
            if pattern.correction:
                lines.append(f"User's interpretation: {pattern.correction[:430]}")
            if pattern.status == "emerging":
                preference = left if pattern.tendency == "left" else right
                count = pattern.counts[pattern.tendency]
                total = sum(pattern.counts.values())
                lines.append(f"Recorded tendency: {preference} ({count} of {total} tagged decisions).")

            patterns.append(Evidence(
                id=f"pattern:{pattern.axis.value}",
                kind="pattern",
                title=label,
                excerpt="\n".join(lines),
            ))

        note = (
            "Keyword matching was used for some evidence because local semantic retrieval was unavailable."
            if fallback else None
        )
        return profile + decisions + memories + patterns[:2], note

    def simulate(self, item: MirrorInput, llm: LLM, require_consent: bool) -> MirrorResult:
        evidence, note = self.retrieve(item.scenario)

        if not evidence:
            return MirrorResult(
                mode=item.mode,
                status="insufficient_evidence",
                confidence="insufficient",
                missing_information=["A relevant confirmed memory, profile attribute, or journal entry."],
                follow_up=FOLLOW_UP[item.mode],
                retrieval_note=note,
            )

        if require_consent and not item.send_to_provider:
            raise ProviderError(
                403, "Allow sending this scenario and selected evidence to your generation provider."
            )

        citation_map = {f"E{index}": record for index, record in enumerate(evidence, 1)}
        style = None
        if item.mode == Mode.SAY and item.style_context and self.personality is not None:
            style = self.personality.style_context(item.style_context, item.include_style_examples)

        raw = llm.complete(
            user_prompt(item, citation_map, style),
            system=SYSTEM,
            max_completion_tokens=1000,
            json_object=True,
        )

        fenced = re.fullmatch(
            r"```(?:json)?\s*(.+?)\s*```", raw.strip(), re.DOTALL | re.IGNORECASE
        )
        try:
            draft = Draft.model_validate_json(fenced.group(1) if fenced else raw)
        except ValidationError as exc:
            raise ProviderError(
                502, "The model did not return a usable Mirror result. Try a model with JSON support."
            ) from exc

        if style and style.get("sample_excerpts"):
            shown = " ".join(filter(None, [
                draft.perspective, draft.likely_response, draft.basis,
                draft.follow_up, *draft.missing_information,
            ]))
            if copies_example(shown, style["sample_excerpts"]):
                raise ProviderError(
                    502, "The model repeated a writing sample. Try again with excerpts disabled."
                )

        try:
            citations = [citation_map[key] for key in dict.fromkeys(draft.citation_ids)]
        except KeyError as exc:
            raise ProviderError(
                502, "The model cited a record that was not retrieved. Try the simulation again."
            ) from exc

        perspective = draft.perspective
        if item.mode == Mode.THINK and perspective is None:
            perspective = draft.likely_response

        grounded = bool(perspective and draft.likely_response and draft.basis and citations)
        confidence = "insufficient"
        if grounded:
            kinds = {record.kind for record in citations if record.kind != "pattern"}
            distinct = {record.excerpt.casefold().strip() for record in citations}
            confidence = (
                "moderate" if len(kinds) >= 2 and len(distinct) >= 2
                and not draft.material_uncertainty else "low"
            )

        priorities = list(dict.fromkeys(
            value for record in citations for value in record.priorities
        ))
        missing = draft.missing_information
        if not grounded and not missing:
            missing = ["More specific personal evidence for this situation."]

        follow_up = draft.follow_up
        if follow_up and not follow_up.endswith("?"):
            follow_up = None
        if not grounded and not follow_up:
            follow_up = FOLLOW_UP[item.mode]

        return MirrorResult(
            mode=item.mode,
            situation_type=draft.situation_type,
            status="prediction" if grounded else "insufficient_evidence",
            perspective=perspective if grounded else None,
            likely_response=draft.likely_response if grounded else None,
            basis=draft.basis if grounded else None,
            evidence=citations,
            values_and_priorities=priorities,
            confidence=confidence,
            missing_information=missing,
            follow_up=follow_up,
            retrieval_note=note,
        )