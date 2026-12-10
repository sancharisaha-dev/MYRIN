import httpx
import streamlit as st

from schemas.decision import AXES, Axis

DETAILS = {
    "risk_considerations": "Risks you considered",
    "emotional_factors": "Feelings that affected your choice",
    "outcome": "What happened afterward",
    "lessons_learned": "What you learned",
}


def request(base_url, method, path, data=None):
    try:
        response = httpx.request(method, f"{base_url}{path}", json=data, timeout=10.0)
        if response.status_code == 204:
            return True

        body = response.json()
        if response.is_success:
            return body

        detail = body.get("detail", "Could not save or load the decision.")
        if isinstance(detail, list):
            for issue in detail:
                field = " / ".join(str(part) for part in issue["loc"][1:])
                st.error(f"{field} · {issue['msg']}" if field else issue["msg"])
        else:
            st.error(detail)
    except (httpx.RequestError, ValueError):
        st.error("The Decision Lab API did not return a usable response.")
    return None


def saved(message):
    st.session_state["decision_notice"] = message
    st.rerun()


def lines(value):
    return [line.strip() for line in value.splitlines() if line.strip()]


def journal(base_url):
    records = request(base_url, "GET", "/decisions")
    if records is None:
        return

    by_id = {record["id"]: record for record in records}
    selected = st.selectbox(
        "Journal entry",
        [None, *by_id],
        format_func=lambda key: "New decision" if key is None else by_id[key]["situation"][:100],
    )
    record = by_id.get(selected, {})
    path = f"/decisions/{selected}" if selected else "/decisions"
    new_version = st.session_state.get("decision_new_version", 0)
    revision = record.get("updated_at", f"new_{new_version}")

    with st.form(f"decision_{selected}_{revision}"):
        situation = st.text_area("Situation", record.get("situation", ""), max_chars=4000)
        options = st.text_area("Available options (one per line)", "\n".join(record.get("options", [])))
        choice = st.text_input("Selected option", record.get("selected_option", ""), max_chars=200)
        reasons = st.text_area("Why did you choose it?", record.get("reasons", ""), max_chars=4000)
        priorities = st.text_area("Priorities (one per line)", "\n".join(record.get("priorities", [])))
        tradeoffs = st.text_area("Trade-offs (one per line)", "\n".join(record.get("tradeoffs", [])))

        details = {}
        signals = {}

        with st.expander("Risks, feelings, outcome, and lessons"):
            for field, label in DETAILS.items():
                details[field] = st.text_area(label, record.get(field, ""), max_chars=4000)

        with st.expander("What influenced this choice?"):
            st.caption("Tag only the factors that applied to this decision.")
            for axis, (label, left, right) in AXES.items():
                labels = {"skip": "Skip", "left": left, "right": right, "balanced": "Both mattered"}
                current_side = record.get("signals", {}).get(axis.value, "skip")
                side = st.selectbox(
                    label, list(labels), format_func=labels.get,
                    index=list(labels).index(current_side),
                )
                if side != "skip":
                    signals[axis.value] = side

        if st.form_submit_button("Save decision"):
            payload = {
                "situation": situation,
                "options": lines(options),
                "selected_option": choice,
                "reasons": reasons,
                "priorities": lines(priorities),
                "tradeoffs": lines(tradeoffs),
                "signals": signals,
                **details,
            }
            if request(base_url, "PUT" if selected else "POST", path, payload):
                if selected is None:
                    st.session_state["decision_new_version"] = new_version + 1
                saved("Decision saved.")

    if selected:
        confirmed = st.checkbox("Delete this journal entry", key=f"decision_delete_{selected}")
        if st.button("Delete decision", disabled=not confirmed):
            if request(base_url, "DELETE", path):
                saved("Decision deleted.")


def patterns(base_url):
    with st.spinner("Analyzing your journaled decisions…"):
        report = request(base_url, "GET", "/decisions/patterns")
    if report is None:
        return

    st.caption(f"Journal entries: {report['decision_count']}")
    axis = st.selectbox("Pattern to inspect", list(AXES), format_func=lambda value: AXES[value][0])
    pattern = next(item for item in report["patterns"] if item["axis"] == axis.value)
    _, left, right = AXES[Axis(pattern["axis"])]
    labels = {"left": left, "right": right, "balanced": "Both mattered"}
    counts = pattern["counts"]
    correction = pattern["correction"]

    if correction:
        st.info("Your interpretation")
        st.text(correction)

    if pattern["status"] == "emerging":
        st.write(f"Emerging pattern · {labels[pattern['tendency']]}")
    elif pattern["status"] == "mixed":
        st.write("Your recorded choices are mixed.")
    else:
        st.write("Add at least three decisions tagged for this pattern.")

    st.caption(" · ".join(f"{label}: {counts[side]}" for side, label in labels.items()))
    for item in pattern["evidence"]:
        with st.expander(item["situation"][:100]):
            st.text(f"{labels[item['side']]} · {item['selected_option']}")
            st.text(item["reasons"])

    path = f"/decisions/patterns/{axis.value}/correction"
    with st.form(f"pattern_correction_{axis.value}"):
        note = st.text_area("How would you describe this pattern?", correction or "", max_chars=4000)
        if st.form_submit_button("Save correction"):
            if request(base_url, "PUT", path, {"note": note}):
                saved("Pattern correction saved.")

    if correction and st.button("Remove correction"):
        if request(base_url, "DELETE", path):
            saved("Pattern correction removed.")

    for field, label in (
        ("recurring_priorities", "Recurring priorities"),
        ("recurring_tradeoffs", "Recurring trade-offs"),
    ):
        if report[field]:
            st.subheader(label)
            for theme in report[field]:
                st.text(f"{theme['text']} · {len(theme['decision_ids'])} decisions")


def render_decisions(base_url):
    if notice := st.session_state.pop("decision_notice", None):
        st.success(notice)

    journal_tab, patterns_tab = st.tabs(["Journal", "Patterns"])
    with journal_tab:
        journal(base_url)
    with patterns_tab:
        patterns(base_url)