import json

import httpx
import streamlit as st

from schemas.identity import Category


def label(category: Category) -> str:
    return category.value.replace("_", " ").capitalize()


def save(base_url: str, method: str, path: str, value: str) -> None:
    if not value.strip():
        st.error("Enter a value before saving.")
        return

    try:
        result = httpx.request(
            method, f"{base_url}{path}", json={"value": value}, timeout=5.0
        )
        result.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            st.error("This category already has a value. Edit it under Profile.")
        else:
            st.error(f"Could not save the profile entry (HTTP {exc.response.status_code}).")
        return
    except httpx.RequestError:
        st.error("Could not reach FastAPI. Try saving again.")
        return

    st.session_state["identity_notice"] = "Saved to your profile."
    st.rerun()


def render_identity(base_url: str) -> None:
    skipped = st.session_state.setdefault("identity_skipped", [])

    try:
        response = httpx.get(f"{base_url}/identity", timeout=5.0)
        response.raise_for_status()
        attributes = response.json()

        response = httpx.get(
            f"{base_url}/identity/onboarding", params={"skip": skipped}, timeout=5.0
        )
        response.raise_for_status()
        prompt = response.json()
    except (httpx.HTTPError, ValueError):
        st.error("Could not load identity data. Check that Phase 2 FastAPI is running.")
        return

    if notice := st.session_state.pop("identity_notice", None):
        st.success(notice)

    onboarding, profile = st.tabs(["Onboarding", "Profile"])

    with onboarding:
        if prompt is not None:
            category = Category(prompt["category"])
            with st.chat_message("assistant"):
                st.write(prompt["question"])

            answer = st.chat_input(
                "Answer in your own words",
                key=f"identity_answer_{category.value}",
                max_chars=4000,
            )
            if answer is not None:
                save(base_url, "POST", f"/identity/onboarding/{category.value}", answer)

            if st.button("Skip for now"):
                skipped.append(category.value)
                st.rerun()
        else:
            st.info("You’re up to date on onboarding. You can edit any category under Profile.")

        if skipped and st.button("Revisit skipped questions"):
            skipped.clear()
            st.rerun()

    with profile:
        by_category = {attribute["category"]: attribute for attribute in attributes}
        category = st.selectbox("Category", list(Category), format_func=label)
        current = by_category.get(category.value)

        if current:
            source = current["source"].replace("_", " ")
            status = current["confirmation_status"]
            st.caption(f"{source} · {status} · Confidence {current['confidence']:.0%}")
            st.caption(f"Created {current['created_at']} · Updated {current['updated_at']}")

        revision = current["updated_at"] if current else "new"
        with st.form(f"identity_edit_{category.value}_{revision}"):
            value = st.text_area(
                "Value", value=current["value"] if current else "", max_chars=4000
            )
            if st.form_submit_button("Save profile entry"):
                save(base_url, "PUT", f"/identity/{category.value}", value)

        st.download_button(
            "Export profile JSON",
            json.dumps(attributes, ensure_ascii=False, indent=2),
            file_name="twin-identity.json",
            mime="application/json",
            disabled=not attributes,
        )