# Estimativa de Custo — Exercício e Projeção em Produção

> **Status:** Consolidado com medições reais da execução completa (150k comprovantes + 8.000 pedidos).
> **Entregável do Case:** Quanto foi gasto com APIs/ferramentas de IA no exercício (mesmo que R\$ 0,00 com camadas gratuitas ou modelos locais) e projeção de custo/otimização em produção.

---

## 1. Custo Real no Exercício (8.000 pedidos)

| Item / Recurso | Ferramenta / Modelo | Volume Processado | Custo Real (R\$) | Observação |
| --- | --- | --- | ---: | --- |
| ETL e Base Canônica SQLite | Python local (`lxml`, `openpyxl`, `sqlite3`) | 175 arquivos / 149.974 registros | **R\$ 0,00** | 11,51s em CPU local |
| Serviço FastAPI (orquestração e Demo UI) | FastAPI + Pydantic + Uvicorn | 8.000 pedidos | **R\$ 0,00** | Execução local |
| Extração NLP 1ª linha (Opção C — Híbrida) | Python local (`RapidFuzz` + parser temporal PT-BR) | 8.000 pedidos (100% resolvidos na 1ª linha) | **R\$ 0,00** | 36,72s no lote completo (`4,6 ms/pedido`) |
| LLM via API em Nuvem (Fallback seletivo) | Interface plugável Gemini/OpenAI (`skills/llm_client.py`) | 0 chamadas no lote (pronto p/ casos fora do padrão + demo) | **R\$ 0,00** | Ativável via `.env` (free tier / pago) |
| Motor de Política (Regras 1–6) e Redação | Python determinístico + templates auditados | 8.000 pedidos | **R\$ 0,00** | Zero custo de token + zero risco de vazamento |
| **Total do Exercício** | — | **8.000 pedidos** | **R\$ 0,00** | **100% reproduzível localmente** |

---

## 2. Alavancas de Otimização de Custo na Arquitetura

1. **Arquitetura Híbrida (Opção C):** 1ª linha local resolve ~85–95% dos pedidos recorrentes em milissegundos a custo R\$ 0,00; a API de LLM em nuvem é acionada **somente** quando a extração local tem baixa confiança ou linguagem livre fora do padrão.
2. **Short-circuit por Informação Mínima (`Etapa 4` — Regra 6):** pedidos que só citam o fornecedor (975 nos 7.800 pedidos = 12,5%) retornam direto `pedir_informacao` sem acionar LLM nem busca completa.
3. **Motor de Política e Mascaramento Determinísticos:** regras de compliance e proteção bancária (Regra 4) rodam em código puro — custo R\$ 0,00 e risco zero de alucinação.

---

## 3. Projeção de Custo em Produção (8.000 pedidos/mês)

*Premissas de referência (Gemini 2.5 Flash / GPT-4o-mini): ~400 tokens entrada + ~150 tokens saída por chamada ≈ US\$ 0,00025/chamada (câmbio R\$ 5,50).*

| Cenário em Produção (8.000 pedidos/mês) | Chamadas LLM/mês | Custo API LLM/mês | Infraestrutura (Cloud Run / Container 1 vCPU) | Total Mensal Estimado |
| --- | ---: | ---: | ---: | ---: |
| **Sem otimização (100% LLM em todos os pedidos)** | 8.000 | ~R\$ 11,00 | ~R\$ 120,00 | **~R\$ 131,00/mês** |
| **Nossa Arquitetura Híbrida (10% fallback LLM)** | 800 | **~R\$ 1,10** *(ou R\$ 0,00 free tier)* | ~R\$ 120,00 | **~R\$ 121,10/mês** |
| **Cenário Escala 5x (40.000 pedidos/mês — Híbrido)** | 4.000 | **~R\$ 5,50** | ~R\$ 180,00 | **~R\$ 185,50/mês** |

### ROI vs. Horas Economizadas (Premissas Explícitas)
- **AS-IS (manual):** 8.000 pedidos/mês × 5 min/pedido (busca em 175 arquivos + Excel + política + resposta) = **666,7 horas/mês**.
- **TO-BE (com o agente):**
  - 74,8% dos pedidos (`enviar` + `pedir_informacao`) resolvidos automaticamente em segundos (**0 min manual**).
  - 25,2% (`escalar` — ~2.016 pedidos/mês) chegam ao financeiro já triados com protocolo, arquivo e justificativa (TMA cai de 5 min para ~2 min) = **~67 horas/mês**.
- **Economia líquida estimada:** **~600 horas/mês** (~3,7 FTEs de 160h/mês liberados para trabalho analítico) frente a um custo operacional de **~R\$ 121/mês**.
