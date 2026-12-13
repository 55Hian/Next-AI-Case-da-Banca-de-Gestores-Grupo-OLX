"""Parsers tolerantes a falhas para comprovantes em XML, TXT e Excel."""

from __future__ import annotations

import os
import re
from collections import Counter
from typing import Any, Dict, List

import openpyxl
from lxml import etree

from tratamento.normalizadores import (
    normalizar_centro_custo,
    normalizar_cnpj,
    normalizar_data,
    normalizar_forma,
    normalizar_protocolo,
    normalizar_texto,
    normalizar_valor,
    normalizar_via,
)

# Mapa de sinônimos dos 27 rótulos de colunas identificados nos 25 arquivos Excel
EXCEL_COL_MAP = {
    "protocolo": "protocolo",
    "id": "protocolo",
    "data": "data",
    "dt. pagamento": "data",
    "dt pagamento": "data",
    "data_pgto": "data",
    "valor": "valor",
    "valor (r$)": "valor",
    "vlr": "valor",
    "favorecido": "favorecido",
    "fornecedor": "favorecido",
    "razao_social": "favorecido",
    "cnpj": "cnpj",
    "cnpj/cpf": "cnpj",
    "centro de custo": "centro_custo",
    "c. custo": "centro_custo",
    "cc": "centro_custo",
    "forma": "forma",
    "meio de pagamento": "forma",
    "tipo": "forma",
    "conta destino": "conta_destino",
    "conta_destino": "conta_destino",
    "dados bancarios": "conta_destino",
    "dados_bancarios": "conta_destino",
    "destino": "conta_destino",
    "conta": "conta_destino",
    "via": "via",
    "emissao": "via",
}

_AMP_RE = re.compile(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)")
_XML_BLOCK_RE = re.compile(
    r"(<pagamento\b.*?</pagamento>|<Registro\b.*?</Registro>)",
    flags=re.DOTALL,
)
_VIA_EXATA_RE = re.compile(r"^(?:1|2|1\.0|2\.0|1a|2a|1a via|2a via|primeira|segunda|segunda via|original)$")
_CONTA_DEST_RE = re.compile(r"^(?:BOL:.*|\d{3}/\d{3,5}/[\d-]+|\d{15,})$", flags=re.IGNORECASE)


def _classificar_ultimo_campo_txt(valor: str) -> str:
    """Classifica o 8º campo de uma linha TXT com 8 colunas via regex estrito (D8)."""
    s = valor.strip()
    if not s:
        return "vazio"
    if _VIA_EXATA_RE.fullmatch(normalizar_texto(s)):
        return "via"
    if _CONTA_DEST_RE.fullmatch(s):
        return "conta_destino"
    return "ambiguo"


def _str_bruto(valor: Any) -> str:
    return str(valor).strip() if valor is not None else ""


def _registrar_quarentena(
    quarentena: List[Dict[str, Any]] | None,
    origem: str,
    arquivo: str,
    motivo: str,
    protocolo: Any = "",
    data: Any = "",
    valor: Any = "",
    favorecido: Any = "",
    cnpj: Any = "",
    centro_custo: Any = "",
    forma: Any = "",
    conta_destino: Any = "",
    via: Any = "",
    linha_bruta: str = "",
) -> None:
    if quarentena is None:
        return
    quarentena.append({
        "origem": origem,
        "arquivo": arquivo,
        "motivo": motivo,
        "protocolo_bruto": _str_bruto(protocolo),
        "data_bruta": _str_bruto(data),
        "valor_bruto": _str_bruto(valor),
        "favorecido_bruto": _str_bruto(favorecido),
        "cnpj_bruto": _str_bruto(cnpj),
        "centro_custo_bruto": _str_bruto(centro_custo),
        "forma_bruta": _str_bruto(forma),
        "conta_destino_bruta": _str_bruto(conta_destino),
        "via_bruta": _str_bruto(via),
        "linha_bruta": linha_bruta,
    })


def _montar_registro(
    origem: str,
    arquivo: str,
    protocolo: Any,
    data: Any,
    valor: Any,
    favorecido: Any,
    cnpj: Any,
    centro_custo: Any,
    forma: Any,
    conta_destino: Any,
    via: Any,
    stats: Counter,
    em_centavos: bool = False,
    quarentena: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any] | None:
    """Normaliza e valida um registro individual; preserva brutos e alimenta quarentena."""
    stats[f"{origem}_brutos"] += 1

    prot_norm = normalizar_protocolo(protocolo)
    data_norm = normalizar_data(data)
    valor_norm = normalizar_valor(valor, em_centavos=em_centavos)
    cnpj_norm = normalizar_cnpj(cnpj)
    cc_norm = normalizar_centro_custo(centro_custo)
    forma_norm = normalizar_forma(forma)
    via_norm = normalizar_via(via)
    fav_str = _str_bruto(favorecido)
    conta_str = _str_bruto(conta_destino)

    if not prot_norm:
        stats[f"{origem}_protocolo_invalido"] += 1
        _registrar_quarentena(
            quarentena=quarentena,
            origem=origem,
            arquivo=arquivo,
            motivo="protocolo_invalido",
            protocolo=protocolo,
            data=data,
            valor=valor,
            favorecido=favorecido,
            cnpj=cnpj,
            centro_custo=centro_custo,
            forma=forma,
            conta_destino=conta_destino,
            via=via,
        )
        return None
    if not data_norm:
        stats[f"{origem}_data_invalida"] += 1
    if valor_norm is None:
        stats[f"{origem}_valor_invalido"] += 1
    if not cnpj_norm:
        stats[f"{origem}_cnpj_invalido"] += 1
    if not cc_norm:
        stats[f"{origem}_cc_ausente"] += 1

    stats[f"{origem}_validos"] += 1
    return {
        "protocolo": prot_norm,
        "data": data_norm,
        "data_original": _str_bruto(data),
        "valor": valor_norm,
        "valor_original": _str_bruto(valor),
        "favorecido": fav_str,
        "favorecido_norm": normalizar_texto(fav_str),
        "cnpj": cnpj_norm,
        "cnpj_original": _str_bruto(cnpj),
        "cnpj_enriquecido": 0,
        "centro_custo": cc_norm,
        "forma": forma_norm,
        "conta_destino": conta_str,
        "via": via_norm,
        "arquivo": arquivo,
        "origem": origem,
    }


def parse_xml_file(
    filepath: str,
    stats: Counter,
    quarentena: List[Dict[str, Any]] | None = None,
) -> List[Dict[str, Any]]:
    """Lê XMLs (v1 e v2, inclusive misturados ou malformados) com recuperação."""
    arquivo = os.path.basename(filepath)
    raw = open(filepath, "rb").read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
        stats["xml_latin1"] += 1

    # Escapa '&' soltos que quebram parsers XML estritos (ex: "Silva & Araújo")
    sanitized, n_amp = _AMP_RE.subn("&amp;", text)
    if n_amp > 0:
        stats["xml_amp_corrigidos"] += n_amp

    parser = etree.XMLParser(recover=True, encoding="utf-8")
    try:
        root = etree.fromstring(sanitized.encode("utf-8"), parser=parser)
    except etree.XMLSyntaxError:
        root = None

    elementos = []
    if root is not None and not parser.error_log:
        elementos = list(root)
    else:
        # Arquivo malformado/truncado: recupera bloco a bloco para não perder registros válidos
        stats["xml_arquivos_recuperados"] += 1
        for m in _XML_BLOCK_RE.finditer(sanitized):
            try:
                bloco = etree.fromstring(
                    m.group(1).encode("utf-8"),
                    parser=etree.XMLParser(recover=True, encoding="utf-8"),
                )
                if bloco is not None:
                    elementos.append(bloco)
            except etree.XMLSyntaxError:
                stats["xml_blocos_irrecuperaveis"] += 1

    registros: List[Dict[str, Any]] = []
    for el in elementos:
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag == "pagamento":
            fav_el = el.find("favorecido")
            fav_nome = fav_el.findtext("nome") if fav_el is not None else ""
            fav_cnpj = fav_el.findtext("cnpj") if fav_el is not None else ""
            conta_el = el.find("contaDestino")
            cod_barras = el.findtext("codigoBarras")
            if conta_el is not None:
                banco = conta_el.attrib.get("banco", "")
                ag = conta_el.attrib.get("agencia", "")
                cc_num = conta_el.attrib.get("conta", "")
                conta_dest = f"{banco}/{ag}/{cc_num}"
            elif cod_barras:
                conta_dest = f"BOL:{cod_barras.strip()}"
            else:
                conta_dest = ""
            seg_el = el.find("segundaVia")
            if seg_el is not None:
                seg_txt = normalizar_texto(seg_el.text)
                via = 1 if seg_txt in {"false", "nao", "0"} else 2
            else:
                via = 1

            reg = _montar_registro(
                origem="xml",
                arquivo=arquivo,
                protocolo=el.findtext("protocolo"),
                data=el.findtext("dataPagamento"),
                valor=el.findtext("valor"),
                favorecido=fav_nome,
                cnpj=fav_cnpj,
                centro_custo=el.findtext("centroCusto"),
                forma=el.findtext("tipo"),
                conta_destino=conta_dest,
                via=via,
                stats=stats,
                quarentena=quarentena,
            )
            if reg:
                registros.append(reg)

        elif tag == "Registro":
            fav_el = el.find("Fav")
            fav_nome = (fav_el.text or "").strip() if fav_el is not None else ""
            fav_cnpj = fav_el.attrib.get("cnpj", "") if fav_el is not None else ""
            conta_el = el.find("Conta")
            cod_el = el.find("CodBarras")
            if conta_el is not None and conta_el.text:
                conta_dest = conta_el.text.strip()
            elif cod_el is not None and cod_el.text:
                conta_dest = f"BOL:{cod_el.text.strip()}"
            else:
                conta_dest = ""

            reg = _montar_registro(
                origem="xml",
                arquivo=arquivo,
                protocolo=el.attrib.get("protocolo"),
                data=el.attrib.get("data"),
                valor=el.attrib.get("vlr"),
                favorecido=fav_nome,
                cnpj=fav_cnpj,
                centro_custo=el.findtext("CC"),
                forma=el.attrib.get("forma"),
                conta_destino=conta_dest,
                via=el.attrib.get("via", "1"),
                stats=stats,
                quarentena=quarentena,
            )
            if reg:
                registros.append(reg)

    return registros


def parse_txt_file(
    filepath: str,
    stats: Counter,
    quarentena: List[Dict[str, Any]] | None = None,
) -> List[Dict[str, Any]]:
    """Lê TXTs em 3 layouts (;, | e largura fixa 103) com detecção de encoding."""
    arquivo = os.path.basename(filepath)
    raw = open(filepath, "rb").read()
    if raw.startswith(b"\xef\xbb\xbf"):
        text = raw.decode("utf-8-sig")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
            stats["txt_arquivos_latin1"] += 1

    lines = [line.rstrip("\r\n") for line in text.splitlines() if line.strip()]
    if not lines:
        return []

    first = lines[0]
    registros: List[Dict[str, Any]] = []

    if ";" in first and first.lower().startswith("protocolo;"):
        # protocolo;data;valor;favorecido;cnpj;centro_custo;forma;conta_destino;via
        for line in lines[1:]:
            parts = line.split(";")
            if len(parts) < 8:
                stats["txt_linhas_descartadas"] += 1
                _registrar_quarentena(
                    quarentena=quarentena,
                    origem="txt",
                    arquivo=arquivo,
                    motivo="txt_colunas_insuficientes",
                    linha_bruta=line,
                )
                continue
            if len(parts) == 8:
                # D8: mapeia o 8º campo por regex estrito (sem injetar via em conta_destino ou vice-versa)
                prot_ok = normalizar_protocolo(parts[0]) is not None
                forma_ok = normalizar_forma(parts[6]) in {"PIX", "TED", "BOLETO"}
                tipo_8 = _classificar_ultimo_campo_txt(parts[7])
                if prot_ok and forma_ok and tipo_8 == "via":
                    parts = parts[:7] + ["", parts[7]]
                    stats["txt_8cols_recuperadas_regex"] += 1
                elif prot_ok and forma_ok and tipo_8 in {"conta_destino", "vazio"}:
                    parts = parts[:7] + [parts[7], "1"]
                    stats["txt_8cols_recuperadas_regex"] += 1
                else:
                    stats["txt_linhas_descartadas"] += 1
                    _registrar_quarentena(
                        quarentena=quarentena,
                        origem="txt",
                        arquivo=arquivo,
                        motivo="txt_colunas_insuficientes",
                        linha_bruta=line,
                    )
                    continue
            if len(parts) > 9:
                # Reagrupa caso haja ';' extra no nome do favorecido
                extra = len(parts) - 9
                parts = parts[:3] + [";".join(parts[3 : 4 + extra])] + parts[4 + extra :]
            reg = _montar_registro(
                origem="txt",
                arquivo=arquivo,
                protocolo=parts[0],
                data=parts[1],
                valor=parts[2],
                favorecido=parts[3],
                cnpj=parts[4],
                centro_custo=parts[5],
                forma=parts[6],
                conta_destino=parts[7],
                via=parts[8],
                stats=stats,
                quarentena=quarentena,
            )
            if reg:
                registros.append(reg)

    elif "|" in first:
        # data|favorecido|cnpj|valor|forma|centro_custo|protocolo|via|conta_destino
        for line in lines:
            parts = line.split("|")
            if len(parts) < 8:
                stats["txt_linhas_descartadas"] += 1
                _registrar_quarentena(
                    quarentena=quarentena,
                    origem="txt",
                    arquivo=arquivo,
                    motivo="txt_colunas_insuficientes",
                    linha_bruta=line,
                )
                continue
            if len(parts) == 8:
                # D8: mapeia o 8º campo por regex estrito (sem injetar via em conta_destino ou vice-versa)
                prot_ok = normalizar_protocolo(parts[6]) is not None
                forma_ok = normalizar_forma(parts[4]) in {"PIX", "TED", "BOLETO"}
                tipo_8 = _classificar_ultimo_campo_txt(parts[7])
                if prot_ok and forma_ok and tipo_8 == "via":
                    parts = parts[:7] + [parts[7], ""]
                    stats["txt_8cols_recuperadas_regex"] += 1
                elif prot_ok and forma_ok and tipo_8 == "conta_destino":
                    parts = parts[:7] + ["1", parts[7]]
                    stats["txt_8cols_recuperadas_regex"] += 1
                elif prot_ok and forma_ok and tipo_8 == "vazio":
                    parts = parts[:7] + ["1", ""]
                    stats["txt_8cols_recuperadas_regex"] += 1
                else:
                    stats["txt_linhas_descartadas"] += 1
                    _registrar_quarentena(
                        quarentena=quarentena,
                        origem="txt",
                        arquivo=arquivo,
                        motivo="txt_colunas_insuficientes",
                        linha_bruta=line,
                    )
                    continue
            if len(parts) > 9:
                extra = len(parts) - 9
                parts = [parts[0], "|".join(parts[1 : 2 + extra])] + parts[2 + extra :]
            reg = _montar_registro(
                origem="txt",
                arquivo=arquivo,
                protocolo=parts[6],
                data=parts[0],
                valor=parts[3],
                favorecido=parts[1],
                cnpj=parts[2],
                centro_custo=parts[5],
                forma=parts[4],
                conta_destino=parts[8],
                via=parts[7],
                stats=stats,
                quarentena=quarentena,
            )
            if reg:
                registros.append(reg)

    else:
        # Largura fixa (103 chars):
        # data(8) + valor_centavos(13) + cnpj(14) + favorecido(40) + cc(10) + protocolo(14) + forma(3) + via(1)
        for line in lines:
            if len(line) < 103:
                stats["txt_linhas_descartadas"] += 1
                _registrar_quarentena(
                    quarentena=quarentena,
                    origem="txt",
                    arquivo=arquivo,
                    motivo="txt_largura_fixa_truncada",
                    linha_bruta=line,
                )
                continue
            reg = _montar_registro(
                origem="txt",
                arquivo=arquivo,
                protocolo=line[85:99],
                data=line[0:8],
                valor=line[8:21],
                favorecido=line[35:75],
                cnpj=line[21:35],
                centro_custo=line[75:85],
                forma=line[99:102],
                conta_destino="",
                via=line[102:103],
                stats=stats,
                em_centavos=True,
                quarentena=quarentena,
            )
            if reg:
                registros.append(reg)

    return registros


def parse_excel_file(
    filepath: str,
    stats: Counter,
    quarentena: List[Dict[str, Any]] | None = None,
) -> List[Dict[str, Any]]:
    """Lê planilhas Excel multi-abas com cabeçalho em posição e nomes variáveis."""
    arquivo = os.path.basename(filepath)
    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
    registros: List[Dict[str, Any]] = []

    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_iter = ws.iter_rows(values_only=True)
            col_indices: Dict[str, int] = {}

            # D4: varre a aba sem limite arbitrário de 10 linhas até encontrar o cabeçalho
            for row in rows_iter:
                mapped: Dict[str, int] = {}
                for idx, cell in enumerate(row):
                    if cell is None:
                        continue
                    key = normalizar_texto(cell)
                    if key in EXCEL_COL_MAP:
                        mapped[EXCEL_COL_MAP[key]] = idx
                if "protocolo" in mapped and ("valor" in mapped or "favorecido" in mapped):
                    col_indices = mapped
                    break

            if not col_indices:
                stats["excel_abas_ignoradas"] += 1
                continue

            stats["excel_abas_lidas"] += 1
            for row in rows_iter:
                if not row or all(v is None or str(v).strip() == "" for v in row):
                    continue

                def _get(field: str) -> Any:
                    idx = col_indices.get(field)
                    return row[idx] if idx is not None and idx < len(row) else None

                reg = _montar_registro(
                    origem="excel",
                    arquivo=arquivo,
                    protocolo=_get("protocolo"),
                    data=_get("data"),
                    valor=_get("valor"),
                    favorecido=_get("favorecido"),
                    cnpj=_get("cnpj"),
                    centro_custo=_get("centro_custo"),
                    forma=_get("forma"),
                    conta_destino=_get("conta_destino"),
                    via=_get("via"),
                    stats=stats,
                    quarentena=quarentena,
                )
                if reg:
                    registros.append(reg)
    finally:
        wb.close()

    return registros
