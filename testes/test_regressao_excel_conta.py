"""Testes de regressão para mapeamento de conta_destino em Excel (snake_case) e TXT fixo."""

from __future__ import annotations

from collections import Counter

import openpyxl

from tratamento.parsers import parse_excel_file, parse_txt_file


def test_excel_snake_case_le_conta_destino(tmp_path):
    """Garante que abas Excel com cabeçalho 'conta_destino' (underscore) sejam lidas."""
    xlsx_path = tmp_path / "lote_snake.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([
        "protocolo",
        "data_pgto",
        "vlr",
        "razao_social",
        "cnpj",
        "cc",
        "tipo",
        "conta_destino",
        "via",
    ])
    ws.append([
        "PAG-2026-000123",
        "2026-05-10",
        "1234.56",
        "Fornecedor Teste Ltda",
        "99.123.456/0001-00",
        "CC-TI-01",
        "PIX",
        "341/1234/56789-0",
        "1",
    ])
    wb.save(xlsx_path)
    wb.close()

    stats = Counter()
    regs = parse_excel_file(str(xlsx_path), stats)
    assert len(regs) == 1
    assert regs[0]["conta_destino"] == "341/1234/56789-0"


def test_txt_largura_fixa_sem_conta_destino(tmp_path):
    """Confirma que o layout TXT de 103 caracteres não possui coluna conta_destino."""
    txt_path = tmp_path / "lote_fixo.txt"
    linha = (
        "20260510"
        + "0000000123456"
        + "99123456000100"
        + "FORNECEDOR TESTE LTDA".ljust(40)
        + "CC-TI-01".ljust(10)
        + "PAG2026000124 "
        + "PIX"
        + "1"
    )
    assert len(linha) == 103
    txt_path.write_text(linha + "\n", encoding="utf-8")

    stats = Counter()
    regs = parse_txt_file(str(txt_path), stats)
    assert len(regs) == 1
    assert regs[0]["conta_destino"] == ""
