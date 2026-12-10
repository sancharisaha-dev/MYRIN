import sqlite3

import pytest

from scripts.seed_demo import MARKER, ensure_demo


def test_demo_is_separate_and_reuses_its_database(tmp_path):
    personal = tmp_path / "data"
    personal.mkdir()
    private = personal / "private.txt"
    private.write_text("Personal workspace", encoding="utf-8")
    demo = tmp_path / "data-demo"
    demo.mkdir()

    ensure_demo(demo)
    ensure_demo(demo)

    assert private.read_text(encoding="utf-8") == "Personal workspace"
    assert (demo / MARKER).is_file()
    with sqlite3.connect(demo / "twin.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM identity_attributes").fetchone()[0] == 4
        assert db.execute("SELECT COUNT(*) FROM evaluation_trials").fetchone()[0] == 0


def test_demo_will_not_seed_an_existing_workspace(tmp_path):
    path = tmp_path / "existing"
    path.mkdir()
    sentinel = path / "twin.sqlite3"
    sentinel.write_bytes(b"Existing data")

    with pytest.raises(ValueError, match="existing data"):
        ensure_demo(path)

    assert sentinel.read_bytes() == b"Existing data"
    assert not (path / MARKER).exists()