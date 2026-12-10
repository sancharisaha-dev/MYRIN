import sqlite3
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from engines.memory import MemoryEngine
from schemas.memory import ConversationInput, Kind, MemoryInput, Status, TurnInput
from services.retrieval import IndexUnavailable


@contextmanager
def memory_errors():
    try:
        yield
    except KeyError as exc:
        raise HTTPException(404, "Record not found.") from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "An identical memory already exists.") from exc
    except IndexUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


def memory_router(engine: MemoryEngine) -> APIRouter:
    router = APIRouter(tags=["memory"])

    @router.get("/conversations")
    def conversations():
        return engine.conversations()

    @router.post("/conversations", status_code=201)
    def create_conversation(body: ConversationInput):
        return engine.create_conversation(body.title)

    @router.get("/conversations/{key}/turns")
    def turns(key: str):
        with memory_errors():
            return engine.turns(key)

    @router.post("/conversations/{key}/turns", status_code=201)
    def add_turn(key: str, body: TurnInput):
        with memory_errors():
            return engine.add_turn(key, body.content)

    @router.delete("/conversations/{key}", status_code=204)
    def delete_conversation(key: str):
        with memory_errors():
            engine.delete_conversation(key)
        return Response(status_code=204)

    @router.get("/memories")
    def memories(
        status: Status | None = None,
        kind: Kind | None = None,
        keyword: Annotated[str, Query(max_length=4000)] = "",
        query: Annotated[str, Query(max_length=4000)] = "",
    ):
        if query.strip() and status not in (None, "confirmed"):
            raise HTTPException(422, "Semantic recall searches confirmed memories.")
        with memory_errors():
            return engine.list_memories(status, kind, keyword.strip(), query.strip())

    @router.post("/memories", status_code=201)
    def add_memory(body: MemoryInput):
        key = engine.add_memory(body)
        if key is None:
            raise HTTPException(409, "An identical memory already exists.")
        return {"id": key}

    @router.put("/memories/{key}", status_code=204)
    def edit_memory(key: str, body: MemoryInput):
        with memory_errors():
            engine.revise(key, item=body)
        return Response(status_code=204)

    @router.patch("/memories/{key}/{status}", status_code=204)
    def change_status(key: str, status: Status):
        with memory_errors():
            engine.revise(key, status=status)
        return Response(status_code=204)

    @router.get("/memories/{key}/history")
    def history(key: str):
        with memory_errors():
            return engine.history(key)

    @router.delete("/memories/{key}", status_code=204)
    def delete_memory(key: str):
        with memory_errors():
            engine.delete(key)
        return Response(status_code=204)

    return router