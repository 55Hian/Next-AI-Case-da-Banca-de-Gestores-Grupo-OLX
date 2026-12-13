"""Funções determinísticas de limpeza e padronização de campos de comprovantes."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any, Optional

from unidecode import unidecode

MESES_MAP = {
    "jan": 1, "janeiro": 1,
    "fev": 2, "feb": 2, "fevereiro": 2,
    "mar": 3, "marco": 3, "março": 3,
    "abr": 4, "apr": 4, "abril": 4,
    "mai": 5, "may": 5, "maio": 5,
    "jun": 6, "junho": 6,
    "jul": 7, "julho": 7,
    "ago": 8, "aug": 8, "agosto": 8,
    "set": 9, "sep": 9, "setembro": 9,
    "out": 10, "oct": 10, "outubro": 10,
    "nov": 11, "novembro": 11,
    "dez": 12, "dec": 12, "dezembro": 12,
}


def normalizar_texto(valor: Any) -> str:
    """Remove acentos, converte para minúsculas e colapsa espaços."""
    if valor is None:
        return ""
    texto = unidecode(str(valor)).lower().strip()
    return re.sub(r"\s+", " ", texto)


def normalizar_protocolo(valor: Any) -> Optional[str]:
    """Padroniza protocolos para o formato PAG-YYYY-NNNNNN."""
    if valor is None:
        return None
    s = str(valor).strip().upper()
    if not s:
        return None
    m = re.fullmatch(r"PAG[\s-]?(\d{4})[\s-]?(\d{6})", s)
    if m:
        return f"PAG-{m.group(1)}-{m.group(2)}"
    return None


def normalizar_cnpj(valor: Any) -> Optional[str]:
    """Extrai apenas dígitos do CNPJ; retorna 14 dígitos ou None."""
    if valor is None:
        return None
    digits = re.sub(r"\D", "", str(valor))
    if len(digits) == 14:
        return digits
    return None


def normalizar_data(valor: Any) -> Optional[str]:
    """Converte múltiplos formatos de data (incl. serial Excel) para YYYY-MM-DD."""
    if valor is None:
        return None
    if isinstance(valor, dt.datetime):
        return valor.date().isoformat()
    if isinstance(valor, dt.date):
        return valor.isoformat()
    if isinstance(valor, (int, float)):
        # Serial Excel (1899-12-30)
        if 30000 <= valor <= 70000:
            base = dt.date(1899, 12, 30)
            return (base + dt.timedelta(days=int(valor))).isoformat()
        return None

    s = str(valor).strip()
    if not s:
        return None

    # Remove sufixo de hora (ex: "2026-05-10 14:30:00" ou "10/05/2026T14:30:00")
    s_data = re.split(r"[T\s]+", s)[0] if re.match(r"^\d{2,4}[-/.]\d{1,2}[-/.]\d{2,4}[T\s]\d{1,2}:", s) else s

    # YYYY-MM-DD, YYYY/MM/DD ou YYYY.MM.DD
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s_data)
    if m:
        return _validar_data(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # YYYYMMDD
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s_data)
    if m:
        return _validar_data(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # DD/MM/YYYY ou DD-MM-YYYY ou DD.MM.YYYY
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s_data)
    if m:
        return _validar_data(int(m.group(3)), int(m.group(2)), int(m.group(1)))

    # DD/MM/YY
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2})", s_data)
    if m:
        return _validar_data(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))

    # DD-mon-YYYY ou "DD de mes de YYYY" (ex: 07-jan-2026, 07 de janeiro de 2026)
    s_norm = normalizar_texto(s)
    m = re.fullmatch(r"(\d{1,2})(?:[-/ ]+| de )([a-z]+)(?:[-/ ]+| de )(\d{4})", s_norm)
    if m:
        mes = MESES_MAP.get(m.group(2))
        if mes:
            return _validar_data(int(m.group(3)), mes, int(m.group(1)))

    # Serial Excel como string numérica
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        num = int(float(s))
        if 30000 <= num <= 70000:
            return (dt.date(1899, 12, 30) + dt.timedelta(days=num)).isoformat()

    return None


def _validar_data(ano: int, mes: int, dia: int) -> Optional[str]:
    try:
        if not (2000 <= ano <= 2100):
            return None
        return dt.date(ano, mes, dia).isoformat()
    except ValueError:
        return None


def normalizar_valor(valor: Any, em_centavos: bool = False) -> Optional[float]:
    """Converte valores monetários diversos para float positivo arredondado em 2 casas."""
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        num = float(valor) / 100.0 if em_centavos else float(valor)
        return round(num, 2) if num > 0 else None

    s = str(valor).strip()
    if not s:
        return None

    if em_centavos:
        # Nunca converte valor negativo em positivo; sinal '-' invalida o valor indexado (D6)
        if "-" in s:
            return None
        digits = re.sub(r"\D", "", s)
        if not digits:
            return None
        num = int(digits) / 100.0
        return round(num, 2) if num > 0 else None

    s = s.replace("R$", "").replace("BRL", "").replace(" ", "").strip()
    if not s:
        return None

    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")

    try:
        num = float(s)
        return round(num, 2) if num > 0 else None
    except ValueError:
        return None


def normalizar_forma(valor: Any) -> str:
    """Padroniza forma de pagamento para PIX, TED, BOLETO ou OUTRO."""
    t = normalizar_texto(valor)
    if not t:
        return "OUTRO"
    if "pix" in t:
        return "PIX"
    if "ted" in t:
        return "TED"
    if "bol" in t:
        return "BOLETO"
    return t.upper()


def normalizar_via(valor: Any) -> int:
    """Retorna 2 apenas para indicadores explícitos de segunda via; 1 caso contrário (D9)."""
    if valor is None:
        return 1
    t = normalizar_texto(valor)
    if t in {"2", "2.0", "2a", "2a via", "segunda", "segunda via"}:
        return 2
    return 1


def normalizar_centro_custo(valor: Any) -> Optional[str]:
    """Padroniza código de centro de custo (ex: CC-MKT-01) ou None se vazio."""
    if valor is None:
        return None
    s = str(valor).strip().upper()
    if not s or s in {"NONE", "NAN", "NULL", "-", "N/A"}:
        return None
    return s
