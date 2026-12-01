"""FastAPI application factory and the module-level ``app`` for uvicorn."""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from agent.graph import build_graph
from db.database import init_db
from db.seed import seed_if_empty
from decision_engine.models import InvalidDecisionInputError

from .routes import AppContext, router

load_dotenv()


def default_db_path() -> str:
    return os.getenv("PROCUREMENT_DB", "./data/procurement.db")


def create_app(db_path: str | None = None, reviewer: Any = None, chat_client: Any = None) -> FastAPI:
    """Build the app bound to a database path (testable with a temp file)."""
    db_path = db_path or default_db_path()
    init_db(db_path)
    seed_if_empty(db_path)

    graph = build_graph(db_path, reviewer=reviewer)

    app = FastAPI(title="Procurement Decision Agent", version="0.1.0")
    app.state.ctx = AppContext(db_path=db_path, graph=graph, chat_client=chat_client)

    @app.exception_handler(InvalidDecisionInputError)
    async def handle_invalid_input(request: Request, exc: InvalidDecisionInputError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    app.include_router(router)
    return app


app = create_app()
