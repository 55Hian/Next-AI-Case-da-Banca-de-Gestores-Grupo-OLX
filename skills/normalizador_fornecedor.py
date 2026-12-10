"""Skill de normalização e matching aproximado (fuzzy) de fornecedores."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from rapidfuzz import fuzz, process

from tratamento.normalizadores import normalizar_texto

_SUFIXOS_RE = re.compile(r"\b(ltda|s\.?a\.?|me|epp|eireli|ss)\b", flags=re.IGNORECASE)
_CANDIDATO_RE = re.compile(
    r"(?:pagamento\s+da\s+|pagamento\s+do\s+|pagamento\s+para\s+a\s+|pagamento\s+para\s+|"
    r"para\s+a\s+|para\s+o\s+|para\s+|pra\s+a\s+|pra\s+|da\s+|do\s+|fornecedor\s+)"
    r"([A-Za-zÀ-ÿ0-9&\.\- ]{3,65}?)"
    r"(?=[,?!.\(\)]|\s+(?:do\s+\d|de\s+\d|em\s+\d|no\s+valor|que\s+saiu|feito\s+em|paga\s+em|pago\s+em|referente|de\s+(?:janeiro|fevereiro|mar[çc]o|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)|foi\s+|$))",
    flags=re.IGNORECASE,
)


@dataclass
class MatchFornecedor:
    razao_social: str
    razao_norm: str
    cnpj: Optional[str]
    centro_custo_padrao: Optional[str]
    confianca: float
    metodo: str


class NormalizadorFornecedor:
    """Resolve nomes de fornecedores (inclusive com erros de grafia) contra o cadastro."""

    def __init__(self, fornecedores: List[Tuple[str, str, Optional[str], Optional[str]]]):
        self._por_cnpj: Dict[str, Tuple[str, str, Optional[str], Optional[str]]] = {}
        self._por_norm: Dict[str, Tuple[str, str, Optional[str], Optional[str]]] = {}
        self._nomes_norm: List[str] = []
        self._nomes_sem_sufixo: Dict[str, List[str]] = {}

        for razao, r_norm, cnpj, cc in fornecedores:
            item = (razao, r_norm, cnpj, cc)
            if cnpj:
                self._por_cnpj[cnpj] = item
            self._por_norm[r_norm] = item
            self._nomes_norm.append(r_norm)
            sem_suf = re.sub(r"\s+", " ", _SUFIXOS_RE.sub("", r_norm)).strip()
            self._nomes_sem_sufixo.setdefault(sem_suf, []).append(r_norm)

        # Ordena do mais longo para o mais curto para match exato de substring
        self._nomes_ordenados = sorted(self._nomes_norm, key=len, reverse=True)

    def identificar(
        self, texto: str, cnpj: Optional[str] = None, limiar_fuzzy: float = 86.0
    ) -> Optional[MatchFornecedor]:
        """Identifica o fornecedor oficial a partir de CNPJ ou texto livre."""
        # 1. Match exato por CNPJ
        if cnpj and cnpj in self._por_cnpj:
            r, rn, c, cc = self._por_cnpj[cnpj]
            return MatchFornecedor(r, rn, c, cc, 100.0, "cnpj_exato")

        norm_texto = normalizar_texto(texto)

        # 2. Match exato de razão social completa no texto
        for nome in self._nomes_ordenados:
            if nome and nome in norm_texto:
                r, rn, c, cc = self._por_norm[nome]
                return MatchFornecedor(r, rn, c, cc, 100.0, "nome_exato")

        # 3. Extrai trechos candidatos após preposições ("da ...", "para ...", "fornecedor ...")
        candidatos = []
        for m in _CANDIDATO_RE.finditer(texto):
            c = normalizar_texto(m.group(1))
            c = re.sub(
                r"^(?:comprovante\s+)?(?:do\s+|da\s+)?(?:pagamento\s+)?(?:da|do|para\s+a|para\s+o|para|pra\s+a|pra)\s+",
                "",
                c,
            )
            if len(c) >= 4:
                candidatos.append(c)

        # Quando recebe o nome direto (ex.: extraído pela LLM sem preposição), inclui o texto inteiro
        if 4 <= len(norm_texto) <= 65 and norm_texto not in candidatos:
            candidatos.append(norm_texto)

        # Match exato sem sufixo societário (somente se o núcleo completo existir no cadastro)
        for cand in candidatos:
            cand_sem = re.sub(r"\s+", " ", _SUFIXOS_RE.sub("", cand)).strip()
            if cand_sem in self._nomes_sem_sufixo:
                rn = self._nomes_sem_sufixo[cand_sem][0]
                r, rn, c, cc = self._por_norm[rn]
                return MatchFornecedor(r, rn, c, cc, 96.0, "nome_sem_sufixo")

        # 4. Fuzzy matching estrito (fuzz.ratio) nos candidatos extraídos para corrigir erros de grafia
        # Compara tanto com a razão social completa quanto sem sufixo societário
        chaves_sem_sufixo = list(self._nomes_sem_sufixo.keys())
        melhor: Optional[MatchFornecedor] = None
        for cand in candidatos:
            res = process.extractOne(cand, self._nomes_norm, scorer=fuzz.ratio)
            if res and res[1] >= limiar_fuzzy:
                rn = res[0]
                score = float(res[1])
                if melhor is None or score > melhor.confianca:
                    r, rn, c, cc = self._por_norm[rn]
                    melhor = MatchFornecedor(r, rn, c, cc, round(score, 1), "fuzzy_candidato")

            cand_sem = re.sub(r"\s+", " ", _SUFIXOS_RE.sub("", cand)).strip()
            if len(cand_sem) >= 6:
                res_sem = process.extractOne(cand_sem, chaves_sem_sufixo, scorer=fuzz.ratio)
                if res_sem and res_sem[1] >= limiar_fuzzy:
                    rn = self._nomes_sem_sufixo[res_sem[0]][0]
                    score = float(res_sem[1])
                    if melhor is None or score > melhor.confianca:
                        r, rn, c, cc = self._por_norm[rn]
                        melhor = MatchFornecedor(r, rn, c, cc, round(score, 1), "fuzzy_sem_sufixo")

        return melhor
