from datetime import date

import httpx
import streamlit as st

from schemas.memory import KINDS


def request(base_url, method, path, *, params=None, data=None, timeout=120.0):
    try:
        response = httpx.request(
            method, f"{base_url}{path}", params=params, json=data, timeout=timeout
        )
        if response.status_code == 204:
            return True
        body = response.json()
        response.raise_for_status()
        return body
    except httpx.HTTPStatusError as exc:
        detail = body.get("detail") if isinstance(body, dict) else None
        message = detail if isinstance(detail, str) else f"Request failed (HTTP {exc.response.status_code})."
        st.error(message)
    except (httpx.RequestError, ValueError):
        st.error("The Memory API did not return a usable response.")
    return None


def saved(message):
    st.session_state.pop("memory_results", None)
    st.session_state["memory_notice"] = message
    st.rerun()


def conversations(base_url):
    items = request(base_url, "GET", "/conversations")
    if items is None:
        return

    with st.form("new_conversation"):
        title = st.text_input("Conversation title", max_chars=100)
        if st.form_submit_button("Start conversation"):
            result = request(base_url, "POST", "/conversations", data={"title": title})
            if result is not None:
                saved("Conversation created.")

    if not items:
        return

    titles = {item["id"]: item["title"] for item in items}
    key = st.selectbox("Conversation", list(titles), format_func=titles.get)
    path = f"/conversations/{key}"

    for turn in request(base_url, "GET", f"{path}/turns") or []:
        with st.chat_message("user"):
            st.text(turn["content"])

    text = st.chat_input(
        "Add a thought or experience", key=f"memory_turn_{key}", max_chars=4000
    )
    if text is not None:
        result = request(base_url, "POST", f"{path}/turns", data={"content": text})
        if result is not None:
            saved(f"Entry saved. Memory candidates added: {result['candidates_created']}.")

    with st.expander("Delete conversation"):
        confirmed = st.checkbox(
            "Delete the conversation and its linked memories", key=f"purge_{key}"
        )
        if st.button("Delete conversation permanently", disabled=not confirmed):
            if request(base_url, "DELETE", path):
                saved("Conversation and linked memories deleted.")


def library(base_url):
    items = request(base_url, "GET", "/memories")
    if items is None:
        return

    by_id = {item["id"]: item for item in items}
    selected = st.selectbox(
        "Memory to review", [None, *by_id],
        format_func=lambda key: (
            "Add a memory" if key is None
            else f"{by_id[key]['status']} · {by_id[key]['content'][:90]}"
        ),
    )
    current = by_id.get(selected, {})
    path = f"/memories/{selected}" if selected else "/memories"
    revision = current.get("updated_at", "new")

    if selected:
        st.caption(
            f"{current['source']} · {current['status']} · "
            f"Confidence {current['confidence']:.0%} · Created {current['created_at']}"
        )
        for conflict_id in current["possible_conflict_ids"]:
            st.warning(f"Same topic. Compare with: {by_id[conflict_id]['content']}")
        if current["conversation_id"]:
            st.caption(f"Source conversation · {current['conversation_id']}")

    with st.form(f"memory_edit_{selected}_{revision}"):
        content = st.text_area("Memory", value=current.get("content", ""), max_chars=4000)
        kind = st.selectbox("Type", KINDS, index=KINDS.index(current.get("kind", "semantic")))
        topic = st.text_input(
            "Topic for comparing related memories", current.get("topic", ""), max_chars=100
        )
        importance = st.slider("Importance", 1, 5, current.get("importance", 3))
        dates = [
            date.fromisoformat(current[name]) if current.get(name) else None
            for name in ("valid_from", "valid_until")
        ]
        start = st.date_input("Valid from (optional)", value=dates[0])
        end = st.date_input("Valid until (optional)", value=dates[1])

        if st.form_submit_button("Save memory"):
            body = {
                "content": content,
                "kind": kind,
                "topic": topic,
                "importance": importance,
                "valid_from": start.isoformat() if start else None,
                "valid_until": end.isoformat() if end else None,
            }
            if request(base_url, "PUT" if selected else "POST", path, data=body):
                saved("Memory saved.")

    if selected:
        columns = st.columns(2)
        if current["status"] != "confirmed" and columns[0].button("Confirm memory"):
            if request(base_url, "PATCH", f"{path}/confirmed"):
                saved("Memory confirmed.")
        if current["status"] != "archived" and columns[1].button("Archive memory"):
            if request(base_url, "PATCH", f"{path}/archived"):
                saved("Memory archived.")

        if st.checkbox("Show edit history"):
            for prior in request(base_url, "GET", f"{path}/history") or []:
                st.caption(f"{prior['updated_at']} · {prior['status']}")
                st.text(prior["content"])

        with st.expander("Delete memory"):
            confirmed = st.checkbox(
                "Delete this memory and its edit history", key=f"purge_{selected}"
            )
            if st.button("Delete memory permanently", disabled=not confirmed):
                if request(base_url, "DELETE", path):
                    saved("Memory deleted.")


def recall(base_url):
    with st.form("memory_search"):
        query = st.text_input("Meaning to search for (optional)", max_chars=4000)
        keyword = st.text_input("Exact words to filter by (optional)", max_chars=4000)
        kind = st.selectbox("Memory type", ["all", *KINDS])
        status = st.selectbox(
            "Status for keyword search", ["all", "confirmed", "pending", "archived"]
        )

        if st.form_submit_button("Find memories"):
            params = {"query": query, "keyword": keyword}
            if kind != "all":
                params["kind"] = kind
            if not query.strip() and status != "all":
                params["status"] = status

            with st.spinner("Searching memories…"):
                st.session_state["memory_results"] = request(
                    base_url, "GET", "/memories", params=params
                )

    results = st.session_state.get("memory_results")
    if results == []:
        st.info("No matching memories.")
    for result in results or []:
        st.caption(f"{result['kind']} · {result['status']} · {result['created_at']}")
        st.text(result["content"])


def render_memory(base_url):
    if notice := st.session_state.pop("memory_notice", None):
        st.success(notice)

    journal_tab, library_tab, recall_tab = st.tabs(["Conversations", "Library", "Recall"])
    with journal_tab:
        conversations(base_url)
    with library_tab:
        library(base_url)
    with recall_tab:
        recall(base_url)