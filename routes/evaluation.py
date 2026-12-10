from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Request, Response

from evaluation.catalog import SCENARIOS
from evaluation.service import EvaluationConflict, EvaluationService, summarize
from llm import ProviderError
from schemas.evaluation import PredictInput, Review, Scenario, Trial, TrialInput


@contextmanager
def evaluation_errors():
    try:
        yield
    except KeyError as exc:
        raise HTTPException(404, "Evaluation scenario or trial not found.") from exc
    except EvaluationConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


def evaluation_router(service: EvaluationService) -> APIRouter:
    router = APIRouter(prefix="/evaluation", tags=["evaluation"])

    @router.get("/scenarios")
    def scenarios() -> list[Scenario]:
        return SCENARIOS

    @router.get("/trials")
    def trials() -> list[Trial]:
        return service.trials()

    @router.get("/summary")
    def summary():
        return summarize(service.trials())

    @router.post("/trials", status_code=201)
    def create(body: TrialInput) -> Trial:
        with evaluation_errors():
            return service.create(body)

    @router.post("/trials/{key}/predict")
    def predict(key: str, body: PredictInput, request: Request) -> Trial:
        with evaluation_errors():
            return service.predict(key, request.app.state.llm, body.send_to_provider)

    @router.put("/trials/{key}/review")
    def review(key: str, body: Review) -> Trial:
        with evaluation_errors():
            return service.review(key, body)

    @router.delete("/trials/{key}", status_code=204)
    def delete(key: str):
        with evaluation_errors():
            service.delete(key)
        return Response(status_code=204)

    return router