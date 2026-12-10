from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from engines.identity import list_attributes, next_prompt, save_answer
from schemas.identity import Category, IdentityAttribute, IdentityInput, OnboardingPrompt


def identity_router(path: Path) -> APIRouter:
    router = APIRouter(prefix="/identity", tags=["identity"])

    @router.get("")
    def profile() -> list[IdentityAttribute]:
        return list_attributes(path)

    @router.get("/onboarding")
    def onboarding(
        skip: Annotated[list[Category] | None, Query()] = None,
    ) -> OnboardingPrompt | None:
        return next_prompt(path, skip or [])

    @router.post("/onboarding/{category}", status_code=201)
    def answer(category: Category, payload: IdentityInput) -> IdentityAttribute:
        attribute = save_answer(path, category, payload.value, "user_onboarding")
        if attribute is None:
            raise HTTPException(
                status_code=409,
                detail="This category already has a value. Edit it in Profile.",
            )
        return attribute

    @router.put("/{category}")
    def edit(category: Category, payload: IdentityInput) -> IdentityAttribute:
        attribute = save_answer(path, category, payload.value, "user_manual")
        if attribute is None:
            raise HTTPException(status_code=500, detail="The identity attribute was not saved.")
        return attribute

    return router