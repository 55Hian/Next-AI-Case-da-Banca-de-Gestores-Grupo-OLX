"""Skill de mascaramento bancário (Regra 4) e redação de resposta ao solicitante."""

from __future__ import annotations

import re
from typing import Any, Dict, Optional


def mascarar_dados_bancarios(conta_destino: Optional[str], forma: Optional[str]) -> Optional[str]:
    """Aplica deterministicamente a Regra 4: máx. 4 últimos dígitos; omite código de barras."""
    forma_up = (forma or "").upper()
    conta = (conta_destino or "").strip()

    if not conta or forma_up == "BOLETO" or conta.upper().startswith("BOL:"):
        return None

    digitos = re.sub(r"\D", "", conta)
    if len(digitos) < 4:
        return None
    return f"final {digitos[-4:]}"


def formatar_valor_brl(valor: Optional[float]) -> str:
    if valor is None:
        return "valor não informado"
    s = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def formatar_data_br(data_iso: Optional[str]) -> str:
    if not data_iso or len(data_iso) != 10:
        return "data não informada"
    ano, mes, dia = data_iso.split("-")
    return f"{dia}/{mes}/{ano}"


def redigir_resposta(
    acao: str,
    solicitante_nome: str,
    pagamento: Optional[Dict[str, Any]] = None,
    fornecedor_citado: Optional[str] = None,
    motivo_falta: Optional[str] = None,
) -> str:
    """Redige resposta cordial em PT-BR (máx. 5 linhas) conforme política de atendimento."""
    primeiro_nome = (solicitante_nome or "").strip().split(" ")[0] or "olá"
    saudacao = f"Olá, {primeiro_nome}!"

    if acao == "enviar" and pagamento:
        forn = pagamento.get("favorecido") or fornecedor_citado or "o fornecedor informado"
        dt_br = formatar_data_br(pagamento.get("data"))
        vlr_br = formatar_valor_brl(pagamento.get("valor"))
        prot = pagamento.get("protocolo") or ""
        conta_masc = mascarar_dados_bancarios(
            pagamento.get("conta_destino"), pagamento.get("forma")
        )
        detalhe_conta = f" (conta {conta_masc})" if conta_masc else ""
        return (
            f"{saudacao}\n"
            f"Segue o comprovante do pagamento para {forn}, realizado em {dt_br}, "
            f"no valor de {vlr_br}{detalhe_conta}.\n"
            f"Protocolo: {prot}. Qualquer dúvida, estamos à disposição."
        )

    if acao == "pedir_informacao":
        forn_txt = f" para {fornecedor_citado}" if fornecedor_citado else ""
        detalhe = motivo_falta or "a data exata ou o valor do pagamento"
        return (
            f"{saudacao}\n"
            f"Para localizar o comprovante correto{forn_txt}, preciso de mais um detalhe.\n"
            f"Por favor, informe {detalhe} para prosseguirmos com o envio."
        )

    # acao == "escalar"
    return (
        f"{saudacao}\n"
        "Recebemos sua solicitação de comprovante e encaminhamos o caso para análise do time financeiro.\n"
        "Em breve a equipe retornará com o posicionamento."
    )
