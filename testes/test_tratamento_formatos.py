"""Testes automatizados dos parsers de formatos (XML, TXT, Excel) e deduplicação."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import openpyxl

from tratamento.etl_pipeline import deduplicar_por_protocolo
from tratamento.parsers import parse_excel_file, parse_txt_file, parse_xml_file


def test_parse_xml_misto_e_malformado(tmp_path: Path) -> None:
    xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<comprovantes>
  <pagamento>
    <protocolo>PAG-2026-000001</protocolo>
    <dataPagamento>07-jan-2026</dataPagamento>
    <valor moeda="BRL">R$ 1.250,50</valor>
    <tipo>Transferência PIX</tipo>
    <favorecido><nome>Silva & Araújo Ltda</nome><cnpj>99.100.200/0001-00</cnpj></favorecido>
    <contaDestino banco="001" agencia="1234" conta="56789-0"/>
    <centroCusto>CC-MKT-01</centroCusto>
  </pagamento>
  <Registro protocolo="PAG-2026-000002" data="15/02/26" vlr="980.40" forma="Bol." via="2">
    <Fav cnpj="99.101.201/0001-00">Mídia Horizonte S.A.</Fav>
    <CC></CC>
    <CodBarras>12345678901234567890123456789012345678901234567</CodBarras>
  </Registro>
  <Registro protocolo="PAG-TRUNCADO
</comprovantes>
"""
    fp = tmp_path / "lote_teste.xml"
    fp.write_text(xml_content, encoding="utf-8")

    stats = Counter()
    regs = parse_xml_file(str(fp), stats)

    assert len(regs) == 2
    assert regs[0]["protocolo"] == "PAG-2026-000001"
    assert regs[0]["data"] == "2026-01-07"
    assert regs[0]["valor"] == 1250.50
    assert regs[0]["forma"] == "PIX"
    assert regs[0]["favorecido"] == "Silva & Araújo Ltda"

    assert regs[1]["protocolo"] == "PAG-2026-000002"
    assert regs[1]["data"] == "2026-02-15"
    assert regs[1]["valor"] == 980.40
    assert regs[1]["forma"] == "BOLETO"
    assert regs[1]["via"] == 2
    assert regs[1]["centro_custo"] is None


def test_parse_txt_tres_layouts_e_latin1(tmp_path: Path) -> None:
    # 1. Delimitado por ; com cabeçalho em Latin-1
    f_semi = tmp_path / "semi.txt"
    f_semi.write_bytes(
        (
            "protocolo;data;valor;favorecido;cnpj;centro_custo;forma;conta_destino;via\n"
            "PAG-2026-000010;2026-03-10;500,00;Gráfica São José Ltda;99.100.200/0001-00;CC-MKT-01;Pix;001/1111/22222-3;1\n"
        ).encode("latin-1")
    )

    # 2. Delimitado por | sem cabeçalho
    f_pipe = tmp_path / "pipe.txt"
    f_pipe.write_text(
        "2026-04-02|Alvorada Consultoria S.A.|99.300.842/0001-00|5073,90|Transf. TED|CC-RH-04|PAG-2026-000011|2|001/1706/12631-5\n",
        encoding="utf-8",
    )

    # 3. Largura fixa (103 caracteres)
    linha_fixa = (
        "20260520"                                      # data (8)
        + "0000000123456"                               # valor centavos (13) -> 1234.56
        + "99100200000100"                              # cnpj (14)
        + "FORNECEDOR FIXO LTDA".ljust(40)              # favorecido (40)
        + "CC-TEC-01".ljust(10)                         # cc (10)
        + "PAG2026000012 "                              # protocolo sem hifen (14)
        + "PIX"                                         # forma (3)
        + "1"                                           # via (1)
    )
    assert len(linha_fixa) == 103
    f_fixo = tmp_path / "fixo.txt"
    f_fixo.write_text(linha_fixa + "\nLINHA_CURTA_QUEBRADA\n", encoding="utf-8")

    stats = Counter()
    r1 = parse_txt_file(str(f_semi), stats)
    r2 = parse_txt_file(str(f_pipe), stats)
    r3 = parse_txt_file(str(f_fixo), stats)

    assert len(r1) == 1 and r1[0]["favorecido"] == "Gráfica São José Ltda"
    assert len(r2) == 1 and r2[0]["via"] == 2 and r2[0]["forma"] == "TED"
    assert len(r3) == 1 and r3[0]["protocolo"] == "PAG-2026-000012" and r3[0]["valor"] == 1234.56
    assert stats["txt_linhas_descartadas"] == 1


def test_parse_excel_multi_abas_e_cabecalho_deslocado(tmp_path: Path) -> None:
    wb = openpyxl.Workbook()
    ws_aux = wb.active
    ws_aux.title = "aux"
    ws_aux.append(["Notas internas", "Ignorar esta aba"])

    ws_dados = wb.create_sheet("Mai-26")
    ws_dados.append(["Relatório Financeiro"])
    ws_dados.append([])
    ws_dados.append(["ID", "Dt. Pagamento", "Valor (R$)", "Fornecedor", "CNPJ/CPF", "C. Custo", "Meio de pagamento", "Dados bancários", "Emissão"])
    ws_dados.append(["PAG-2026-000020", "10/05/2026", "R$ 2.500,00", "Estúdio Pixel Norte Ltda", "99.102.202/0001-00", "CC-MKT-01", "Pix", "260/0001/99999-1", "2"])

    fp = tmp_path / "planilha_teste.xlsx"
    wb.save(fp)

    stats = Counter()
    regs = parse_excel_file(str(fp), stats)

    assert stats["excel_abas_ignoradas"] == 1
    assert stats["excel_abas_lidas"] == 1
    assert len(regs) == 1
    assert regs[0]["protocolo"] == "PAG-2026-000020"
    assert regs[0]["valor"] == 2500.00
    assert regs[0]["via"] == 2


def test_deduplicacao_prioriza_segunda_via() -> None:
    regs = [
        {"protocolo": "PAG-2026-000099", "data": "2026-01-10", "valor": 100.0, "centro_custo": "CC-MKT-01", "conta_destino": "001/1/1", "via": 1, "arquivo": "via1.xml"},
        {"protocolo": "PAG-2026-000099", "data": "2026-01-10", "valor": 100.0, "centro_custo": "CC-MKT-01", "conta_destino": "001/1/1", "via": 2, "arquivo": "via2.xlsx"},
    ]
    stats = Counter()
    unicos = deduplicar_por_protocolo(regs, stats)
    assert len(unicos) == 1
    assert unicos[0]["via"] == 2
    assert unicos[0]["arquivo"] == "via2.xlsx"
