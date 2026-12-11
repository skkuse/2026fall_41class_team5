"""API contract (P1-owned). Pydantic models are the single source of truth.

Pipeline: models -> FastAPI OpenAPI -> contracts/openapi.json -> frontend/src/lib/api-types.gen.ts
"""
