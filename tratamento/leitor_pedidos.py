"""Adaptadores de leitura dos 3 canais de pedidos (CSV, Slack JSON e E-mail .eml)."""

from __future__ import annotations

import csv
import datetime as dt
import email
import glob
import json
import os
import re
from email import policy
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List


def carregar_todos_pedidos(base_dir: str) -> List[Dict[str, Any]]:
    """Lê pedidos.csv, slack_export.json e emails/*.eml no contrato unificado da API."""
    pedidos: List[Dict[str, Any]] = []

    # 1. pedidos.csv (3.000)
    csv_path = os.path.join(base_dir, "pedidos", "pedidos.csv")
    with open(csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pedidos.append({
                "id_pedido": r["id_pedido"].strip(),
                "canal": "csv",
                "data_hora": r["data_hora"].strip(),
                "solicitante_nome": r["solicitante"].strip(),
                "email": r["email"].strip().lower(),
                "id_slack": None,
                "area": r["area"].strip(),
                "texto": r["texto"].strip(),
            })

    # 2. slack_export.json (3.000)
    slack_path = os.path.join(base_dir, "pedidos", "slack_export.json")
    with open(slack_path, encoding="utf-8") as f:
        data = json.load(f)
        for m in data.get("messages", []):
            ts = m.get("ts", "")
            dt_iso = ""
            if ts:
                try:
                    dt_iso = dt.datetime.fromtimestamp(
                        float(ts), tz=dt.timezone.utc
                    ).strftime("%Y-%m-%d %H:%M")
                except ValueError:
                    dt_iso = str(ts)
            pedidos.append({
                "id_pedido": m["pedido_id"].strip(),
                "canal": "slack",
                "data_hora": dt_iso,
                "solicitante_nome": m.get("user_name", "").strip(),
                "email": None,
                "id_slack": m.get("user", "").strip(),
                "area": None,
                "texto": m.get("text", "").strip(),
            })

    # 3. emails/*.eml (2.000)
    eml_files = sorted(glob.glob(os.path.join(base_dir, "pedidos", "emails", "*.eml")))
    for fp in eml_files:
        pid = os.path.splitext(os.path.basename(fp))[0]
        with open(fp, "rb") as f:
            msg = email.message_from_binary_file(f, policy=policy.default)
        frm = msg.get("From", "")
        m_em = re.search(r"<([^>]+)>", frm)
        em = (m_em.group(1) if m_em else frm).strip().lower()
        nome = re.sub(r"<[^>]+>", "", frm).strip().strip('"')

        dt_raw = msg.get("Date", "")
        dt_iso = ""
        if dt_raw:
            try:
                dt_iso = parsedate_to_datetime(dt_raw).strftime("%Y-%m-%d %H:%M")
            except Exception:
                dt_iso = dt_raw

        body = msg.get_body(preferencelist=("plain",))
        txt = body.get_content().strip() if body else ""

        pedidos.append({
            "id_pedido": pid,
            "canal": "email",
            "data_hora": dt_iso,
            "solicitante_nome": nome,
            "email": em,
            "id_slack": None,
            "area": None,
            "texto": txt,
        })

    pedidos.sort(key=lambda x: x["id_pedido"])
    return pedidos
