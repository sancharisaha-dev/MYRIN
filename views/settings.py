import httpx
import streamlit as st


def render_settings(base_url: str, health: dict) -> None:
    st.subheader("Local workspace")
    st.success(f"SQLite connected · {health['user_id']}")

    st.subheader("Generation provider")
    if not health["llm_configured"]:
        st.info("Set the generation model and any provider credentials in .env, then restart FastAPI.")

    st.caption("The connection test sends a fixed test message.")
    if st.button("Test model connection", disabled=not health["llm_configured"]):
        try:
            with st.spinner("Requesting a test completion…"):
                result = httpx.post(f"{base_url}/provider/test", timeout=30.0)
                body = result.json()
            if result.is_success:
                st.text(body["text"])
            else:
                st.error(body["detail"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            st.error("The API did not return a usable test result.")