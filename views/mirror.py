import httpx
import streamlit as st

from schemas.mirror import MODE_LABELS

from schemas.mirror import MODE_LABELS, Mode
from schemas.personality import Context


def render_mirror(base_url: str, on_activity=None, compact: bool = False):
    try:
        response = httpx.get(f"{base_url}/mirror/config", timeout=5.0)
        response.raise_for_status()
        config = response.json()
    except (ValueError, httpx.HTTPError):
        st.error("Could not load Mirror settings. Check that the Phase 5 API is running.")
        return

    if not config["configured"]:
        st.info("Configure the generation provider in .env and restart FastAPI.")

    mode = st.selectbox("Prediction mode", list(MODE_LABELS), format_func=MODE_LABELS.get)

    with st.form("mirror_scenario"):
        context = None
        examples = False
        if mode == Mode.SAY:
            context = st.selectbox(
                "Audience for this reply",
                list(Context),
                format_func=lambda value: value.value.capitalize(),
            )
            examples = st.checkbox("Use short excerpts from this audience's writing samples")

        scenario = st.text_area(
            "Describe a new situation",
            max_chars=2500,
            placeholder=(
                "What's on your mind? Tell me about the situation and what you'd like to ask."
                if compact
                else "My project is taking longer than expected. I can cut two features or switch to a smaller idea..."
            ),
        )

        consent = False
        if config["requires_consent"]:
            data = "scenario and personal evidence"
            if mode == Mode.SAY:
                data += ", plus selected style guidance"
            consent = st.checkbox(f"Send this {data} to {config['provider_host']}")

        submitted = st.form_submit_button("Run simulation", type="primary")
    if submitted:
        st.session_state.pop("mirror_result", None)

        if not scenario.strip():
            st.error("Describe a situation first.")
            return

        if on_activity is not None:
            on_activity("Simulating response")

        try:
            with st.spinner("Finding personal evidence and generating a prediction…"):
                response = httpx.post(
                    f"{base_url}/mirror",
                    json={
                        "mode": mode.value,
                        "scenario": scenario,
                        "send_to_provider": consent,
                        "style_context": context.value if context else None,
                        "include_style_examples": examples,
                    },
                    timeout=120.0,
                )
                body = response.json()

        except (ValueError, httpx.HTTPError):
            st.error("The Mirror API did not return a usable response.")
            return

        finally:
            if on_activity is not None:
                on_activity("Workspace ready")

        if not response.is_success:
            detail = body.get("detail")
            message = detail if isinstance(detail, str) else f"Simulation failed (HTTP {response.status_code})."
            st.error(message)
            return

        st.session_state["mirror_result"] = body

    result = st.session_state.get("mirror_result")
    if not result:
        return

    if compact:
        st.caption(MODE_LABELS[result["mode"]])
    else:
        st.subheader(MODE_LABELS[result["mode"]])
    if result["status"] == "prediction":
        st.caption(f"Confidence · {result['confidence'].title()} · Evidence-based estimate")
        if result["perspective"] == result["likely_response"]:
            st.write("**Likely perspective and response**")
            st.text(result["perspective"])
        else:
            st.write("**Likely perspective**")
            st.text(result["perspective"])
            st.write("**Likely response**")
            st.text(result["likely_response"])

        st.write("**Why the evidence points that way**")
        st.text(result["basis"])
    else:
        st.info("There is too little relevant personal evidence for a prediction.")

    if result["retrieval_note"]:
        st.caption(result["retrieval_note"])

    if result["values_and_priorities"]:
        st.write("**Values and priorities cited**")
        for value in result["values_and_priorities"]:
            st.text(value)

    if result["evidence"]:
        st.write("**Personal evidence and memories cited**")
        for record in result["evidence"]:
            with st.expander(f"{record['title']} · {record['id']}"):
                st.text(record["excerpt"])

    if result["missing_information"]:
        st.write("**Missing information**")
        for item in result["missing_information"]:
            st.text(item)

    if result["follow_up"]:
        st.write("**Follow-up question**")
        st.text(result["follow_up"])