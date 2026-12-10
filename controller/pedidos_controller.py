"""Controller REST (Raia 2 - FastAPI): encapsula canais e orquestra o atendimento."""

from __future__ import annotations

import csv
import io
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from controller.schemas import PedidoRequest, PedidoResponse
from services.agente_service import AgenteService
from skills.redator_resposta import mascarar_dados_bancarios

router = APIRouter(prefix="/v1", tags=["Atendimento de Comprovantes"])

_agente_instance: AgenteService | None = None


def configurar_agente(agente: AgenteService) -> None:
    global _agente_instance
    _agente_instance = agente


def obter_agente() -> AgenteService:
    if _agente_instance is None:
        raise HTTPException(status_code=503, detail="Base canônica não inicializada.")
    return _agente_instance


@router.get("/health")
def health() -> Dict[str, Any]:
    if _agente_instance is None:
        return {"status": "ok", "llm_ativo": False}
    return {
        "status": "ok",
        "llm_ativo": _agente_instance.llm.ativo,
        "llm_provider": _agente_instance.llm.provider,
        "llm_model": _agente_instance.llm.model,
    }


@router.get("/solicitantes")
def listar_solicitantes(agente: AgenteService = Depends(obter_agente)) -> List[Dict[str, str]]:
    return sorted(agente.repo.solicitantes, key=lambda s: (s["area"], s["nome"]))


@router.post("/pedidos", response_model=PedidoResponse)
def processar_pedido_unitario(
    payload: PedidoRequest,
    agente: AgenteService = Depends(obter_agente),
) -> PedidoResponse:
    res = agente.processar_pedido(
        id_pedido=payload.id_pedido,
        texto=payload.texto,
        data_hora=payload.data_hora,
        email=payload.email,
        id_slack=payload.id_slack,
        area_informada=payload.area,
        solicitante_nome=payload.solicitante_nome,
        forcar_llm=payload.forcar_llm,
    )

    comp_resumo = None
    if res.pagamento and res.acao == "enviar":
        comp_resumo = {
            "protocolo": res.pagamento.get("protocolo"),
            "data": res.pagamento.get("data"),
            "valor": res.pagamento.get("valor"),
            "favorecido": res.pagamento.get("favorecido"),
            "forma": res.pagamento.get("forma"),
            "via": res.pagamento.get("via"),
            "conta_mascarada": mascarar_dados_bancarios(
                res.pagamento.get("conta_destino"), res.pagamento.get("forma")
            ),
            "arquivo": res.pagamento.get("arquivo"),
        }

    return PedidoResponse(
        id_pedido=res.id_pedido,
        acao=res.acao,  # type: ignore[arg-type]
        protocolo=res.protocolo,
        arquivo=res.arquivo,
        justificativa=res.justificativa,
        resposta_rascunho=res.resposta_rascunho,
        solicitante_nome=res.solicitante_nome,
        solicitante_area=res.solicitante_area,
        regra_aplicada=res.regra_aplicada,
        fornecedor_resolvido=res.fornecedor_resolvido,
        centro_custo=res.centro_custo,
        area_dona=res.area_dona,
        usou_llm=res.usou_llm,
        llm_modelo=agente.llm.model if res.usou_llm else None,
        comprovante_resumo=comp_resumo,
    )


@router.post("/pedidos/lote-csv")
async def processar_lote_csv(
    arquivo: UploadFile = File(...),
    agente: AgenteService = Depends(obter_agente),
) -> StreamingResponse:
    """Recebe um CSV no padrão pedidos.csv e devolve predicoes.csv preenchido."""
    conteudo = await arquivo.read()
    try:
        texto_csv = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto_csv = conteudo.decode("latin-1")

    reader = csv.DictReader(io.StringIO(texto_csv))
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=["id_pedido", "acao", "protocolo", "arquivo", "justificativa", "resposta_rascunho"],
    )
    writer.writeheader()

    for row in reader:
        res = agente.processar_pedido(
            id_pedido=(row.get("id_pedido") or "").strip(),
            texto=(row.get("texto") or "").strip(),
            data_hora=(row.get("data_hora") or "").strip(),
            email=(row.get("email") or "").strip().lower() or None,
            area_informada=(row.get("area") or "").strip() or None,
            solicitante_nome=(row.get("solicitante") or "").strip() or None,
        )
        writer.writerow({
            "id_pedido": res.id_pedido,
            "acao": res.acao,
            "protocolo": res.protocolo,
            "arquivo": res.arquivo,
            "justificativa": res.justificativa,
            "resposta_rascunho": res.resposta_rascunho,
        })

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=predicoes.csv"},
    )
