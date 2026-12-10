from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Response

from engines.learning import LearningEngine, ReviewConflict
from schemas.learning import Approval
from services.retrieval import IndexUnavailable


@contextmanager
def review_errors():
    try:
        yield
    except KeyError as exc:
        raise HTTPException(404, "The selected entry was not found. Refresh the review.") from exc
    except ReviewConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except IndexUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


def learning_router(engine: LearningEngine) -> APIRouter:
    router = APIRouter(prefix="/learning", tags=["learning"])

    @router.get("/proposals")
    def list_proposals():
        return engine.list_proposals()

    @router.post("/analyze/{turn_id}")
    def analyze(turn_id: str):
        with review_errors():
            return {"added": engine.analyze(turn_id)}

    @router.get("/proposals/{key}/context")
    def context(key: str):
        with review_errors():
            return engine.context(key)

    @router.post("/proposals/{key}/approve", status_code=204)
    def approve(key: str, approval: Approval):
        with review_errors():
            engine.approve(key, approval)
        return Response(status_code=204)

    @router.post("/proposals/{key}/dismiss", status_code=204)
    def dismiss(key: str):
        with review_errors():
            engine.dismiss(key)
        return Response(status_code=204)

    @router.get("/audit")
    def audit():
        return engine.audit()

    return router