"""Schemas Pydantic da camada de entrada/saída da API FastAPI."""

from __future__ import annotations

from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field


class PedidoRequest(BaseModel):
    id_pedido: str = Field(default="DEMO-0001", min_length=1)
    canal: Literal["csv", "slack", "email", "teams", "demo"] = "demo"
    data_hora: Optional[str] = Field(
        default="2026-11-25 14:00",
        description="Data/hora de referência do pedido (usada para datas relativas como 'ontem').",
    )
    email: Optional[str] = None
    id_slack: Optional[str] = None
    solicitante_nome: Optional[str] = None
    area: Optional[str] = None
    texto: str = Field(..., min_length=1, description="Texto livre da solicitação de comprovante.")
    forcar_llm: bool = Field(
        default=False,
        description="Se true e LLM estiver configurada no .env, aciona a LLM em nuvem na extração e redação.",
    )


class PedidoResponse(BaseModel):
    id_pedido: str
    acao: Literal["enviar", "pedir_informacao", "escalar"]
    protocolo: str
    arquivo: str
    justificativa: str
    resposta_rascunho: str
    solicitante_nome: str
    solicitante_area: str
    regra_aplicada: str
    fornecedor_resolvido: Optional[str] = None
    centro_custo: Optional[str] = None
    area_dona: Optional[str] = None
    usou_llm: bool = False
    llm_modelo: Optional[str] = None
    comprovante_resumo: Optional[Dict[str, Any]] = None
