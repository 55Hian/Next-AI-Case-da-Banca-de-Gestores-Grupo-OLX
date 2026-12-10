"""Skill de extração estruturada de entidades em linguagem natural (PT-BR)."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Optional

from tratamento.normalizadores import MESES_MAP, normalizar_cnpj, normalizar_protocolo, normalizar_texto


@dataclass
class EntidadesPedido:
    protocolo: Optional[str] = None
    cnpj: Optional[str] = None
    data_exata: Optional[str] = None          # YYYY-MM-DD
    mes_referencia: Optional[str] = None      # YYYY-MM
    valor: Optional[float] = None
    valor_aproximado: bool = False
    forma: Optional[str] = None
    eh_folha: bool = False
    texto_limpo: str = ""

    def tem_filtro_alem_fornecedor(self) -> bool:
        """Indica se há protocolo, data, mês, valor ou folha além do fornecedor."""
        return any([
            self.protocolo is not None,
            self.data_exata is not None,
            self.mes_referencia is not None,
            self.valor is not None,
            self.eh_folha,
        ])


def _limpar_assinatura_email(texto: str) -> str:
    """Remove saudações e assinaturas típicas de e-mail para reduzir ruído no NLP."""
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    filtradas = []
    for linha in linhas:
        low = normalizar_texto(linha)
        if re.match(r"^(ola|oi|bom dia|boa tarde|boa noite),?\s*(time\s+financeiro|pessoal|equipe)?[,!.]*$", low):
            continue
        if re.match(r"^(obrigad[oa]|abs|abracos|atenciosamente|att|grato|grata)[,!.]*$", low):
            break
        filtradas.append(linha)
    return " ".join(filtradas) if filtradas else texto.strip()


def _parse_ref_date(data_hora_ref: Optional[str]) -> dt.date:
    if not data_hora_ref:
        return dt.date(2026, 12, 1)
    s = str(data_hora_ref).strip()
    # Timestamp unix (Slack)
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return dt.datetime.fromtimestamp(float(s), tz=dt.timezone.utc).date()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return dt.date(2026, 12, 1)


def extrair_entidades(texto: str, data_hora_ref: Optional[str] = None) -> EntidadesPedido:
    """Extrai protocolo, CNPJ, data (exata/mês/relativa), valor (exato/aprox.) e forma."""
    limpo = _limpar_assinatura_email(texto)
    norm = normalizar_texto(limpo)
    ref_date = _parse_ref_date(data_hora_ref)
    ano_ref = ref_date.year

    ent = EntidadesPedido(texto_limpo=limpo)

    # 1. Protocolo explícito
    m_prot = re.search(r"\bPAG-?\d{4}-?\d{6}\b", limpo, flags=re.IGNORECASE)
    if m_prot:
        ent.protocolo = normalizar_protocolo(m_prot.group(0))

    # 2. CNPJ explícito
    m_cnpj = re.search(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b", limpo)
    if m_cnpj:
        ent.cnpj = normalizar_cnpj(m_cnpj.group(0))

    # 3. Forma de pagamento e menção a Folha de Pagamento (CC-RH-02)
    if re.search(r"\bfolha\b", norm):
        ent.eh_folha = True
    if re.search(r"\bpix\b", norm):
        ent.forma = "PIX"
    elif re.search(r"\bted\b", norm):
        ent.forma = "TED"
    elif re.search(r"\bboleto\b|\bbol\.", norm):
        ent.forma = "BOLETO"

    # 4. Valor aproximado ("cerca de R$ 8,2 mil", "uns R$ 15,4 mil", "aproximadamente 12 mil")
    m_aprox = re.search(
        r"(?:cerca\s+de|uns|umas|aproximadamente|por\s+volta\s+de|em\s+torno\s+de|~)?\s*"
        r"(?:r\$\s*)?(\d+(?:[.,]\d+)?)\s*mil\b",
        norm,
    )
    if m_aprox:
        num = float(m_aprox.group(1).replace(",", ".")) * 1000.0
        ent.valor = round(num, 2)
        ent.valor_aproximado = True
    else:
        # Valor com "cerca de / uns / aproximadamente" sem "mil"
        m_aprox2 = re.search(
            r"(?:cerca\s+de|uns|umas|aproximadamente|por\s+volta\s+de|em\s+torno\s+de)\s*"
            r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)",
            norm,
        )
        if m_aprox2:
            raw_v = m_aprox2.group(1).replace(".", "").replace(",", ".")
            try:
                ent.valor = round(float(raw_v), 2)
                ent.valor_aproximado = True
            except ValueError:
                pass
        else:
            # Valor exato com centavos (R$ 1.234,56 ou 27.907,02 ou 756,90)
            m_val = re.search(
                r"(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2})",
                norm,
            )
            if m_val:
                raw_v = m_val.group(1).replace(".", "").replace(",", ".")
                try:
                    ent.valor = round(float(raw_v), 2)
                except ValueError:
                    pass
            else:
                # Valor inteiro explícito sem centavos (ex: "R$ 43", "valor de 43", "500 reais")
                m_int = re.search(
                    r"(?:r\$\s*|valor\s+de\s+(?:r\$\s*)?)(\d{1,3}(?:\.\d{3})+|\d+)(?!\s*(?:/|-|de\s+[a-z]))|"
                    r"\b(\d{1,3}(?:\.\d{3})+|\d+)\s*reais\b",
                    norm,
                )
                if m_int:
                    raw_i = (m_int.group(1) or m_int.group(2)).replace(".", "")
                    try:
                        ent.valor = round(float(raw_i), 2)
                    except ValueError:
                        pass

    # 5. Data exata: YYYY-MM-DD
    m_iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", norm)
    if m_iso:
        try:
            ent.data_exata = dt.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))).isoformat()
        except ValueError:
            pass

    # Data exata: DD/MM/YYYY ou DD/MM
    if not ent.data_exata:
        m_dmy = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", norm)
        if m_dmy:
            dia, mes = int(m_dmy.group(1)), int(m_dmy.group(2))
            ano_str = m_dmy.group(3)
            ano = ano_ref if not ano_str else (2000 + int(ano_str) if len(ano_str) == 2 else int(ano_str))
            try:
                ent.data_exata = dt.date(ano, mes, dia).isoformat()
            except ValueError:
                pass

    # Data exata por extenso: "13 de maio", "1 de janeiro de 2026"
    if not ent.data_exata:
        meses_pat = "|".join(sorted(MESES_MAP.keys(), key=len, reverse=True))
        m_ext = re.search(rf"\b(\d{{1,2}})\s+de\s+({meses_pat})(?:\s+de\s+(20\d{{2}}))?\b", norm)
        if m_ext:
            dia = int(m_ext.group(1))
            mes = MESES_MAP[m_ext.group(2)]
            ano = int(m_ext.group(3)) if m_ext.group(3) else ano_ref
            try:
                ent.data_exata = dt.date(ano, mes, dia).isoformat()
            except ValueError:
                pass

    # Datas relativas: "ontem", "anteontem", "hoje"
    if not ent.data_exata:
        if re.search(r"\banteontem\b", norm):
            ent.data_exata = (ref_date - dt.timedelta(days=2)).isoformat()
        elif re.search(r"\bontem\b", norm):
            ent.data_exata = (ref_date - dt.timedelta(days=1)).isoformat()
        elif re.search(r"\bhoje\b", norm):
            ent.data_exata = ref_date.isoformat()

    # Somente mês de referência: "de março", "em outubro", "referente a maio"
    if not ent.data_exata:
        meses_full = [
            "janeiro", "fevereiro", "marco", "abril", "maio", "junho",
            "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
        ]
        m_mes = re.search(
            rf"\b(?:de|em|referente\s+a|mes\s+de|no\s+mes\s+de|para)\s+({'|'.join(meses_full)})\b",
            norm,
        )
        if m_mes:
            mes_num = MESES_MAP[m_mes.group(1)]
            ent.mes_referencia = f"{ano_ref:04d}-{mes_num:02d}"

    return ent
