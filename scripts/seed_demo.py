from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from api import create_app
from config import Settings

MARKER = ".fictional-twin-demo"


def ensure_demo(path: Path) -> None:
    marker = path / MARKER
    if marker.is_file():
        return
    if path.exists() and any(path.iterdir()):
        raise ValueError("Choose an empty demo directory. This directory contains existing data.")

    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".twin-seed-", dir=path.parent) as directory:
        staged = Path(directory) / "workspace"
        seed(staged)
        try:
            if path.is_dir():
                path.rmdir()
            staged.rename(path)
        except OSError:
            if not marker.is_file():
                raise


def seed(path: Path) -> None:
    settings = Settings(
        twin_data_dir=path,
        twin_llm_base_url="http://127.0.0.1:9000/v1",
        twin_llm_model="",
        groq_api_key="",
    )

    with TestClient(create_app(settings)) as client:
        for category, value in {
            "background": "Fictional profile: I am an engineering student working on small prototypes.",
            "values": "I value finishing useful work on time and staying curious about what I build.",
            "decision_preferences": "I check whether a smaller scope can make a stalled project achievable.",
            "short_term_goals": "Finish a portfolio project I can explain and demonstrate confidently.",
        }.items():
            client.put(f"/identity/{category}", json={"value": value}).raise_for_status()

        for content, topic in [
            (
                "I prefer a useful project with a realistic scope and a clear first milestone.",
                "Project viability",
            ),
            (
                "If the core idea still works, I am willing to cut optional features near a deadline.",
                "Scope",
            ),
            (
                "When I lose interest, I first check whether a different approach would make the work engaging.",
                "Project viability",
            ),
        ]:
            client.post("/memories", json={
                "content": content, "kind": "preference", "topic": topic,
            }).raise_for_status()

        client.post("/decisions", json={
            "situation": "A fictional campus project had two unfinished features and a fixed review date.",
            "options": ["Reduce scope", "Keep the original scope"],
            "selected_option": "Reduce scope",
            "reasons": "The core feature was useful on its own and I could test it before the review.",
            "priorities": ["Finish on time", "Demonstrate a working feature"],
            "tradeoffs": ["Completeness versus reliability"],
            "signals": {"risk": "left", "horizon": "left"},
        }).raise_for_status()

        conversation = client.post(
            "/conversations", json={"title": "Fictional project reflection"}
        )
        conversation.raise_for_status()
        turn = client.post(f"/conversations/{conversation.json()['id']}/turns", json={
            "content": "I have started enjoying collaborative projects when responsibilities are clear.",
        })
        turn.raise_for_status()
        client.post(f"/learning/analyze/{turn.json()['id']}").raise_for_status()

        client.post("/personality/formal/samples", json={
            "title": "Fictional class message",
            "text": "Hello Professor, could we discuss the scope for the review? Thank you for your guidance.",
        }).raise_for_status()
        client.put("/personality/formal/notes", json={
            "notes": "Use clear English and keep requests brief and respectful.",
        }).raise_for_status()

    (path / MARKER).write_text(
        "This workspace contains a fictional project demonstration.\n", encoding="utf-8"
    )