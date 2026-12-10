"""Cliente plugável de API de LLM em nuvem (Modo Híbrido - Opção C) via httpx."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx


@dataclass
class UsoLLM:
    chamadas: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0


class LLMClient:
    """Conecta à API de LLM em nuvem (Gemini ou OpenAI) quando configurado via .env."""

    def __init__(self) -> None:
        self.provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.model = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite").strip()
        self.base_url = os.getenv("LLM_BASE_URL", "").strip()
        self.uso = UsoLLM()
        self.ultimo_erro: Optional[str] = None

    @property
    def ativo(self) -> bool:
        return self.provider in {"gemini", "openai"} and bool(self.api_key)

    def extrair_entidades_fallback(
        self, texto: str, data_hora_ref: str
    ) -> Optional[Dict[str, Any]]:
        """Usa LLM em nuvem como fallback para extrair JSON estruturado em textos difíceis."""
        if not self.ativo:
            return None

        prompt = (
            "Extraia as entidades deste pedido de comprovante de pagamento em PT-BR e "
            "responda APENAS com um JSON válido contendo as chaves: "
            "fornecedor (string ou null), cnpj (string ou null), protocolo (string ou null), "
            "eh_folha (boolean - true se pedir folha de pagamento ou salários), "
            "data_exata (YYYY-MM-DD ou null), mes_referencia (YYYY-MM ou null), "
            "valor (float ou null), valor_aproximado (boolean).\n"
            f"Data de referência do pedido: {data_hora_ref}\n"
            f"Texto do pedido: {texto}"
        )

        self.ultimo_erro = None
        try:
            if self.provider == "gemini":
                return self._chamar_gemini_json(prompt)
            if self.provider == "openai":
                return self._chamar_openai_json(prompt)
        except Exception as exc:
            self.ultimo_erro = str(exc)[:220]
            return None
        return None

    def _chamar_gemini_json(self, prompt: str) -> Optional[Dict[str, Any]]:
        url = (
            self.base_url
            or f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
        }
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(url, params={"key": self.api_key}, json=payload)
            resp.raise_for_status()
            data = resp.json()

        usage = data.get("usageMetadata", {})
        self.uso.chamadas += 1
        self.uso.tokens_entrada += int(usage.get("promptTokenCount", 0))
        self.uso.tokens_saida += int(usage.get("candidatesTokenCount", 0))

        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        if text.startswith("```"):
            text = text.strip("`").removeprefix("json").strip()
        return json.loads(text)

    def _chamar_openai_json(self, prompt: str) -> Optional[Dict[str, Any]]:
        url = self.base_url or "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        usage = data.get("usage", {})
        self.uso.chamadas += 1
        self.uso.tokens_entrada += int(usage.get("prompt_tokens", 0))
        self.uso.tokens_saida += int(usage.get("completion_tokens", 0))

        text = data["choices"][0]["message"]["content"]
        return json.loads(text)

    def redigir_resposta_llm(
        self,
        acao: str,
        solicitante_nome: str,
        justificativa: str,
        dados_seguros: Dict[str, Any],
    ) -> Optional[str]:
        """Usa a LLM em nuvem para redigir resposta cordial (≤ 5 linhas) usando apenas dados já mascarados."""
        if not self.ativo:
            return None

        prompt = (
            "Você é um assistente do time financeiro do Grupo OLX. Redija uma resposta em português, "
            "tom cordial e objetivo, com NO MÁXIMO 4 linhas.\n"
            "Regras obrigatórias:\n"
            "- Nunca invente dados.\n"
            "- Nunca inclua conta bancária completa nem código de barras.\n"
            "- Se acao == 'enviar': cite fornecedor, data, valor e (se houver) conta mascarada.\n"
            "- Se acao == 'pedir_informacao': peça exatamente data ou valor faltante.\n"
            "- Se acao == 'escalar': avise que o time financeiro vai analisar e retornar.\n"
            f"Solicitante: {solicitante_nome}\n"
            f"Ação decidida pelo motor de política: {acao}\n"
            f"Justificativa: {justificativa}\n"
            f"Dados seguros permitidos: {json.dumps(dados_seguros, ensure_ascii=False)}\n"
            "Responda apenas com o texto final da mensagem."
        )
        try:
            if self.provider == "gemini":
                url = (
                    self.base_url
                    or f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
                )
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.2},
                }
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(url, params={"key": self.api_key}, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                usage = data.get("usageMetadata", {})
                self.uso.chamadas += 1
                self.uso.tokens_entrada += int(usage.get("promptTokenCount", 0))
                self.uso.tokens_saida += int(usage.get("candidatesTokenCount", 0))
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()

            if self.provider == "openai":
                url = self.base_url or "https://api.openai.com/v1/chat/completions"
                headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
                payload = {
                    "model": self.model,
                    "temperature": 0.2,
                    "messages": [{"role": "user", "content": prompt}],
                }
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(url, headers=headers, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                usage = data.get("usage", {})
                self.uso.chamadas += 1
                self.uso.tokens_entrada += int(usage.get("prompt_tokens", 0))
                self.uso.tokens_saida += int(usage.get("completion_tokens", 0))
                return data["choices"][0]["message"]["content"].strip()
        except Exception:
            return None
        return None
