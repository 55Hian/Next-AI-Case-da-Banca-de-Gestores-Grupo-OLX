"""Entrypoint FastAPI da aplicação de atendimento de comprovantes de pagamento."""

from __future__ import annotations

import os

from dotenv import load_dotenv
from fastapi import FastAPI

from controller.demo_ui import demo_router
from controller.pedidos_controller import configurar_agente, router as pedidos_router
from services.agente_service import AgenteService

load_dotenv()


def criar_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(
        title="Agente de Comprovantes de Pagamento — Grupo OLX",
        description="Serviço FastAPI + Agente Híbrido + Motor de Política (6 regras) com HITL.",
        version="1.0.0",
    )

    caminho_db = db_path or os.getenv("DB_PATH", os.path.join("dados", "base_canonica.sqlite"))
    if os.path.exists(caminho_db):
        configurar_agente(AgenteService(caminho_db))

    app.include_router(demo_router)
    app.include_router(pedidos_router)
    return app


app = criar_app()
