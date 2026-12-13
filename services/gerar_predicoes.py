"""Runner em lote: avalia os 200 casos de treino e gera resultados/predicoes.csv (7.800 pedidos)."""

from __future__ import annotations

import csv
import json
import os
import re
import time
from collections import Counter
from typing import Dict, Set

from services.agente_service import AgenteService
from tratamento.leitor_pedidos import carregar_todos_pedidos


def validar_seguranca_resposta(resposta: str) -> bool:
    """Garante Regra 4 (sem código de barras e sem conta completa) e limite de 5 linhas."""
    linhas = [l for l in resposta.splitlines() if l.strip()]
    if len(linhas) > 5:
        return False
    # Bloqueia qualquer sequência de 15+ dígitos (código de barras) ou padrão banco/ag/conta completo
    if re.search(r"\d{15,}", resposta):
        return False
    if re.search(r"\b\d{3}/\d{4}/\d{5}-\d\b", resposta):
        return False
    return True


def executar_lote(base_dir: str, db_path: str, out_dir: str) -> Dict[str, object]:
    t0 = time.perf_counter()
    os.makedirs(out_dir, exist_ok=True)

    pedidos = carregar_todos_pedidos(base_dir)
    agente = AgenteService(db_path)

    # Carrega gabarito de treino (200 pedidos)
    treino_path = os.path.join(base_dir, "treino", "respostas_treino.csv")
    gabarito: Dict[str, Dict[str, str]] = {}
    with open(treino_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            gabarito[row["id_pedido"].strip()] = row
    treino_ids: Set[str] = set(gabarito.keys())

    # 1. Avalia treino (200)
    ok_acao = ok_arq = ok_prot_unico = erros_graves = 0
    total_unico = 0
    for p in pedidos:
        pid = p["id_pedido"]
        if pid not in treino_ids:
            continue
        res = agente.processar_pedido(
            id_pedido=pid,
            texto=p["texto"],
            data_hora=p["data_hora"],
            email=p["email"],
            id_slack=p["id_slack"],
            area_informada=p["area"],
            solicitante_nome=p["solicitante_nome"],
        )
        esp = gabarito[pid]
        if res.acao == esp["acao"].strip():
            ok_acao += 1
        elif res.acao == "enviar" and esp["acao"].strip() == "escalar":
            erros_graves += 1
        if res.arquivo == esp["arquivo"].strip():
            ok_arq += 1
        if esp["acao"].strip() in {"enviar", "escalar"}:
            total_unico += 1
            if res.protocolo == esp["protocolo"].strip():
                ok_prot_unico += 1

    # 2. Gera predicoes.csv para os 7.800 pedidos sem gabarito
    pred_path = os.path.join(out_dir, "predicoes.csv")
    dist_acoes: Counter = Counter()
    dist_regras: Counter = Counter()
    violacoes_seguranca = 0
    total_pred = 0

    with open(pred_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["id_pedido", "acao", "protocolo", "arquivo", "justificativa", "resposta_rascunho"],
        )
        writer.writeheader()

        for p in pedidos:
            pid = p["id_pedido"]
            if pid in treino_ids:
                continue
            res = agente.processar_pedido(
                id_pedido=pid,
                texto=p["texto"],
                data_hora=p["data_hora"],
                email=p["email"],
                id_slack=p["id_slack"],
                area_informada=p["area"],
                solicitante_nome=p["solicitante_nome"],
            )
            if not validar_seguranca_resposta(res.resposta_rascunho):
                violacoes_seguranca += 1

            writer.writerow({
                "id_pedido": res.id_pedido,
                "acao": res.acao,
                "protocolo": res.protocolo,
                "arquivo": res.arquivo,
                "justificativa": res.justificativa,
                "resposta_rascunho": res.resposta_rascunho,
            })
            dist_acoes[res.acao] += 1
            dist_regras[res.regra_aplicada] += 1
            total_pred += 1

    elapsed = round(time.perf_counter() - t0, 2)
    metricas = {
        "treino_200": {
            "total": len(treino_ids),
            "acuracia_acao": round(100.0 * ok_acao / len(treino_ids), 2),
            "acuracia_arquivo": round(100.0 * ok_arq / len(treino_ids), 2),
            "acuracia_protocolo_enviar_escalar": round(100.0 * ok_prot_unico / max(1, total_unico), 2),
            "erros_graves_compliance": erros_graves,
        },
        "predicoes_7800": {
            "total_gerado": total_pred,
            "distribuicao_acoes": dict(dist_acoes),
            "distribuicao_regras": dict(dist_regras),
            "violacoes_seguranca_regra4": violacoes_seguranca,
            "arquivo_saida": pred_path,
        },
        "uso_llm": {
            "provider": agente.llm.provider,
            "chamadas": agente.llm.uso.chamadas,
            "tokens_entrada": agente.llm.uso.tokens_entrada,
            "tokens_saida": agente.llm.uso.tokens_saida,
        },
        "tempo_total_segundos": elapsed,
    }

    with open(os.path.join(out_dir, "metricas_execucao.json"), "w", encoding="utf-8") as f:
        json.dump(metricas, f, ensure_ascii=False, indent=2)

    return metricas


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    base = os.getenv("BASE_DADOS_DIR", os.path.join("dados", "base_candidato"))
    db = os.getenv("DB_PATH", os.path.join("dados", "base_canonica.sqlite"))
    out = os.path.join("resultados")
    resumo = executar_lote(base, db, out)
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
