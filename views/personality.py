import streamlit as st

from schemas.personality import Context
from views.memory import request

from schemas.personality import FORMAT_AUDIENCES, FORMAT_LABELS, Context, DraftFormat


def samples_panel(base_url: str, context: Context):
    path = f"/personality/{context.value}"
    version_key = f"style_sample_version_{context.value}"
    version = st.session_state.get(version_key, 0)

    with st.form(f"style_sample_{context.value}_{version}"):
        title = st.text_input("Sample title", max_chars=100)
        pasted = st.text_area("Paste your writing", max_chars=10000)
        upload = st.file_uploader("Or upload UTF-8 text", type=["txt", "md"])

        if st.form_submit_button("Save writing sample"):
            if pasted.strip() and upload is not None:
                st.error("Choose pasted text or one uploaded file for this sample.")
            else:
                text = pasted
                if upload is not None:
                    if upload.size > 40003:
                        st.error("Upload a text file of 40 KB or less.")
                        return
                    try:
                        text = upload.getvalue().decode("utf-8-sig")
                    except UnicodeDecodeError:
                        st.error("Save the file as UTF-8 and upload it again.")
                        return

                if not 1 <= len(text.strip()) <= 10000:
                    st.error("Enter between 1 and 10,000 characters of your writing.")
                    return

                data = {
                    "title": title.strip() or (upload.name[:100] if upload else "Writing sample"),
                    "text": text,
                }
                if request(base_url, "POST", f"{path}/samples", data=data):
                    st.session_state[version_key] = version + 1
                    st.session_state["style_notice"] = "Writing sample saved."
                    st.rerun()

    for sample in request(base_url, "GET", f"{path}/samples") or []:
        with st.expander(sample["title"]):
            st.text(sample["text"])
            key = sample["id"]
            confirmed = st.checkbox("Delete this writing sample", key=f"style_delete_{key}")
            if st.button("Delete sample", key=f"style_purge_{key}", disabled=not confirmed):
                if request(base_url, "DELETE", f"{path}/samples/{key}"):
                    st.session_state["style_notice"] = "Writing sample deleted."
                    st.rerun()


def profile_panel(base_url: str, context: Context):
    path = f"/personality/{context.value}"
    profile = request(base_url, "GET", f"{path}/style")
    if profile is None:
        return

    count = profile["sample_count"]
    st.caption(f"{count} writing samples · {profile['word_count']} words")
    if count:
        average = profile["average_words_per_sentence"]
        if average is not None:
            st.write(f"Average sentence length · {average} words")

        st.caption(
            f"Samples with contractions: {profile['samples_with_contractions']} · "
            f"Lists: {profile['samples_with_lists']} · "
            f"Multiple lines: {profile['samples_with_multiline_layout']}"
        )
        st.caption(
            f"Question marks: {profile['question_marks']} · "
            f"Exclamation marks: {profile['exclamation_marks']}"
        )

        signals = [
            f"{label.replace('_', ' ').capitalize()} ({total})"
            for label, total in profile["signal_samples"].items()
            if total
        ]
        if signals:
            st.write("Observed cues · " + " · ".join(signals))
        if profile["recurring_words"]:
            st.text("Recurring words: " + ", ".join(profile["recurring_words"]))
        st.caption("These counts describe the writing samples. Context and meaning still matter.")
    else:
        st.info("Add samples to see how you write to this audience.")

    with st.form(f"style_notes_{context.value}"):
        notes = st.text_area(
            "Your style instructions",
            profile["notes"],
            max_chars=2000,
            placeholder="For professors, get to the point and include a short thank-you.",
        )
        if st.form_submit_button("Save style instructions"):
            if request(base_url, "PUT", f"{path}/notes", data={"notes": notes}):
                st.session_state["style_notice"] = "Style instructions saved."
                st.rerun()


def conversation_panel(base_url: str, context: Context):
    provider = request(base_url, "GET", "/mirror/config")
    if provider is None:
        return
    if not provider["configured"]:
        st.info("Configure the generation provider in .env and restart FastAPI to draft replies.")

    key = f"style_chat_{context.value}"
    state = st.session_state.setdefault(key, [])
    if state and st.button("Clear drafting conversation"):
        state.clear()
        st.rerun()

    draft_format = DraftFormat.AUTO
    if context in FORMAT_AUDIENCES:
        draft_format = st.selectbox(
            "Draft format",
            list(FORMAT_LABELS),
            format_func=FORMAT_LABELS.get,
            key=f"style_chat_format_{context.value}",
        )

    with st.expander("Provider and writing examples"):
        examples = st.checkbox(
            "Include short excerpts from writing samples",
            key=f"style_chat_examples_{context.value}",
        )
        consent = False
        if provider["requires_consent"]:
            consent = st.checkbox(
                "Send draft requests, recent drafts, and selected style guidance "
                f"to {provider['provider_host']}",
                key=f"style_chat_consent_{context.value}",
            )

    for turn in state:
        with st.chat_message("user"):
            st.text(turn["request"])
        with st.chat_message("assistant"):
            st.text(turn["reply"])

    message = st.chat_input(
        "Describe the reply you want to draft",
        key=f"style_chat_input_{context.value}",
        max_chars=2000,
        disabled=not provider["configured"],
    )
    if message and message.strip():
        with st.spinner("Drafting a reply…"):
            result = request(
                base_url, "POST", "/personality/draft", timeout=195.0,
                data={
                    "context": context.value,
                    "message": message,
                    "draft_format": draft_format.value,
                    "history": state[-4:],
                    "include_examples": examples,
                    "send_to_provider": consent,
                },
            )

        if result:
            state.append({"request": message, "reply": result["reply"]})
            del state[:-4]

            notice = "Draft guided by your selected audience."
            if result["sample_count"]:
                notice += f" It used observations from {result['sample_count']} writing samples."
            if result["has_notes"]:
                notice += " Your style instructions were included."
            if result["used_examples"]:
                notice += " Short excerpts were included."
            if result["retried_without_examples"]:
                notice += " A repeated excerpt was discarded and the draft was retried without excerpts."
            if not (result["sample_count"] or result["has_notes"]):
                notice = "Draft uses general audience guidance. Add samples or instructions to personalize it."

            st.session_state["style_notice"] = notice
            st.rerun()


def render_personality(base_url: str):
    if notice := st.session_state.pop("style_notice", None):
        st.success(notice)

    context = st.selectbox(
        "Audience",
        list(Context),
        format_func=lambda value: value.value.capitalize(),
        key="personality_audience",
    )
    samples_tab, profile_tab, conversation_tab = st.tabs(
        ["Writing samples", "Style profile", "Conversation"]
    )

    with samples_tab:
        samples_panel(base_url, context)
    with profile_tab:
        profile_panel(base_url, context)
    with conversation_tab:
        conversation_panel(base_url, context)