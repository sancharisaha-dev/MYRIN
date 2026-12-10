from datetime import date
from html import escape
from textwrap import shorten

import streamlit as st

from views.memory import request
from views.mirror import render_mirror
from views.twin_visual import render_twin

from math import cos, radians, sin


def activity(snapshot: dict) -> None:
    days = snapshot["activity"]
    peak = max((item["count"] for item in days), default=0) or 1
    bars = []

    for item in days:
        day = date.fromisoformat(item["day"])
        count = item["count"]
        label = f"{day:%b %d}, {count} events"
        height = 3 + round(42 * count / peak)
        bars.append(
            f'<div class="twin-bar" title="{label}" aria-label="{label}">'
            f'<i style="height:{height}px"></i><small>{day:%a}</small></div>'
        )

    st.html(
        '<div class="twin-spark" role="group" aria-label="Seven days of audit activity UTC">'
        + "".join(bars)
        + "</div>"
    )

    for item in snapshot["recent"]:
        name = item["entity"].capitalize()
        if item["entity"] == "identity" and item["record_key"]:
            name = item["record_key"].replace("_", " ").capitalize()
        when = item["happened_at"][:10]

        st.html(
            '<div class="twin-event">'
            f'<strong>{escape(name)} · {escape(item["action"])}</strong>'
            f'<time>{escape(when)}</time></div>'
        )

    if not snapshot["recent"]:
        st.caption("Profile changes and review decisions will appear here.")

def render_hero() -> None:
    meridians = "".join(
        f'<i class="twin-meridian" style="--angle:{angle}deg"></i>'
        for angle in range(0, 180, 15)
    )
    parallels = []
    for angle in range(-75, 76, 15):
        latitude = radians(angle)
        parallels.append(
            f'<i class="twin-parallel" style="--width:{100 * cos(latitude):.2f}%;'
            f'--y:{-50 * sin(latitude):.2f}cqi"></i>'
        )

    st.html(
        '<section class="twin-hero" aria-labelledby="twin-hero-title">'
        '<h1 id="twin-hero-title" aria-label="Your digital twin">'
        '<span>YOUR</span> <span>DIGITAL</span> <span>TWIN</span></h1>'
        '<p>Explore how your saved experiences, choices, and preferences '
        'inform a new scenario.</p>'
        '<div class="twin-hero-visual" aria-hidden="true">'
        '<div class="twin-hero-globe"><div class="twin-hero-mesh">'
        + meridians + "".join(parallels)
        + '</div></div>'
        '<div class="twin-hero-orbit"></div>'
        '<div class="twin-hero-orbit twin-hero-orbit-two"></div>'
        '</div></section>'
    )

def render_home(base_url: str, health: dict, go) -> None:
    with st.spinner("Loading your workspace…"):
        snapshot = request(base_url, "GET", "/dashboard", timeout=10.0)
    if snapshot is None:
        return

    render_hero()
    
    visual, conversation = st.columns([1.5, 1], gap="large")

    with visual:
        slot = st.empty()

        def set_activity(status: str) -> None:
            render_twin(slot, snapshot["totals"], health["llm_configured"], status)

        set_activity("Workspace ready")
        pending = snapshot["totals"]["memory_review"]
        if pending:
            noun = "candidate" if pending == 1 else "candidates"
            st.caption(f"{pending} memory {noun} awaiting review")

    with conversation:
        st.subheader("Ask your twin")
        render_mirror(base_url, on_activity=set_activity, compact=True)

    identity_column, activity_column = st.columns(2, gap="large")

    with identity_column:
        st.subheader("Identity snapshot")
        for item in snapshot["identity"]:
            category = escape(item["category"].replace("_", " ").capitalize())
            value = escape(shorten(item["value"], width=170, placeholder=" …"))
            st.html(
                f'<div class="twin-profile-row"><small>{category}</small><p>{value}</p></div>'
            )
        if not snapshot["identity"]:
            st.caption("Confirmed profile entries will appear here.")

        st.button("Open identity", on_click=go, args=("identity",))

    with activity_column:
        st.subheader("Recent activity")
        activity(snapshot)
        st.button("Open learning activity", on_click=go, args=("learning",))