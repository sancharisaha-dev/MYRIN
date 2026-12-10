from fastapi import APIRouter, HTTPException, Request, Response

from config import Settings
from engines.personality import PersonalityEngine
from llm import ProviderError
from schemas.personality import Context, DraftInput, DraftResult, SampleInput, StyleNotes


def personality_router(engine: PersonalityEngine, settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/personality", tags=["personality"])

    @router.get("/{context}/samples")
    def samples(context: Context):
        return engine.samples(context)

    @router.post("/{context}/samples", status_code=201)
    def add_sample(context: Context, body: SampleInput):
        key = engine.add(context, body)
        if key is None:
            raise HTTPException(409, "This writing sample is already saved for that audience.")
        return {"id": key}

    @router.delete("/{context}/samples/{key}", status_code=204)
    def delete_sample(context: Context, key: str):
        if not engine.delete(context, key):
            raise HTTPException(404, "Writing sample not found.")
        return Response(status_code=204)

    @router.get("/{context}/style")
    def style(context: Context):
        return engine.profile(context)

    @router.put("/{context}/notes", status_code=204)
    def notes(context: Context, body: StyleNotes):
        engine.save_notes(context, body.notes)
        return Response(status_code=204)

    @router.post("/draft")
    def draft(body: DraftInput, request: Request) -> DraftResult:
        try:
            return engine.draft(body, request.app.state.llm, settings.llm_requires_consent)
        except ProviderError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    return router