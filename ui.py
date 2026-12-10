import os
from pathlib import Path

import httpx
import streamlit as st

from views.decision import render_decisions
from views.evaluation import render_evaluation
from views.home import render_home
from views.identity import render_identity
from views.learning import render_learning
from views.memory import render_memory
from views.mirror import render_mirror
from views.personality import render_personality
from views.settings import render_settings


PAGES = {
    "home": "Twin Home",
    "identity": "Identity",
    "memories": "Memories",
    "decisions": "Decision Lab",
    "mirror": "Mirror Simulation",
    "learning": "Learning Activity",
    "personality": "Personality Studio",
    "evaluation": "Evaluation",
    "settings": "Settings",
}

SIDEBAR_CSS = """
[data-testid="stSidebar"] {
    background: #0b1119;
    border-right: 1px solid #202c3d;
}
.st-key-twin_nav [data-testid="stVerticalBlock"] {
    gap: .35rem;
}
.st-key-twin_nav button {
    justify-content: flex-start;
    min-height: 2.5rem;
    border: 1px solid transparent;
    border-radius: .65rem;
}
.st-key-twin_nav button[kind="secondary"] {
    color: #bac8d8;
    background: transparent;
}
.st-key-twin_nav button[kind="primary"] {
    color: #e9f7ff;
    background: linear-gradient(110deg, #20445c, #182638);
    border-color: #446b86;
}
.st-key-twin_nav button:hover {
    border-color: #608ba8;
}
.st-key-twin_nav button:focus-visible {
    outline: 2px solid #9de9ff;
    outline-offset: 2px;
}
[data-testid="stSidebar"] .twin-sidebar-title {
    font-weight: 700;
    line-height: 1.2;
    margin: 0 0 .75rem;
    padding: 0;
}

.st-key-twin_nav button {
    min-height: 2.85rem;
}

.st-key-twin_nav button p {
    font-size: 1.125rem;
    font-weight: 500;
    line-height: 1.35;
}

.st-key-twin_nav button[kind="primary"] p {
    font-weight: 650;
}

[data-testid="stSidebar"] .twin-link {
    font-size: .95rem;
}
.st-key-twin_page_title h1 {
    text-align: center;
}
"""


def go(page: str) -> None:
    st.session_state["twin_page"] = page
    st.query_params["view"] = page


def get_health(base_url: str) -> dict | None:
    try:
        response = httpx.get(f"{base_url}/health", timeout=3.0)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        return None


def render_sidebar(page: str, health: dict | None) -> None:
    with st.sidebar:
        st.html(
            '<h2 class="twin-sidebar-title" style="font-size: 1.85rem;">DASHBOARD</h2>'
        )
        with st.container(key="twin_nav"):
            for key, label in PAGES.items():
                st.button(
                    label,
                    key=f"twin_nav_{key}",
                    type="primary" if key == page else "secondary",
                    width="stretch",
                    on_click=go,
                    args=(key,),
                )

        connected = health is not None
        status = "Workspace connected" if connected else "API offline"
        status_class = "" if connected else " twin-offline"
        st.html(
            f'<span class="twin-link{status_class}" role="status">{status}</span>'
        )

        if os.getenv("TWIN_DEMO_WORKSPACE") == "1":
            st.caption("Fictional demo data")


def main() -> None:
    st.set_page_config(
        page_title="Digital Twin",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    stylesheet = Path(__file__).resolve().parent / "assets" / "twin.css"
    st.html(f"<style>{stylesheet.read_text(encoding='utf-8')}\n{SIDEBAR_CSS}</style>")

    base_url = os.getenv("TWIN_API_URL", "http://127.0.0.1:8765").rstrip("/")
    health = get_health(base_url)

    requested = st.query_params.get("view", "home")
    if "twin_page" not in st.session_state:
        st.session_state["twin_page"] = requested if requested in PAGES else "home"
    page = st.session_state["twin_page"]

    render_sidebar(page, health)
    if requested != page:
        st.query_params["view"] = page

    if health is None:
        st.error("FastAPI is unavailable. Start it on port 8765, then retry.")
        st.button("Retry connection")
        return

    if page == "home":
        render_home(base_url, health, go)
        return

    with st.container(key="twin_page_title"):
        st.title(PAGES[page].upper(), anchor=False)
    if page == "settings":
        render_settings(base_url, health)
        return

    views = {
        "identity": render_identity,
        "memories": render_memory,
        "decisions": render_decisions,
        "mirror": render_mirror,
        "learning": render_learning,
        "personality": render_personality,
        "evaluation": render_evaluation,
    }
    views[page](base_url)


if __name__ == "__main__":
    main()