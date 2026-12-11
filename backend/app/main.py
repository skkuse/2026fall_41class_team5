"""App factory. OWNER: P6. Only wires routers; no business logic here."""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import errors
from app.contracts import chat as chat_contract
from app.features.auth import config as auth_config
from app.features.auth.mailer import build_sender
from app.routers import activity, admin, auth, briefing, chat, guide, notification, profile, system, timetable

SSE_EVENT_MODELS = (
    chat_contract.StatusEvent,
    chat_contract.DeltaEvent,
    chat_contract.ResetEvent,
    chat_contract.DoneEvent,
    chat_contract.ErrorEvent,
)


def create_app() -> FastAPI:
    auth_config.validate()  # fail closed: unknown CP_ENV / CP_AUTH_MODE, or dev-header outside dev
    build_sender()  # fail closed: refuses unimplemented CP_EMAIL_MODE (real delivery needs a decision gate)
    app = FastAPI(title="Campus Pilot API", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(auth_config.allowed_origins()),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "X-Dev-User"],
    )
    errors.install(app)
    for module in (system, profile, briefing, guide, chat, activity, timetable, auth, notification, admin):
        app.include_router(module.router, prefix="/api/v1")
    app.include_router(auth.me_router, prefix="/api/v1")
    if os.getenv("CP_BETA") == "1":
        from app.campus_life.chat_history_router import router as chat_history_router
        from app.campus_life.notices_router import router as notices_router
        from app.campus_life.review_router import router as review_router
        from app.campus_life.router import router as campus_life_router
        from app.campus_life.social_router import router as social_router

        app.include_router(campus_life_router, prefix="/api/v1", include_in_schema=False)
        app.include_router(notices_router, prefix="/api/v1", include_in_schema=False)
        app.include_router(social_router, prefix="/api/v1", include_in_schema=False)
        app.include_router(chat_history_router, prefix="/api/v1", include_in_schema=False)
        app.include_router(review_router, prefix="/api/v1", include_in_schema=False)

    base_openapi = app.openapi

    def openapi_with_sse():
        if app.openapi_schema:
            return app.openapi_schema
        schema = base_openapi()
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        for model in SSE_EVENT_MODELS:
            body = model.model_json_schema(ref_template="#/components/schemas/{model}", mode="serialization")
            components.update(body.pop("$defs", {}))
            body.setdefault("x-sse-event", model.EVENT)
            components[model.__name__] = body
        app.openapi_schema = schema
        return schema

    app.openapi = openapi_with_sse  # type: ignore[method-assign]
    return app


app = create_app()
