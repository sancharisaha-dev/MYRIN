from fastapi import APIRouter, HTTPException, Request

from config import Settings
from engines.mirror import MirrorEngine
from llm import ProviderError
from schemas.mirror import MirrorInput, MirrorResult


def mirror_router(engine: MirrorEngine, settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/mirror", tags=["mirror"])

    @router.get("/config")
    def config():
        return {
            "provider_host": settings.llm_host,
            "requires_consent": settings.llm_requires_consent,
            "configured": settings.llm_configured,
        }

    @router.post("")
    def simulate(body: MirrorInput, request: Request) -> MirrorResult:
        try:
            return engine.simulate(body, request.app.state.llm, settings.llm_requires_consent)
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    return router