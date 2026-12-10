"""Pipeline ETL isolado (Raia 4): ingere XML/TXT/XLSX e gera a Base Canônica SQLite."""

from __future__ import annotations

import glob
import json
import os
import sqlite3
import time
from collections import Counter
from typing import Any, Dict, List, Tuple

import openpyxl

from tratamento.normalizadores import normalizar_cnpj, normalizar_texto
from tratamento.parsers import parse_excel_file, parse_txt_file, parse_xml_file


def _score_completude(reg: Dict[str, Any]) -> Tuple[int, int, int, int, int]:
    """Critério de desempate na deduplicação por protocolo: prioriza 2ª via e completude."""
    return (
        reg["via"],
        1 if reg["data"] else 0,
        1 if reg["valor"] is not None else 0,
        1 if reg["centro_custo"] else 0,
        1 if reg["conta_destino"] else 0,
    )


def deduplicar_por_protocolo(
    registros: List[Dict[str, Any]], stats: Counter
) -> List[Dict[str, Any]]:
    """Agrupa registros pelo protocolo e mantém a via mais recente (2ª via)."""
    melhores: Dict[str, Dict[str, Any]] = {}
    for reg in registros:
        prot = reg["protocolo"]
        atual = melhores.get(prot)
        if atual is None:
            melhores[prot] = reg
        else:
            stats["duplicatas_deduplicadas"] += 1
            if _score_completude(reg) > _score_completude(atual):
                if reg["via"] == 2 and atual["via"] == 1:
                    stats["segunda_via_priorizada"] += 1
                melhores[prot] = reg
            elif atual["via"] == 2 and reg["via"] == 1:
                stats["segunda_via_priorizada"] += 1
    return list(melhores.values())


def carregar_cadastros(base_dir: str) -> Tuple[List[tuple], List[tuple], List[tuple]]:
    """Lê as 3 abas de centros_de_custo.xlsx."""
    path = os.path.join(base_dir, "centros_de_custo.xlsx")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ccs = []
        for idx, row in enumerate(wb["centros_de_custo"].iter_rows(values_only=True)):
            if idx == 0 or not row or not row[0]:
                continue
            ccs.append((
                str(row[0]).strip().upper(),
                str(row[1] or "").strip(),
                str(row[2] or "").strip(),
                str(row[3] or "").strip().lower(),
            ))

        fornecedores = []
        for idx, row in enumerate(wb["fornecedores"].iter_rows(values_only=True)):
            if idx == 0 or not row or not row[0]:
                continue
            razao = str(row[0]).strip()
            cnpj = normalizar_cnpj(row[1])
            cc_padrao = str(row[2] or "").strip().upper() or None
            fornecedores.append((razao, normalizar_texto(razao), cnpj, cc_padrao))

        solicitantes = []
        for idx, row in enumerate(wb["solicitantes"].iter_rows(values_only=True)):
            if idx == 0 or not row or not row[0]:
                continue
            solicitantes.append((
                str(row[0]).strip(),
                str(row[1] or "").strip().lower(),
                str(row[2] or "").strip(),
                str(row[3] or "").strip(),
            ))
    finally:
        wb.close()
    return ccs, fornecedores, solicitantes


def executar_etl(base_dir: str, db_path: str, metrics_path: str | None = None) -> Dict[str, Any]:
    """Executa o ETL completo e persiste a Base Canônica indexada em SQLite."""
    t0 = time.perf_counter()
    stats: Counter = Counter()
    todos_registros: List[Dict[str, Any]] = []

    xml_files = sorted(glob.glob(os.path.join(base_dir, "comprovantes", "xml", "*.xml")))
    txt_files = sorted(glob.glob(os.path.join(base_dir, "comprovantes", "txt", "*.txt")))
    xlsx_files = sorted(glob.glob(os.path.join(base_dir, "comprovantes", "excel", "*.xlsx")))

    for fp in xml_files:
        todos_registros.extend(parse_xml_file(fp, stats))
    for fp in txt_files:
        todos_registros.extend(parse_txt_file(fp, stats))
    for fp in xlsx_files:
        todos_registros.extend(parse_excel_file(fp, stats))

    unicos = deduplicar_por_protocolo(todos_registros, stats)
    ccs, fornecedores, solicitantes = carregar_cadastros(base_dir)

    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE comprovantes (
                protocolo TEXT PRIMARY KEY,
                data TEXT,
                valor REAL,
                favorecido TEXT,
                favorecido_norm TEXT,
                cnpj TEXT,
                centro_custo TEXT,
                forma TEXT,
                conta_destino TEXT,
                via INTEGER,
                arquivo TEXT,
                origem TEXT
            );
            CREATE TABLE centros_de_custo (
                codigo TEXT PRIMARY KEY,
                descricao TEXT,
                area_dona TEXT,
                restrito TEXT
            );
            CREATE TABLE fornecedores (
                razao_social TEXT,
                razao_norm TEXT,
                cnpj TEXT,
                centro_custo_padrao TEXT
            );
            CREATE TABLE solicitantes (
                nome TEXT,
                email TEXT,
                area TEXT,
                id_slack TEXT
            );
            """
        )

        cur.executemany(
            """
            INSERT INTO comprovantes (
                protocolo, data, valor, favorecido, favorecido_norm, cnpj,
                centro_custo, forma, conta_destino, via, arquivo, origem
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["protocolo"], r["data"], r["valor"], r["favorecido"],
                    r["favorecido_norm"], r["cnpj"], r["centro_custo"], r["forma"],
                    r["conta_destino"], r["via"], r["arquivo"], r["origem"],
                )
                for r in unicos
            ],
        )
        cur.executemany("INSERT INTO centros_de_custo VALUES (?, ?, ?, ?)", ccs)
        cur.executemany("INSERT INTO fornecedores VALUES (?, ?, ?, ?)", fornecedores)
        cur.executemany("INSERT INTO solicitantes VALUES (?, ?, ?, ?)", solicitantes)

        cur.executescript(
            """
            CREATE INDEX idx_comp_cnpj ON comprovantes(cnpj);
            CREATE INDEX idx_comp_fav ON comprovantes(favorecido_norm);
            CREATE INDEX idx_comp_data ON comprovantes(data);
            CREATE INDEX idx_comp_valor ON comprovantes(valor);
            CREATE INDEX idx_forn_cnpj ON fornecedores(cnpj);
            CREATE INDEX idx_forn_norm ON fornecedores(razao_norm);
            CREATE INDEX idx_sol_email ON solicitantes(email);
            CREATE INDEX idx_sol_slack ON solicitantes(id_slack);
            """
        )
        conn.commit()
    finally:
        conn.close()

    elapsed = round(time.perf_counter() - t0, 2)
    resumo = {
        "arquivos": {"xml": len(xml_files), "txt": len(txt_files), "excel": len(xlsx_files)},
        "total_registros_validos_pre_dedup": len(todos_registros),
        "total_pagamentos_unicos_canonicos": len(unicos),
        "cadastros": {
            "centros_de_custo": len(ccs),
            "fornecedores": len(fornecedores),
            "solicitantes": len(solicitantes),
        },
        "tempo_segundos": elapsed,
        "estatisticas_qualidade": dict(sorted(stats.items())),
    }

    if metrics_path:
        os.makedirs(os.path.dirname(os.path.abspath(metrics_path)), exist_ok=True)
        with open(metrics_path, "w", encoding="utf-8") as f:
            json.dump(resumo, f, ensure_ascii=False, indent=2)

    return resumo


if __name__ == "__main__":
    base = os.getenv("BASE_DADOS_DIR", os.path.join("..", "base_candidato"))
    db = os.getenv("DB_PATH", os.path.join("dados", "base_canonica.sqlite"))
    metrics = os.path.join("resultados", "metricas_etl.json")
    resultado = executar_etl(base, db, metrics)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
