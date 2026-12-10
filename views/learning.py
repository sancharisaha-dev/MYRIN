import streamlit as st

from schemas.decision import AXES
from schemas.identity import Category
from schemas.memory import KINDS
from views.memory import request

RELATION_LABELS = {
    "duplicate": "Same wording",
    "related": "Related memory",
    "possible_change": "Possible preference change",
    "possible_conflict": "Possible conflict",
}


def saved(message):
    st.session_state.pop("learning_comparison", None)
    st.session_state["learning_notice"] = message
    st.rerun()


def analyze(base_url):
    items = request(base_url, "GET", "/conversations") or []
    if not items:
        st.info("Save an entry in Memories → Conversations first.")
        return

    titles = {item["id"]: item["title"] for item in items}
    key = st.selectbox("Conversation to review", list(titles), format_func=titles.get)
    turns = request(base_url, "GET", f"/conversations/{key}/turns") or []
    if not turns:
        st.info("This conversation has no entries to review.")
        return

    entries = {item["id"]: item["content"] for item in reversed(turns)}
    turn = st.selectbox("Entry to analyze", list(entries), format_func=lambda key: entries[key][:100])
    st.text(entries[turn])

    if st.button("Analyze entry"):
        with st.spinner("Reviewing the conversation entry…"):
            result = request(base_url, "POST", f"/learning/analyze/{turn}")
        if result is not None:
            saved(f"New proposals added: {result['added']}.")


def review(base_url):
    proposals = request(base_url, "GET", "/learning/proposals") or []
    pending = {item["id"]: item for item in proposals if item["status"] == "pending"}

    if not pending:
        st.info("There are no pending proposals.")

    if pending:
        key = st.selectbox(
            "Proposal to review",
            list(pending),
            format_func=lambda key: pending[key]["payload"]["content"][:100],
        )
        item = pending[key]
        proposal = item["payload"]
        path = f"/learning/proposals/{key}"
        st.caption(f"{item['conversation']} · {proposal['scope'].replace('_', ' ')}")
        st.text(proposal["quote"])

        if st.button("Refresh comparison"):
            st.session_state.pop("learning_comparison", None)
        cached = st.session_state.get("learning_comparison")
        if not cached or cached["id"] != key:
            context = request(base_url, "GET", f"{path}/context")
            if context is None:
                return
            cached = {"id": key, "context": context}
            st.session_state["learning_comparison"] = cached

        context = cached["context"]
        related = {item["id"]: item for item in context["related_memories"]}
        identity = {item["category"]: item for item in context["identity"]}
        corrections = context["corrections"]

        if related:
            st.write("**Compare with your current memories**")
            for old in related.values():
                with st.expander(RELATION_LABELS[old["relation"]]):
                    st.text(old["content"])

        kind = st.selectbox(
            "Reviewed memory type",
            KINDS,
            index=KINDS.index(proposal["kind"]),
            key=f"learning_kind_{key}",
        )
        durable = kind != "temporary"

        if durable:
            identity_category = st.selectbox(
                "Also update this profile field",
                [None, *Category],
                format_func=lambda value: (
                    "Keep profile as is" if value is None
                    else value.value.replace("_", " ").capitalize()
                ),
                key=f"learning_identity_{key}",
            )
            if proposal["category"]:
                st.caption(f"Suggested profile field · {proposal['category'].replace('_', ' ')}")

            pattern_axis = st.selectbox(
                "Also save as your interpretation of a decision pattern",
                [None, *AXES],
                format_func=lambda value: "Keep patterns as they are" if value is None else AXES[value][0],
                key=f"learning_axis_{key}",
            )
        else:
            identity_category = pattern_axis = None

        old_identity = identity.get(identity_category)
        prior_note = corrections.get(pattern_axis)
        if old_identity:
            st.caption("Current profile value")
            st.text(old_identity["value"])
        if prior_note:
            st.caption("Current decision-pattern interpretation")
            st.text(prior_note)

        with st.form(f"learning_review_{key}"):
            content = st.text_area("Reviewed statement", proposal["content"], max_chars=4000)
            topic = st.text_input("Topic", proposal["topic"], max_chars=100)
            expiration = st.date_input("Valid until (optional)", value=None)
            archive = st.multiselect(
                "Archive older memories this replaces",
                [key for key, old in related.items() if old["relation"] != "duplicate"] if durable else [],
                format_func=lambda key: related[key]["content"][:100],
            )

            if st.form_submit_button("Approve update"):
                payload = {
                    "content": content,
                    "kind": kind,
                    "topic": topic,
                    "valid_until": expiration.isoformat() if expiration else None,
                    "archive_versions": {key: related[key]["updated_at"] for key in archive},
                    "identity_category": identity_category.value if identity_category else None,
                    "identity_version": old_identity["updated_at"] if old_identity else None,
                    "pattern_axis": pattern_axis.value if pattern_axis else None,
                    "pattern_previous_note": prior_note,
                }
                if request(base_url, "POST", f"{path}/approve", data=payload):
                    saved("Learning update approved.")

        if st.button("Dismiss proposal"):
            if request(base_url, "POST", f"{path}/dismiss"):
                saved("Proposal dismissed.")

    with st.expander("Reviewed proposals"):
        for item in proposals:
            if item["status"] != "pending":
                st.caption(f"{item['status']} · {item['conversation']}")
                st.text(item["payload"]["content"])


def audit_log(base_url):
    rows = request(base_url, "GET", "/learning/audit") or []
    if not rows:
        st.info("New profile and memory changes will appear here.")

    for row in rows:
        with st.expander(f"{row['entity']} · {row['action']} · {row['happened_at']}"):
            st.text(row["record_key"])
            if row["before_value"]:
                st.caption("Previous profile value")
                st.text(row["before_value"]["value"])
            if row["after_value"]:
                st.caption("Saved profile value")
                st.text(row["after_value"]["value"])


def render_learning(base_url: str):
    if notice := st.session_state.pop("learning_notice", None):
        st.success(notice)

    scan_tab, review_tab, audit_tab = st.tabs(["Analyze", "Review", "Audit"])
    with scan_tab:
        analyze(base_url)
    with review_tab:
        review(base_url)
    with audit_tab:
        audit_log(base_url)