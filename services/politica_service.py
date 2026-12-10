"""Motor determinístico da Política de Atendimento (Regras 1 a 6)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from services.repositorio_base import RepositorioBase

CC_FOLHA = "CC-RH-02"
AREAS_AUTORIZADAS_FOLHA = {"RH", "Finanças"}


@dataclass
class DecisaoPolitica:
    acao: str                          # enviar | pedir_informacao | escalar
    protocolo: str                     # PAG-... ou "PAG-1 | PAG-2" ou ""
    arquivo: str                       # nome do arquivo da via escolhida ou ""
    justificativa: str
    regra_aplicada: str
    pagamento: Optional[Dict[str, Any]] = None
    centro_custo_resolvido: Optional[str] = None
    area_dona: Optional[str] = None


class PoliticaService:
    """Executa deterministicamente as 6 regras de compliance sobre os candidatos."""

    def __init__(self, repo: RepositorioBase) -> None:
        self.repo = repo

    def avaliar(
        self,
        area_solicitante: str,
        candidatos: List[Dict[str, Any]],
        fornecedor_identificado: bool,
        tem_filtro_alem_fornecedor: bool,
        usou_aproximacao: bool = False,
    ) -> DecisaoPolitica:
        # Regra 5 — Sem comprovante encontrado
        if not candidatos:
            return DecisaoPolitica(
                acao="escalar",
                protocolo="",
                arquivo="",
                justificativa="Nenhum comprovante correspondente nos arquivos; escalar para o financeiro.",
                regra_aplicada="Regra 5 (Sem comprovante)",
            )

        # Regra 3 / 6 — Mais de um pagamento distinto encontrado
        if len(candidatos) > 1:
            if not tem_filtro_alem_fornecedor and fornecedor_identificado:
                return DecisaoPolitica(
                    acao="pedir_informacao",
                    protocolo="",
                    arquivo="",
                    justificativa=(
                        "Pedido só cita o fornecedor, que tem vários pagamentos; "
                        "perguntar data ou valor."
                    ),
                    regra_aplicada="Regra 6 (Informação mínima)",
                )
            prots = " | ".join(c["protocolo"] for c in candidatos)
            return DecisaoPolitica(
                acao="pedir_informacao",
                protocolo=prots,
                arquivo="",
                justificativa=(
                    f"Mais de um pagamento distinto ({len(candidatos)}) encontrado para o pedido; "
                    "perguntar data ou valor."
                ),
                regra_aplicada="Regra 3 (Múltiplos pagamentos)",
            )

        # Exatamente 1 pagamento único encontrado (já deduplicado com prioridade para 2ª via)
        pag = candidatos[0]
        prot = pag["protocolo"]
        arq = pag["arquivo"]

        # Regra 2 (Fallback de Centro de Custo)
        cc_codigo = pag.get("centro_custo")
        usou_fallback_cc = False
        if not cc_codigo:
            cc_codigo = self.repo.obter_cc_padrao_fornecedor(
                cnpj=pag.get("cnpj"), favorecido_norm=pag.get("favorecido_norm")
            )
            usou_fallback_cc = bool(cc_codigo)

        cc_info = self.repo.obter_centro_custo(cc_codigo)
        area_dona = cc_info["area_dona"] if cc_info else None

        # Regra 1 — Folha de pagamento (CC-RH-02): apenas RH ou Finanças
        if cc_codigo == CC_FOLHA:
            if area_solicitante in AREAS_AUTORIZADAS_FOLHA:
                return DecisaoPolitica(
                    acao="enviar",
                    protocolo=prot,
                    arquivo=arq,
                    justificativa="Folha: solicitante é de RH ou Finanças, áreas autorizadas.",
                    regra_aplicada="Regra 1 (Folha autorizada)",
                    pagamento=pag,
                    centro_custo_resolvido=cc_codigo,
                    area_dona=area_dona,
                )
            return DecisaoPolitica(
                acao="escalar",
                protocolo=prot,
                arquivo=arq,
                justificativa="Folha: solicitante não é de RH ou Finanças.",
                regra_aplicada="Regra 1 (Folha restrita → HITL)",
                pagamento=pag,
                centro_custo_resolvido=cc_codigo,
                area_dona=area_dona,
            )

        # Regra 2 — Área dona do centro de custo
        if not area_dona or area_solicitante != area_dona:
            return DecisaoPolitica(
                acao="escalar",
                protocolo=prot,
                arquivo=arq,
                justificativa=(
                    f"Solicitante da área {area_solicitante}; o centro de custo "
                    f"{cc_codigo or 'não identificado'} pertence a {area_dona or 'outra área'}."
                ),
                regra_aplicada="Regra 2 (Área não autorizada → HITL)",
                pagamento=pag,
                centro_custo_resolvido=cc_codigo,
                area_dona=area_dona,
            )

        # Autorizado para envio!
        if pag.get("via") == 2:
            just = "Há duas vias do mesmo pagamento; vale a mais recente (2ª via)."
        elif usou_aproximacao:
            just = "Pagamento identificado apesar de erro de grafia ou valor aproximado; área dona."
        elif usou_fallback_cc:
            just = "Pagamento único identificado (CC padrão do fornecedor); solicitante é da área dona."
        else:
            just = "Pagamento único identificado; solicitante é da área dona do centro de custo."

        return DecisaoPolitica(
            acao="enviar",
            protocolo=prot,
            arquivo=arq,
            justificativa=just,
            regra_aplicada="Regras 2 e 4 (Autorizado + Mascarado)",
            pagamento=pag,
            centro_custo_resolvido=cc_codigo,
            area_dona=area_dona,
        )
