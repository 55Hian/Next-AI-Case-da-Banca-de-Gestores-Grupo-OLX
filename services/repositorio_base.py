"""Serviço de acesso somente-leitura à Base Canônica SQLite gerada pelo ETL."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional, Tuple


class RepositorioBase:
    """Fornece consultas indexadas sobre comprovantes, CCs, fornecedores e solicitantes."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row

        self._ccs: Dict[str, Dict[str, str]] = {}
        self._fornecedores_lista: List[Tuple[str, str, Optional[str], Optional[str]]] = []
        self._cc_padrao_por_cnpj: Dict[str, str] = {}
        self._cc_padrao_por_nome: Dict[str, str] = {}
        self._sol_por_email: Dict[str, Dict[str, str]] = {}
        self._sol_por_slack: Dict[str, Dict[str, str]] = {}

        self._carregar_caches()

    def _carregar_caches(self) -> None:
        cur = self._conn.cursor()

        for row in cur.execute("SELECT codigo, descricao, area_dona, restrito FROM centros_de_custo"):
            self._ccs[row["codigo"]] = dict(row)

        for row in cur.execute("SELECT razao_social, razao_norm, cnpj, centro_custo_padrao FROM fornecedores"):
            item = (row["razao_social"], row["razao_norm"], row["cnpj"], row["centro_custo_padrao"])
            self._fornecedores_lista.append(item)
            if row["centro_custo_padrao"]:
                if row["cnpj"]:
                    self._cc_padrao_por_cnpj[row["cnpj"]] = row["centro_custo_padrao"]
                self._cc_padrao_por_nome[row["razao_norm"]] = row["centro_custo_padrao"]

        for row in cur.execute("SELECT nome, email, area, id_slack FROM solicitantes"):
            d = dict(row)
            if d["email"]:
                self._sol_por_email[d["email"].lower()] = d
            if d["id_slack"]:
                self._sol_por_slack[d["id_slack"]] = d

    @property
    def fornecedores(self) -> List[Tuple[str, str, Optional[str], Optional[str]]]:
        return self._fornecedores_lista

    @property
    def solicitantes(self) -> List[Dict[str, str]]:
        return list(self._sol_por_email.values())

    def buscar_solicitante(
        self, email: Optional[str] = None, id_slack: Optional[str] = None
    ) -> Optional[Dict[str, str]]:
        if email:
            sol = self._sol_por_email.get(email.strip().lower())
            if sol:
                return sol
        if id_slack:
            return self._sol_por_slack.get(id_slack.strip())
        return None

    def obter_centro_custo(self, codigo: Optional[str]) -> Optional[Dict[str, str]]:
        if not codigo:
            return None
        return self._ccs.get(codigo.strip().upper())

    def obter_cc_padrao_fornecedor(
        self, cnpj: Optional[str] = None, favorecido_norm: Optional[str] = None
    ) -> Optional[str]:
        if cnpj and cnpj in self._cc_padrao_por_cnpj:
            return self._cc_padrao_por_cnpj[cnpj]
        if favorecido_norm and favorecido_norm in self._cc_padrao_por_nome:
            return self._cc_padrao_por_nome[favorecido_norm]
        return None

    def buscar_comprovantes(
        self,
        protocolo: Optional[str] = None,
        cnpj: Optional[str] = None,
        favorecido_norm: Optional[str] = None,
        centro_custo: Optional[str] = None,
        data_exata: Optional[str] = None,
        mes_referencia: Optional[str] = None,
        valor: Optional[float] = None,
        valor_aproximado: bool = False,
        forma: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Consulta a Base Canônica indexada aplicando filtros de forma progressiva."""
        cur = self._conn.cursor()

        if protocolo:
            rows = cur.execute(
                "SELECT * FROM comprovantes WHERE protocolo = ?", (protocolo,)
            ).fetchall()
            return [dict(r) for r in rows]

        conds: List[str] = []
        params: List[Any] = []

        if centro_custo:
            conds.append("centro_custo = ?")
            params.append(centro_custo)
        elif cnpj and favorecido_norm:
            conds.append("(cnpj = ? OR favorecido_norm = ?)")
            params.extend([cnpj, favorecido_norm])
        elif cnpj:
            conds.append("cnpj = ?")
            params.append(cnpj)
        elif favorecido_norm:
            conds.append("favorecido_norm = ?")
            params.append(favorecido_norm)
        else:
            return []

        if data_exata:
            conds.append("data = ?")
            params.append(data_exata)
        elif mes_referencia:
            conds.append("data LIKE ?")
            params.append(f"{mes_referencia}-%")

        if valor is not None:
            if valor_aproximado:
                # Tolerância de ±5% (ou mínimo R$ 150) para expressões como "cerca de R$ 8,2 mil"
                margem = max(valor * 0.05, 150.0)
                conds.append("valor BETWEEN ? AND ?")
                params.extend([round(valor - margem, 2), round(valor + margem, 2)])
            else:
                conds.append("ABS(valor - ?) < 0.02")
                params.append(valor)

        sql = f"SELECT * FROM comprovantes WHERE {' AND '.join(conds)} ORDER BY protocolo"
        rows = [dict(r) for r in cur.execute(sql, params).fetchall()]

        # Se veio forma de pagamento (PIX/TED/BOLETO) e há >1 candidato, refina por forma
        if forma and len(rows) > 1:
            filtrados = [r for r in rows if r.get("forma") == forma]
            if filtrados:
                rows = filtrados

        return rows

    def contar_pagamentos_fornecedor(
        self, cnpj: Optional[str] = None, favorecido_norm: Optional[str] = None
    ) -> int:
        cur = self._conn.cursor()
        if cnpj and favorecido_norm:
            row = cur.execute(
                "SELECT COUNT(*) FROM comprovantes WHERE cnpj = ? OR favorecido_norm = ?",
                (cnpj, favorecido_norm),
            ).fetchone()
        elif favorecido_norm:
            row = cur.execute(
                "SELECT COUNT(*) FROM comprovantes WHERE favorecido_norm = ?",
                (favorecido_norm,),
            ).fetchone()
        else:
            return 0
        return int(row[0]) if row else 0
