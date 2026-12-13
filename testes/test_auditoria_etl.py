"""Testes de regressão das decisões de auditoria do ETL (D1, D4, D5, D6, D7, D8, D9, D11, D12)."""

from __future__ import annotations

from collections import Counter

import openpyxl

from tratamento.etl_pipeline import deduplicar_por_protocolo, enriquecer_cnpj_por_fornecedores
from tratamento.normalizadores import normalizar_data, normalizar_valor, normalizar_via
from tratamento.parsers import parse_excel_file, parse_txt_file, parse_xml_file


def test_d1_d12_protocolo_invalido_vai_para_quarentena_com_campos_brutos(tmp_path):
    txt_path = tmp_path / "lote_prot.txt"
    txt_path.write_text(
        "protocolo;data;valor;favorecido;cnpj;centro_custo;forma;conta_destino;via\n"
        "PAG-2026-123;10/05/2026;500,00;Fornecedor Alpha;99.123.456/0001-00;CC-TI-01;PIX;341/0001/12345-6;1\n",
        encoding="utf-8",
    )
    stats = Counter()
    quarentena = []
    regs = parse_txt_file(str(txt_path), stats, quarentena=quarentena)
    assert regs == []
    assert len(quarentena) == 1
    assert quarentena[0]["motivo"] == "protocolo_invalido"
    assert quarentena[0]["protocolo_bruto"] == "PAG-2026-123"
    assert quarentena[0]["valor_bruto"] == "500,00"


def test_d4_excel_cabecalho_apos_linha_10(tmp_path):
    xlsx_path = tmp_path / "cabecalho_linha_15.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    for i in range(14):
        ws.append([f"Metadado linha {i + 1}"])
    ws.append([
        "protocolo", "data_pgto", "vlr", "razao_social",
        "cnpj", "cc", "tipo", "conta_destino", "via",
    ])
    ws.append([
        "PAG-2026-000555", "2026-06-15", "250.00", "Beta Servicos",
        "99.111.222/0001-33", "CC-TI-01", "TED", "237/1000/99999-1", "1",
    ])
    wb.save(xlsx_path)
    wb.close()

    stats = Counter()
    regs = parse_excel_file(str(xlsx_path), stats)
    assert len(regs) == 1
    assert regs[0]["protocolo"] == "PAG-2026-000555"
    assert regs[0]["conta_destino"] == "237/1000/99999-1"


def test_d5_d6_d9_normalizadores_seguros():
    # D5: formatos extras recuperados e data impossível vira None
    assert normalizar_data("2026-05-10 14:30:00") == "2026-05-10"
    assert normalizar_data("07 de janeiro de 2026") == "2026-01-07"
    assert normalizar_data("31/02/2026") is None

    # D6: valor negativo em centavos nunca vira positivo
    assert normalizar_valor("-000000012345", em_centavos=True) is None
    assert normalizar_valor("0000000123456", em_centavos=True) == 1234.56

    # D9: string com dígito '2' fora de padrão (ex: data) ou booleanos ("true"/"sim") nunca viram 2ª via
    assert normalizar_via("2026-05-10") == 1
    assert normalizar_via("true") == 1
    assert normalizar_via("sim") == 1
    assert normalizar_via("2ª via") == 2


def test_d7_enriquecimento_cnpj_validacao_cruzada_e_prefixo():
    registros = [
        {
            "protocolo": "PAG-2026-000777",
            "favorecido": "Gamma Tech Ltda",
            "favorecido_norm": "gamma tech ltda",
            "cnpj": None,
            "cnpj_original": "99.123.456/0001",  # truncado compatível (12 dígitos)
            "cnpj_enriquecido": 0,
        },
        {
            "protocolo": "PAG-2026-000778",
            "favorecido": "Gamma Tech Ltda",
            "favorecido_norm": "gamma tech ltda",
            "cnpj": None,
            "cnpj_original": "99.999.888/0001",  # conflito com o CNPJ do fornecedor -> NÃO enriquece
            "cnpj_enriquecido": 0,
        },
        {
            "protocolo": "PAG-2026-000779",
            "favorecido": "Gama Tek Ltda",       # nome com typo, mas prefixo único de CNPJ
            "favorecido_norm": "gama tek ltda",
            "cnpj": None,
            "cnpj_original": "99.123.456/0001",
            "cnpj_enriquecido": 0,
        },
    ]
    fornecedores = [("Gamma Tech Ltda", "gamma tech ltda", "99123456000199", "CC-TI-01")]
    stats = Counter()
    enriquecer_cnpj_por_fornecedores(registros, fornecedores, stats)

    # Caso 1: nome + prefixo compatível -> enriquece preservando original
    assert registros[0]["cnpj"] == "99123456000199"
    assert registros[0]["cnpj_original"] == "99.123.456/0001"
    assert registros[0]["cnpj_enriquecido"] == 1

    # Caso 2: conflito entre nome e cnpj_original -> bloqueia enriquecimento
    assert registros[1]["cnpj"] is None
    assert registros[1]["cnpj_enriquecido"] == 0
    assert stats["cnpj_conflito_nome_original"] == 1

    # Caso 3: nome com typo recuperado por prefixo único de cnpj_original
    assert registros[2]["cnpj"] == "99123456000199"
    assert registros[2]["cnpj_enriquecido"] == 1
    assert stats["cnpj_enriquecido_via_prefixo_cnpj"] == 1


def test_d8_txt_8_colunas_recuperacao_regex_sem_injecao_e_quarentena(tmp_path):
    txt_path = tmp_path / "lote_8_cols.txt"
    txt_path.write_text(
        "protocolo;data;valor;favorecido;cnpj;centro_custo;forma;conta_destino;via\n"
        # 8 cols onde 8º campo é claramente 'via' -> conta_destino fica "" e via="2" (sem injeção!)
        "PAG-2026-000888;10/05/2026;500,00;Fornecedor X;99.123.456/0001-00;CC-TI-01;PIX;2\n"
        # 8 cols onde 8º campo é claramente conta -> conta_destino preenchida e via=1
        "PAG-2026-000889;10/05/2026;500,00;Fornecedor X;99.123.456/0001-00;CC-TI-01;PIX;341/1234/56789-0\n"
        # 8 cols onde 8º campo é ambíguo -> quarentena
        "PAG-2026-000890;10/05/2026;500,00;Fornecedor X;99.123.456/0001-00;CC-TI-01;PIX;TEXTO_ESTRANHO\n",
        encoding="utf-8",
    )
    stats = Counter()
    quarentena = []
    regs = parse_txt_file(str(txt_path), stats, quarentena=quarentena)
    assert len(regs) == 2
    assert regs[0]["conta_destino"] == ""
    assert regs[0]["via"] == 2
    assert regs[1]["conta_destino"] == "341/1234/56789-0"
    assert regs[1]["via"] == 1
    assert len(quarentena) == 1
    assert quarentena[0]["motivo"] == "txt_colunas_insuficientes"


def test_d11_deduplicacao_merge_segunda_via_preenche_faltantes_da_primeira():
    via1 = {
        "protocolo": "PAG-2026-000999",
        "data": "2026-05-10",
        "data_original": "10/05/2026",
        "valor": 1000.00,
        "valor_original": "1000,00",
        "favorecido": "Fornecedor Delta",
        "favorecido_norm": "fornecedor delta",
        "cnpj": "99111222000133",
        "cnpj_original": "99.111.222/0001-33",
        "centro_custo": "CC-MKT-01",
        "forma": "PIX",
        "conta_destino": "341/1234/56789-0",
        "via": 1,
        "arquivo": "lote_v1.xml",
        "origem": "xml",
    }
    via2 = {
        "protocolo": "PAG-2026-000999",
        "data": "2026-05-12",         # presente na 2ª via -> deve prevalecer
        "data_original": "20260512",
        "valor": 1000.00,
        "valor_original": "0000000100000",
        "favorecido": "FORNECEDOR DELTA",
        "favorecido_norm": "fornecedor delta",
        "cnpj": "99111222000133",
        "cnpj_original": "99111222000133",
        "centro_custo": None,         # faltante na 2ª via -> deve herdar da 1ª via
        "forma": "PIX",
        "conta_destino": "",          # faltante na 2ª via (TXT fixo) -> deve herdar da 1ª via
        "via": 2,
        "arquivo": "lote_fixo.txt",
        "origem": "txt",
    }
    stats = Counter()
    unicos = deduplicar_por_protocolo([via1, via2], stats)
    assert len(unicos) == 1
    res = unicos[0]
    assert res["via"] == 2
    assert res["arquivo"] == "lote_fixo.txt"
    assert res["data"] == "2026-05-12"
    assert res["centro_custo"] == "CC-MKT-01"
    assert res["conta_destino"] == "341/1234/56789-0"
    assert stats["campos_preenchidos_por_merge"] == 2


def test_d9_xml_v1_segunda_via_false_nao_vira_via_2(tmp_path):
    xml_path = tmp_path / "lote_v1.xml"
    xml_path.write_text(
        """<pagamentos>
            <pagamento>
                <protocolo>PAG-2026-000901</protocolo>
                <dataPagamento>2026-05-10</dataPagamento>
                <valor>100.00</valor>
                <favorecido><nome>Forn A</nome><cnpj>99.123.456/0001-00</cnpj></favorecido>
                <centroCusto>CC-TI-01</centroCusto>
                <tipo>PIX</tipo>
                <segundaVia>false</segundaVia>
            </pagamento>
            <pagamento>
                <protocolo>PAG-2026-000902</protocolo>
                <dataPagamento>2026-05-10</dataPagamento>
                <valor>100.00</valor>
                <favorecido><nome>Forn A</nome><cnpj>99.123.456/0001-00</cnpj></favorecido>
                <centroCusto>CC-TI-01</centroCusto>
                <tipo>PIX</tipo>
                <segundaVia/>
            </pagamento>
        </pagamentos>""",
        encoding="utf-8",
    )
    stats = Counter()
    regs = parse_xml_file(str(xml_path), stats)
    assert len(regs) == 2
    assert regs[0]["via"] == 1
    assert regs[1]["via"] == 2
