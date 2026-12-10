from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from config import Settings
from database import get_user, initialize
from engines.identity import initialize_identity
from engines.memory import MemoryEngine
from llm import LLM, OpenAICompatibleLLM, ProviderError
from routes.identity import identity_router
from routes.memory import memory_router
from services.retrieval import MemoryIndex

from engines.decision import DecisionEngine
from routes.decision import decision_router

from engines.mirror import MirrorEngine
from routes.mirror import mirror_router

from engines.learning import LearningEngine
from routes.learning import learning_router

from engines.personality import PersonalityEngine
from routes.personality import personality_router

from routes.dashboard import dashboard_router

from evaluation.service import EvaluationService
from routes.evaluation import evaluation_router

PROBE_PROMPT = "Reply in one short sentence acknowledging this connectivity test."


class Health(BaseModel):
    user_id: str
    created_at: str
    llm_configured: bool


class Completion(BaseModel):
    text: str


def create_app(settings: Settings | None = None, llm: LLM | None = None) -> FastAPI:
    settings = settings or Settings()
    path = settings.twin_data_dir / "twin.sqlite3"
    decisions = DecisionEngine(path)
    memory = MemoryEngine(
        path,
        MemoryIndex(settings.twin_data_dir / "memory-chroma", settings.twin_embedding_model),
    )
    
    learning = LearningEngine(memory)
    personality = PersonalityEngine(path)
    mirror = MirrorEngine(path, memory, decisions, personality)
    evaluation = EvaluationService(
        path, mirror, settings.twin_llm_model, settings.llm_requires_consent
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize(path)
        initialize_identity(path)
        memory.initialize()
        decisions.initialize()
        learning.initialize()
        personality.initialize()
        evaluation.initialize()
        with httpx.Client(timeout=25.0) as client:
            app.state.llm = llm if llm is not None else OpenAICompatibleLLM(settings, client)
            yield

    app = FastAPI(title="Personal Digital Twin", lifespan=lifespan)
    app.include_router(identity_router(path))
    app.include_router(memory_router(memory))
    app.include_router(decision_router(decisions))
    app.include_router(mirror_router(mirror, settings))
    app.include_router(evaluation_router(evaluation))
    app.include_router(learning_router(learning))
    app.include_router(personality_router(personality, settings))
    app.include_router(dashboard_router(path))
    
    @app.get("/health")
    def health() -> Health:
        user_id, created_at = get_user(path)
        return Health(
            user_id=user_id,
            created_at=created_at,
            llm_configured=settings.llm_configured,
        )

    @app.post("/provider/test")
    def test_provider() -> Completion:
        try:
            return Completion(text=app.state.llm.complete(PROBE_PROMPT))
        except ProviderError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

    return app


app = create_app()