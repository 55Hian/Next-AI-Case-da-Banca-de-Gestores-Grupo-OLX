"""Pipeline ETL isolado (Raia 4): ingere XML/TXT/XLSX e gera a Base Canônica SQLite."""

from __future__ import annotations

import csv
import glob
import json
import os
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path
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


_CAMPOS_MERGE = (
    "data",
    "data_original",
    "valor",
    "valor_original",
    "favorecido",
    "favorecido_norm",
    "cnpj",
    "cnpj_original",
    "centro_custo",
    "forma",
    "conta_destino",
)


def _campo_vazio(campo: str, valor: Any) -> bool:
    if valor is None:
        return True
    if isinstance(valor, str):
        s = valor.strip()
        if not s:
            return True
        if campo == "forma" and s == "OUTRO":
            return True
    return False


def _mesclar_registros(
    vencedor: Dict[str, Any], perdedor: Dict[str, Any], stats: Counter
) -> Dict[str, Any]:
    """D11: mantém os dados presentes no vencedor (ex: 2ª via) e preenche faltantes com o perdedor (1ª via)."""
    merged = dict(vencedor)
    for campo in _CAMPOS_MERGE:
        if _campo_vazio(campo, merged.get(campo)) and not _campo_vazio(campo, perdedor.get(campo)):
            merged[campo] = perdedor[campo]
            stats["campos_preenchidos_por_merge"] += 1
    return merged


def deduplicar_por_protocolo(
    registros: List[Dict[str, Any]], stats: Counter
) -> List[Dict[str, Any]]:
    """Agrupa registros pelo protocolo, prioriza 2ª via e preenche campos vazios com a 1ª via (D11)."""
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
                melhores[prot] = _mesclar_registros(reg, atual, stats)
            else:
                if atual["via"] == 2 and reg["via"] == 1:
                    stats["segunda_via_priorizada"] += 1
                melhores[prot] = _mesclar_registros(atual, reg, stats)
    return list(melhores.values())


def _cnpj_compativel(digitos_orig: str, cnpj_forn: str) -> bool:
    """Valida se os dígitos do cnpj_original são compatíveis com o CNPJ do fornecedor (D7.1)."""
    if not digitos_orig:
        return True
    if len(digitos_orig) < 14:
        return len(digitos_orig) >= 8 and (
            cnpj_forn.startswith(digitos_orig) or cnpj_forn.endswith(digitos_orig)
        )
    if len(digitos_orig) == 14:
        diffs = sum(1 for a, b in zip(digitos_orig, cnpj_forn) if a != b)
        return diffs <= 2
    return cnpj_forn in digitos_orig


def enriquecer_cnpj_por_fornecedores(
    registros: List[Dict[str, Any]],
    fornecedores: List[tuple],
    stats: Counter,
) -> None:
    """D7: enriquece CNPJ indexado sem alterar cnpj_original usando (1) nome + validação cruzada e (2) prefixo único."""
    cnpjs_por_nome: Dict[str, set] = {}
    todos_cnpjs: set = set()
    for _razao, razao_norm, cnpj, _cc in fornecedores:
        if cnpj:
            todos_cnpjs.add(cnpj)
            if razao_norm:
                cnpjs_por_nome.setdefault(razao_norm, set()).add(cnpj)

    mapa_unico = {
        nome: next(iter(cnpjs))
        for nome, cnpjs in cnpjs_por_nome.items()
        if len(cnpjs) == 1
    }
    lista_cnpjs = sorted(todos_cnpjs)

    for reg in registros:
        if reg.get("cnpj"):
            continue
        digitos_orig = re.sub(r"\D", "", str(reg.get("cnpj_original") or ""))

        # Estratégia 1: nome exato único + validação cruzada contra cnpj_original
        cnpj_nome = mapa_unico.get(reg.get("favorecido_norm") or "")
        if cnpj_nome:
            if _cnpj_compativel(digitos_orig, cnpj_nome):
                reg["cnpj"] = cnpj_nome
                reg["cnpj_enriquecido"] = 1
                stats["cnpj_enriquecido_via_fornecedores"] += 1
                continue
            stats["cnpj_conflito_nome_original"] += 1
            continue

        # Estratégia 2: quando o nome não bate exato, busca prefixo único de cnpj_original (>= 8 dígitos)
        if len(digitos_orig) >= 8:
            candidatos = [c for c in lista_cnpjs if c.startswith(digitos_orig)]
            if len(candidatos) == 1:
                reg["cnpj"] = candidatos[0]
                reg["cnpj_enriquecido"] = 1
                stats["cnpj_enriquecido_via_prefixo_cnpj"] += 1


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


def executar_etl(
    base_dir: str,
    db_path: str,
    metrics_path: str | None = None,
    quarentena_csv_path: str | None = None,
) -> Dict[str, Any]:
    """Executa o ETL completo e persiste Base Canônica + Quarentena em SQLite e CSV."""
    t0 = time.perf_counter()
    stats: Counter = Counter()
    todos_registros: List[Dict[str, Any]] = []
    quarentena: List[Dict[str, Any]] = []

    xml_files = sorted(glob.glob(os.path.join(base_dir, "comprovantes", "xml", "*.xml")))
    txt_files = sorted(glob.glob(os.path.join(base_dir, "comprovantes", "txt", "*.txt")))
    xlsx_files = sorted(glob.glob(os.path.join(base_dir, "comprovantes", "excel", "*.xlsx")))

    for fp in xml_files:
        todos_registros.extend(parse_xml_file(fp, stats, quarentena=quarentena))
    for fp in txt_files:
        todos_registros.extend(parse_txt_file(fp, stats, quarentena=quarentena))
    for fp in xlsx_files:
        todos_registros.extend(parse_excel_file(fp, stats, quarentena=quarentena))

    unicos = deduplicar_por_protocolo(todos_registros, stats)
    ccs, fornecedores, solicitantes = carregar_cadastros(base_dir)
    enriquecer_cnpj_por_fornecedores(unicos, fornecedores, stats)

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
                data_original TEXT,
                valor REAL,
                valor_original TEXT,
                favorecido TEXT,
                favorecido_norm TEXT,
                cnpj TEXT,
                cnpj_original TEXT,
                cnpj_enriquecido INTEGER,
                centro_custo TEXT,
                forma TEXT,
                conta_destino TEXT,
                via INTEGER,
                arquivo TEXT,
                origem TEXT
            );
            CREATE TABLE comprovantes_quarentena (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                origem TEXT,
                arquivo TEXT,
                motivo TEXT,
                protocolo_bruto TEXT,
                data_bruta TEXT,
                valor_bruto TEXT,
                favorecido_bruto TEXT,
                cnpj_bruto TEXT,
                centro_custo_bruto TEXT,
                forma_bruta TEXT,
                conta_destino_bruta TEXT,
                via_bruta TEXT,
                linha_bruta TEXT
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
                protocolo, data, data_original, valor, valor_original,
                favorecido, favorecido_norm, cnpj, cnpj_original, cnpj_enriquecido,
                centro_custo, forma, conta_destino, via, arquivo, origem
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["protocolo"], r["data"], r.get("data_original", ""),
                    r["valor"], r.get("valor_original", ""),
                    r["favorecido"], r["favorecido_norm"],
                    r["cnpj"], r.get("cnpj_original", ""), r.get("cnpj_enriquecido", 0),
                    r["centro_custo"], r["forma"], r["conta_destino"],
                    r["via"], r["arquivo"], r["origem"],
                )
                for r in unicos
            ],
        )
        cur.executemany(
            """
            INSERT INTO comprovantes_quarentena (
                origem, arquivo, motivo, protocolo_bruto, data_bruta, valor_bruto,
                favorecido_bruto, cnpj_bruto, centro_custo_bruto, forma_bruta,
                conta_destino_bruta, via_bruta, linha_bruta
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    q["origem"], q["arquivo"], q["motivo"], q["protocolo_bruto"],
                    q["data_bruta"], q["valor_bruto"], q["favorecido_bruto"],
                    q["cnpj_bruto"], q["centro_custo_bruto"], q["forma_bruta"],
                    q["conta_destino_bruta"], q["via_bruta"], q["linha_bruta"],
                )
                for q in quarentena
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
            CREATE INDEX idx_quar_motivo ON comprovantes_quarentena(motivo);
            CREATE INDEX idx_quar_arquivo ON comprovantes_quarentena(arquivo);
            CREATE INDEX idx_forn_cnpj ON fornecedores(cnpj);
            CREATE INDEX idx_forn_norm ON fornecedores(razao_norm);
            CREATE INDEX idx_sol_email ON solicitantes(email);
            CREATE INDEX idx_sol_slack ON solicitantes(id_slack);
            """
        )
        conn.commit()
    finally:
        conn.close()

    # D12: exporta analítico completo de tudo que foi removido/quarentenado
    if quarentena_csv_path is None and metrics_path:
        quarentena_csv_path = os.path.join(
            os.path.dirname(os.path.abspath(metrics_path)), "quarentena_etl.csv"
        )
    if quarentena_csv_path:
        os.makedirs(os.path.dirname(os.path.abspath(quarentena_csv_path)), exist_ok=True)
        fieldnames = [
            "origem", "arquivo", "motivo", "protocolo_bruto", "data_bruta",
            "valor_bruto", "favorecido_bruto", "cnpj_bruto", "centro_custo_bruto",
            "forma_bruta", "conta_destino_bruta", "via_bruta", "linha_bruta",
        ]
        with open(quarentena_csv_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(quarentena)

    quarentena_por_motivo = Counter(q["motivo"] for q in quarentena)
    elapsed = round(time.perf_counter() - t0, 2)
    resumo = {
        "arquivos": {"xml": len(xml_files), "txt": len(txt_files), "excel": len(xlsx_files)},
        "total_registros_validos_pre_dedup": len(todos_registros),
        "total_pagamentos_unicos_canonicos": len(unicos),
        "quarentena": {
            "total_registros_removidos": len(quarentena),
            "por_motivo": dict(sorted(quarentena_por_motivo.items())),
            "arquivo_analitico": quarentena_csv_path or "",
        },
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
    from dotenv import load_dotenv

    root_dir = Path(__file__).resolve().parent.parent
    load_dotenv(root_dir / ".env")
    base_raw = os.getenv("BASE_DADOS_DIR", os.path.join("dados", "base_candidato"))
    db_raw = os.getenv("DB_PATH", os.path.join("dados", "base_canonica.sqlite"))
    base = str(Path(base_raw) if Path(base_raw).is_absolute() else (root_dir / base_raw))
    db = str(Path(db_raw) if Path(db_raw).is_absolute() else (root_dir / db_raw))
    metrics = str(root_dir / "resultados" / "metricas_etl.json")
    quarentena_csv = str(root_dir / "resultados" / "quarentena_etl.csv")
    resultado = executar_etl(base, db, metrics, quarentena_csv)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
