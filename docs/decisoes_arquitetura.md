# Decisões de Arquitetura — Agente de Comprovantes de Pagamento

> **Status:** Em construção contínua (atualizado conforme o desenvolvimento avança).
> **Entregável do Case:** Documento explicando o processo (AS-IS vs TO-BE), o porquê de cada componente escolhido, alternativas descartadas e pontos de intervenção humana (*Human-in-the-Loop*).

---

## 1. Processo Atual (AS-IS) vs. Processo Proposto (TO-BE)

### 1.1 Fluxo Atual (AS-IS — 100% Manual)

Hoje o atendimento de comprovantes é 100% manual, fragmentado em **3 canais de entrada** (CSV, Slack e E-mail) e **175 arquivos dispersos** (100 XML, 50 TXT, 25 XLSX; 150.000 registros), com alto risco operacional e de compliance (Folha `CC-RH-02`, área incorreta e vazamento de conta bancária ou código de barras).

![Fluxo AS-IS — Processo Atual Manual](imagens/fluxo_as_is.svg)

---

### 1.2 Fluxo Proposto (TO-BE — 6 Camadas Segregadas por Responsabilidade)

Para evitar acoplamento entre canais de entrada, limpeza de dados e regras de compliance, a solução foi segregada em **6 camadas independentes**:

1. **Solicitante:** envia pedido no canal original (Slack, E-mail, Teams ou CSV) e recebe a resposta final.
2. **Serviço FastAPI (Borda e Orquestração — separado do ETL):** encapsula qualquer canal em um payload JSON padrão (`POST /v1/pedidos`), consulta a área do solicitante, grava auditoria (`predicoes.csv`) e devolve a resposta.
3. **Agente de IA (Camada Cognitiva — NLP & Comunicação):** extrai entidades do texto livre (fornecedor/CNPJ, data real resolvendo relativas, valor, protocolo), **avalia se o pedido possui informações mínimas para busca (`Etapa 4` — Regra 6) antes de consultar a Base Canônica**, normaliza fornecedor com erros de digitação e redige o rascunho cordial em PT-BR (≤ 5 linhas).
4. **Pipeline ETL (Camada de Dados — Isolada e Batch):** roda de forma desacoplada da API; ingere os 175 arquivos brutos (XML, TXT, XLSX), limpa/padroniza campos e deduplica por `protocolo` priorizando **2ª via (`via = 2`)**, disponibilizando a **Base Canônica** apenas para leitura + **Relatório de Qualidade de Dados**.
5. **Motor de Política e Compliance (Determinístico):** aplica em código puro (sem depender de probabilidade do LLM) as **Regras 1, 2, 3, 4 e 5** da política de atendimento.
6. **Financeiro — Human-in-the-Loop (HITL):** fila priorizada de casos escalados com protocolo, arquivo e justificativa prontos.

![Fluxo TO-BE — Processo Proposto em 6 Camadas](imagens/fluxo_to_be.svg)

### Detalhamento Linear das Etapas (TO-BE)

| Etapa | Camada (Raia) | O que faz, de onde vem e para onde vai | Gate / Saída |
| --- | --- | --- | --- |
| **1** | Solicitante | Área interna envia pedido no canal de origem (Slack, E-mail, Teams ou CSV). | Mensagem bruta |
| **2a / 2b** | Serviço FastAPI | Adaptador encapsula o canal no JSON padrão e envia para `POST /v1/pedidos`. | Requisição padronizada |
| **2c** | Serviço FastAPI | **Identifica área do pedido:** cruza `email` ou `id_slack` na aba `solicitantes` (`centros_de_custo.xlsx`). | Área do solicitante |
| **3** | Agente de IA | **Extrai entidades do pedido:** lê texto livre (fornecedor/CNPJ, data real via `data_hora`, valor, protocolo). | Entidades estruturadas |
| **4** | Agente de IA | **Validação de Informação Mínima (Regra 6, antes da Base Canônica):** texto traz dados mínimos p/ identificar o pagamento? Se NÃO, devolve direto para redação sem consultar a base. | NÃO → `pedir_informacao` |
| **5 / 6** | Agente de IA | Normaliza fornecedor contra aba `fornecedores` (erros de digitação) e consulta a Base Canônica (leitura isolada do ETL). | Pagamentos candidatos |
| **ETL 1–3** | Pipeline ETL (Isolado) | Batch: ingere 175 arqs (XML/TXT/XLSX) → limpa campos → deduplica por protocolo (2ª via) → Base Canônica. | Base Canônica + Qualidade |
| **7** | Política (Regra 5) | **Encontrou algum comprovante?** Se 0, proibido inventar/aproximar → envia para fila HITL. | NÃO → `escalar` |
| **8** | Política (Regra 3) | **É um único pagamento distinto?** Se > 1 protocolo distinto → pede data ou valor. | NÃO → `pedir_informacao` |
| **9 / 9b** | Política (Regra 2) | **Comprovante informa CC?** Se vazio, busca `centro_custo_padrao` na aba `fornecedores`. | Fallback de CC |
| **10** | Política (Regra 2) | **Área do pedido é a Área Dona do CC?** Cruza CC com `centros_de_custo`. Se SIM, libera (inclui RH na folha). | SIM → libera |
| **11** | Política (Regra 1) | Se área ≠ dona, testa **É Folha (`CC-RH-02`) pedida por Finanças?** Se SIM, libera; se NÃO, fila HITL. | NÃO → `escalar` |
| **12** | Política (Regra 4) | **Mascara dados bancários:** exibe máx. 4 últimos dígitos da conta e omite código de barras de boleto. | Ação `enviar` |
| **13** | Financeiro (HITL) | Recebe casos escalados já triados com protocolo, arquivo e justificativa. | Fila HITL |
| **14** | Agente de IA | Redige `resposta_rascunho` (PT-BR cordial, ≤ 5 linhas) conforme ação decidida. | `resposta_rascunho` |
| **15 / 16** | FastAPI → Solicitante | FastAPI grava auditoria (`predicoes.csv`) e devolve resposta ao canal de origem. | Fim do atendimento |

---

### 1.3 Mapa Relacional da Base Canônica (`dados/base_canonica.sqlite`)

O Pipeline ETL consolida os 175 arquivos de comprovantes e as 3 abas de `centros_de_custo.xlsx` em **4 tabelas SQLite indexadas** (`< 1 ms` por consulta), usadas tanto pelo Agente de IA quanto pelo Motor de Política determinístico:

![Mapa Relacional — Base Canônica SQLite](imagens/mapa_relacional.svg)

---

## 2. Principais Decisões de Arquitetura e Alternativas Descartadas

| Decisão | O que escolhemos | Por que escolhemos | Alternativas descartadas |
| --- | --- | --- | --- |
| **Encapsulamento como serviço** | **FastAPI** na borda (`POST /v1/pedidos`) | No dia a dia real, qualquer canal (Slack, E-mail, Teams, CSV) integra no mesmo contrato JSON padronizado, desacoplado do núcleo. | Script monolítico acoplado a cada canal; misturar API e ETL na mesma camada. |
| **Separação API × ETL** | **Pipeline ETL isolado (batch)** gerando Base Canônica limpa | Os 150k comprovantes mudam em lote bancário/ERP, não a cada mensagem; isolar o ETL evita lentidão na API e facilita testes automatizados e auditoria de qualidade. | Ler 175 arquivos XML/TXT/XLSX em tempo real a cada pedido. |
| **Híbrido: IA para NLP + Código Determinístico para Regras** | IA apenas onde há linguagem natural; **regras 1–5 e mascaramento em código determinístico** | Compliance financeiro (sigilo de folha `CC-RH-02`, área dona, proteção de conta bancária e código de barras) **não pode depender de probabilidade** nem sofrer alucinação. | Agente 100% LLM decidindo permissão e mascaramento via prompt. |
| **Validação antecipada (Regra 6 antes da base)** | **Etapa 4 (`Info mínima p/ busca`)** executada antes de consultar a Base Canônica | Evita buscas desnecessárias quando o pedido não traz dados mínimos suficientes (ex.: sem data, valor ou protocolo), retornando rápido com `pedir_informacao`. | Validar completude apenas após buscar em toda a base. |
| **Camada de IA Híbrida (Opção C + API em Nuvem)** | **1ª linha local (NLP/regex + *RapidFuzz* nos 1.805 fornecedores)** + **LLM via API em Nuvem** (plugável via `.env`, ex.: Gemini Flash / OpenAI) acionada nos casos complexos/ambíguos e na demonstração ao vivo com *tool calling* | Une o melhor dos dois mundos: demonstra um **Agente de IA Generativa real** (com ferramentas e compreensão de linguagem natural livre) sem exigir GPU local, mantendo o custo próximo de R\$ 0,00 (via roteamento seletivo + free tier) e permitindo fallback local caso o avaliador rode sem chave. | 100% LLM em nuvem para todos os 8.000 pedidos (custo e latência desnecessários nos casos estruturados); 100% regex sem LLM (perde flexibilidade semântica e não caracteriza agente de IA generativa); `scikit-learn` supervisionado (regras de compliance são determinísticas, não probabilísticas). |
| **Stack Tecnológica** | **ETL/Dados:** `pandas`, `openpyxl`, `lxml`, `charset-normalizer`, `sqlite3` (Base Canônica indexada)<br>**API & Demo:** `fastapi`, `uvicorn`, `pydantic`, `python-multipart`<br>**Agente IA:** `rapidfuzz`, `unidecode`, `httpx` (API LLM em nuvem)<br>**Testes:** `pytest` | Stack Python leve (~10 dependências), fácil de reproduzir em qualquer máquina com `pip install -r requirements.txt`; SQLite responde consultas nos 150k registros em `< 1 ms` sem precisar subir banco externo. | Banco externo (Postgres/Docker obrigatório para rodar localmente); frameworks pesados de orquestração que escondem o controle determinístico das regras. |
| **Interface de Demonstração (Banca)** | **Página web leve servida pela própria FastAPI (`GET /`)** consumindo `POST /v1/pedidos` (+ Swagger `/docs` e CLI batch) | Permite demonstrar ao vivo para o time financeiro (plateia não técnica) a entrada em linguagem natural e a saída visual com ação, rascunho mascarado e comprovante localizado — sem adicionar complexidade de build front-end (Node/React). | Mostrar apenas JSON no Swagger (pouco amigável para público de negócio); construir SPA React/Next.js separada (over-engineering no MVP). |

### Escopo do MVP vs. Fora de Escopo (Próximos Passos)
- **Dentro do escopo:** Pipeline ETL dos 175 arquivos, Serviço FastAPI (`POST /v1/pedidos`, `POST /v1/pedidos/lote-csv`, `GET /` interface de demonstração), Agente Híbrido + Motor de Política (6 regras), runner CLI para os 8.000 pedidos (`predicoes.csv`) e testes automatizados.
- **Fora de escopo (Produção):** Autenticação corporativa (SSO), portal completo de gestão de SLA da fila HITL e conectores/webhooks reais de Slack, Teams e servidor de E-mail (SMTP/Graph API).

---

## 3. Pontos de Intervenção Humana (*Human-in-the-Loop*)

1. **Sem comprovante encontrado (Regra 5):** o sistema nunca inventa nem aproxima um registro — escala automaticamente para o financeiro com o histórico de busca.
2. **Acesso restrito / Sigilo de Folha (Regras 1 e 2):** comprovantes de outra área ou de Folha (`CC-RH-02`) pedidos fora de RH/Finanças são bloqueados pelo motor determinístico e enviados à fila HITL com protocolo, arquivo e justificativa prontos.
3. **Anomalias de Qualidade de Dados (ETL):** registros corrompidos/quarentena identificados no ETL são registrados no Relatório de Qualidade para saneamento na origem.
