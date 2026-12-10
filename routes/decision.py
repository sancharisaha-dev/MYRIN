import sqlite3

from fastapi import APIRouter, HTTPException, Response

from engines.decision import DecisionEngine
from schemas.decision import Axis, DecisionInput, DecisionRecord, PatternCorrection, PatternReport


def decision_router(engine: DecisionEngine) -> APIRouter:
    router = APIRouter(prefix="/decisions", tags=["decisions"])

    @router.get("")
    def journal() -> list[DecisionRecord]:
        return engine.list()

    @router.post("", status_code=201)
    def create(body: DecisionInput) -> dict[str, str]:
        try:
            return {"id": engine.create(body)}
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                409, "That decision already exists. Edit the journal entry."
            ) from exc

    @router.put("/{key}", status_code=204)
    def update(key: str, body: DecisionInput):
        try:
            updated = engine.update(key, body)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                409, "Another journal entry already records that decision."
            ) from exc

        if not updated:
            raise HTTPException(404, "Decision not found.")
        return Response(status_code=204)

    @router.delete("/{key}", status_code=204)
    def delete(key: str):
        if not engine.delete(key):
            raise HTTPException(404, "Decision not found.")
        return Response(status_code=204)

    @router.get("/patterns")
    def patterns() -> PatternReport:
        return engine.report()

    @router.put("/patterns/{axis}/correction", status_code=204)
    def correct(axis: Axis, body: PatternCorrection):
        engine.correct(axis, body.note)
        return Response(status_code=204)

    @router.delete("/patterns/{axis}/correction", status_code=204)
    def clear(axis: Axis):
        engine.clear_correction(axis)
        return Response(status_code=204)

    return router