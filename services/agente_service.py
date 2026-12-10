"""Orquestrador do Agente de Comprovantes (Camadas 2, 3, 5 e 6 do fluxo TO-BE)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

from services.politica_service import PoliticaService
from services.repositorio_base import RepositorioBase
from skills.extrator_entidades import EntidadesPedido, extrair_entidades
from skills.llm_client import LLMClient
from skills.normalizador_fornecedor import MatchFornecedor, NormalizadorFornecedor
from skills.redator_resposta import redigir_resposta


@dataclass
class ResultadoAtendimento:
    id_pedido: str
    acao: str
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
    pagamento: Optional[Dict[str, Any]] = None


class AgenteService:
    """Coordena extração de entidades, validação mínima, busca canônica, política e redação."""

    def __init__(self, db_path: str) -> None:
        self.repo = RepositorioBase(db_path)
        self.normalizador = NormalizadorFornecedor(self.repo.fornecedores)
        self.politica = PoliticaService(self.repo)
        self.llm = LLMClient()

    def processar_pedido(
        self,
        id_pedido: str,
        texto: str,
        data_hora: Optional[str] = None,
        email: Optional[str] = None,
        id_slack: Optional[str] = None,
        area_informada: Optional[str] = None,
        solicitante_nome: Optional[str] = None,
        forcar_llm: bool = False,
    ) -> ResultadoAtendimento:
        # Etapa 2c — Identifica solicitante e área real na aba solicitantes
        sol = self.repo.buscar_solicitante(email=email, id_slack=id_slack)
        nome_sol = sol["nome"] if sol else (solicitante_nome or "Solicitante")
        area_sol = sol["area"] if sol else (area_informada or "Desconhecida")

        # Etapa 3 — Extração estruturada de entidades do texto livre (1ª linha local)
        ent: EntidadesPedido = extrair_entidades(texto, data_hora_ref=data_hora)

        # Etapa 5 (pré-check) — Identificação do fornecedor (exato ou fuzzy)
        match_forn: Optional[MatchFornecedor] = self.normalizador.identificar(
            ent.texto_limpo, cnpj=ent.cnpj
        )
        usou_llm = False

        # Fallback seletivo (ou forçado na demo) na API de LLM em nuvem (Opção C)
        precisa_llm = forcar_llm or (not ent.protocolo and not ent.eh_folha and match_forn is None)
        if precisa_llm and self.llm.ativo:
            dados_llm = self.llm.extrair_entidades_fallback(texto, str(data_hora or ""))
            if dados_llm:
                usou_llm = True
                if dados_llm.get("protocolo") and not ent.protocolo:
                    ent.protocolo = str(dados_llm["protocolo"]).strip().upper()
                if dados_llm.get("eh_folha"):
                    ent.eh_folha = True
                if dados_llm.get("data_exata"):
                    ent.data_exata = str(dados_llm["data_exata"])
                elif forcar_llm and ent.data_exata and not any(ch.isdigit() for ch in ent.texto_limpo if ch == "/"):
                    # Se a LLM confirmou que não há data de pagamento (ex: "relatório hoje"), limpa falso positivo relativo
                    if "hoje" in ent.texto_limpo.lower():
                        ent.data_exata = None
                if dados_llm.get("mes_referencia") and not ent.mes_referencia:
                    ent.mes_referencia = str(dados_llm["mes_referencia"])
                if dados_llm.get("valor") is not None and ent.valor is None:
                    ent.valor = float(dados_llm["valor"])
                    ent.valor_aproximado = bool(dados_llm.get("valor_aproximado", False))
                if dados_llm.get("fornecedor") and match_forn is None:
                    match_forn = self.normalizador.identificar(
                        str(dados_llm["fornecedor"]), cnpj=dados_llm.get("cnpj")
                    )

        # Etapa 4 — Gate de Informação Mínima (Regra 6) ANTES de buscar candidatos completos
        # Caso 4a: texto não trouxe protocolo, folha, CNPJ nem fornecedor reconhecível
        if not ent.protocolo and not ent.eh_folha and match_forn is None and not ent.cnpj:
            if not ent.tem_filtro_alem_fornecedor():
                resp = redigir_resposta(
                    acao="pedir_informacao",
                    solicitante_nome=nome_sol,
                    motivo_falta="o nome do fornecedor e a data ou o valor do pagamento",
                )
                return ResultadoAtendimento(
                    id_pedido=id_pedido,
                    acao="pedir_informacao",
                    protocolo="",
                    arquivo="",
                    justificativa="Pedido sem informação mínima suficiente para identificar o pagamento; perguntar fornecedor e data ou valor.",
                    resposta_rascunho=resp,
                    solicitante_nome=nome_sol,
                    solicitante_area=area_sol,
                    regra_aplicada="Regra 6 (Informação mínima — Etapa 4)",
                    usou_llm=usou_llm,
                )

        # Caso 4b: pedido só cita o fornecedor (sem protocolo, data, mês nem valor)
        if not ent.tem_filtro_alem_fornecedor() and match_forn is not None:
            qtd = self.repo.contar_pagamentos_fornecedor(
                cnpj=match_forn.cnpj, favorecido_norm=match_forn.razao_norm
            )
            if qtd > 1:
                resp = redigir_resposta(
                    acao="pedir_informacao",
                    solicitante_nome=nome_sol,
                    fornecedor_citado=match_forn.razao_social,
                    motivo_falta="a data ou o valor do pagamento",
                )
                return ResultadoAtendimento(
                    id_pedido=id_pedido,
                    acao="pedir_informacao",
                    protocolo="",
                    arquivo="",
                    justificativa="Pedido só cita o fornecedor, que tem vários pagamentos; perguntar data ou valor.",
                    resposta_rascunho=resp,
                    solicitante_nome=nome_sol,
                    solicitante_area=area_sol,
                    regra_aplicada="Regra 6 (Informação mínima — Etapa 4)",
                    fornecedor_resolvido=match_forn.razao_social,
                    usou_llm=usou_llm,
                )

        # Etapa 6 — Consulta à Base Canônica (alimentada isoladamente pelo ETL)
        candidatos = self.repo.buscar_comprovantes(
            protocolo=ent.protocolo,
            cnpj=match_forn.cnpj if match_forn else ent.cnpj,
            favorecido_norm=match_forn.razao_norm if match_forn else None,
            centro_custo="CC-RH-02" if ent.eh_folha else None,
            data_exata=ent.data_exata,
            mes_referencia=ent.mes_referencia,
            valor=ent.valor,
            valor_aproximado=ent.valor_aproximado,
            forma=ent.forma,
        )

        # Etapas 7 a 12 — Motor de Política Determinístico (Regras 1 a 5)
        usou_aprox = ent.valor_aproximado or (
            match_forn is not None and match_forn.metodo.startswith("fuzzy")
        )
        decisao = self.politica.avaliar(
            area_solicitante=area_sol,
            candidatos=candidatos,
            fornecedor_identificado=match_forn is not None,
            tem_filtro_alem_fornecedor=ent.tem_filtro_alem_fornecedor(),
            usou_aproximacao=usou_aprox,
        )

        # Etapa 14 — Redação da resposta rascunho (≤ 5 linhas, dados mascarados)
        resp_rascunho = redigir_resposta(
            acao=decisao.acao,
            solicitante_nome=nome_sol,
            pagamento=decisao.pagamento,
            fornecedor_citado=match_forn.razao_social if match_forn else None,
        )
        if forcar_llm and self.llm.ativo:
            from skills.redator_resposta import formatar_data_br, formatar_valor_brl, mascarar_dados_bancarios

            dados_seguros: Dict[str, Any] = {
                "fornecedor": (decisao.pagamento or {}).get("favorecido") or (match_forn.razao_social if match_forn else None),
                "data": formatar_data_br((decisao.pagamento or {}).get("data")) if decisao.pagamento else None,
                "valor": formatar_valor_brl((decisao.pagamento or {}).get("valor")) if decisao.pagamento else None,
                "protocolo": decisao.protocolo or None,
                "conta_mascarada": (
                    mascarar_dados_bancarios(decisao.pagamento.get("conta_destino"), decisao.pagamento.get("forma"))
                    if decisao.pagamento
                    else None
                ),
            }
            texto_llm = self.llm.redigir_resposta_llm(
                acao=decisao.acao,
                solicitante_nome=nome_sol,
                justificativa=decisao.justificativa,
                dados_seguros=dados_seguros,
            )
            if texto_llm and len([l for l in texto_llm.splitlines() if l.strip()]) <= 5:
                resp_rascunho = texto_llm
                usou_llm = True

        return ResultadoAtendimento(
            id_pedido=id_pedido,
            acao=decisao.acao,
            protocolo=decisao.protocolo,
            arquivo=decisao.arquivo,
            justificativa=decisao.justificativa,
            resposta_rascunho=resp_rascunho,
            solicitante_nome=nome_sol,
            solicitante_area=area_sol,
            regra_aplicada=decisao.regra_aplicada,
            fornecedor_resolvido=match_forn.razao_social if match_forn else None,
            centro_custo=decisao.centro_custo_resolvido,
            area_dona=decisao.area_dona,
            usou_llm=usou_llm,
            pagamento=decisao.pagamento,
        )
