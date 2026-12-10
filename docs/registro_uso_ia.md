# Registro do Uso de IA

> **Status:** Atualizado continuamente durante o desenvolvimento.
> **Entregável do Case:** Histórico das ferramentas usadas, principais prompts e o que foi aceito ou rejeitado das sugestões.

---

## 1. Ferramentas Utilizadas

| Ferramenta | Papel no Projeto |
| --- | --- |
| **Antigravity (Agente de Desenvolvimento)** | Exploração inicial da base, desenho do processo AS-IS/TO-BE, apoio à arquitetura, código, testes e documentação viva em `./entregaveis/`. |
| *(A preencher: LLM/modelo usado em runtime no agente, se aplicável)* | *(Ex.: extração de entidades / redação de respostas)* |

---

## 2. Diário de Decisões — Prompts, Sugestões Aceitas e Rejeitadas

### Sessão 1 — Entendimento dos dados e Desenho de Processo (AS-IS / TO-BE)

| Momento | Intenção / Prompt do Candidato | O que a IA sugeriu | O que foi **ACEITO** | O que foi **REJEITADO / CORRIGIDO** |
| --- | --- | --- | --- | --- |
| **1. Mapeamento dos dados** | *"Queria entender os dados, relacionamentos, como conversam"* | Inspeção via Python nos arquivos reais de `base_candidato/` + diagrama de chaves (`email`/`id_slack` → `solicitantes`, `protocolo`/`via` → comprovantes, fallback `fornecedores`). | Mapa de relacionamentos e entendimento das 4 camadas de dados. | — |
| **2. Fluxo AS-IS vs TO-BE (v1)** | *"Antes de começar a codificar, quero focar no processo... `Source To Pay.pdf` é uma referência (Visio)"* | Diagrama Mermaid em `.md` e primeiro SVG resumido com blocos consolidados (`Qtd?`, `Regra?`). | Padrão visual de raias (*swimlanes*) e legenda por cor inspirada no *Source to Pay*. | **Rejeitado:** Mermaid não renderizava no editor local; **rejeitado** o resumo excessivo em caixas genéricas e fluxos com linhas cruzando. Exigido fluxo **explícito, atômico, linear e sem cruzamentos**. |
| **3. Encapsulamento FastAPI e textos contextuais (v2)** | *"Vamos encapsular em FastAPI... textos precisam dar contexto (o que faz, de onde vem, para onde vai)"* | Inclusão da camada FastAPI no TO-BE junto com ETL e textos enriquecidos em todos os blocos/losangos. | Encapsulamento multicanal via FastAPI (`POST /v1/pedidos`) e textos contextuais completos em cada etapa. | **Rejeitado:** FastAPI e ETL estavam na mesma raia; **corrigido** por princípio de segregação de responsabilidades. |
| **4. Segregação de camadas e validação antecipada (v3)** | *"FastAPI e ETL não podem ficar na mesma camada... em que momento avalia se os pedidos têm todas as informações? Precisa ser antes do ETL"* | 6 raias segregadas (Solicitante, Serviço FastAPI, Agente de IA, Pipeline ETL isolado, Motor de Política, Financeiro HITL) + `Gate 2c` (Pydantic na FastAPI) e `Gate 4` (Regra 6) antes da Base Canônica. | Arquitetura de 6 camadas segregadas e validação em dois níveis (sintática na FastAPI com HTTP 422 + semântica antes da consulta à base). | — |
| **5. Estratégia de execução da IA (Local vs. Nuvem)** | *"Essa parte de IA funciona localmente ou exige computação em nuvem?"* | Comparativo entre 3 opções: (A) 100% local via Ollama, (B) 100% nuvem via API, (C) Híbrida (1ª linha local determinística/*fuzzy* + LLM seletivo plugável). | **Opção C (Híbrida):** máxima reprodutibilidade local (R\$ 0,00 na 1ª linha) com fallback plugável de LLM e forte economia em produção. | Descartadas Opção A pura (lentidão em CPU para 8k pedidos) e Opção B pura (custo desnecessário em pedidos simples). |
| **6. Interface de demonstração para a Banca** | *"Quero uma interface de entrada para demonstrar entrada em linguagem natural e saída com o comprovante"* | IA inicialmente sugeriu usar apenas Swagger UI (`/docs`) + CLI. | Interface web leve servida pela própria FastAPI (`GET /`) consumindo `POST /v1/pedidos`, ideal para demonstração ao vivo para gestores não técnicos. | **Rejeitado:** ficar apenas no Swagger UI para demonstração à banca de negócios. |
| **7. Remoção do Gate redundante 422** | *"No seu erro 422, quando me referi já era sobre o que faz em 4. info mínima p/ busca"* | IA havia criado um losango extra (`2c` / HTTP 422) na FastAPI além da `Etapa 4` (Regra 6). | Manter apenas a validação explícita de informação mínima na `Etapa 4` (Regra 6) antes da consulta à Base Canônica. | **Rejeitado:** gate `2c / Erro 422` redundante removido do diagrama e da documentação. |
| **8. Stack Python e LLM via API em Nuvem** | *"Qual stack/libs sugere? ... Se caracteriza como agente de IA sem LLM externa? ... API em Nuvem"* | Stack enxuta (`pandas`, `openpyxl`, `sqlite3`, `fastapi`, `rapidfuzz`, `pytest`) + **API de LLM em Nuvem** plugável via `.env` atuando nos casos complexos e na demo ao vivo, descartando `scikit-learn`. | Stack aprovada + **API em Nuvem** combinada com 1ª linha local (Opção C) para caracterizar um Agente de IA Generativa real com custo otimizado. | Descartado `scikit-learn` (compliance determinístico) e descartado rodar sem nenhuma LLM por risco estratégico na Banca *Next AI*. |
| **9. Estrutura do repositório e Git Flow** | *"Estrutura `app.py`, `controller/`, `services/`, `skills/` em PEP 8 + branches `dev` e `homolog` com commits `[FEAT]`/`[FIX]` granulares"* | Scaffold PEP 8 + pipeline ETL + skills + motor de política + FastAPI + Demo UI + testes `pytest` + `predicoes.csv`. | Estrutura aprovada; 3 rodadas de `[FIX]` elevaram acurácia no treino de 92,5% para **100,0% (200/200)** com **0 erros graves** e 6/6 testes `pytest` aprovados. | Corrigidos pela análise de erros: recuperação bloco a bloco nos 10 XMLs malformados, troca de `WRatio` por `ratio` estrito no fuzzy (zerando falsos positivos) e suporte explícito a pedidos de Folha (`CC-RH-02`). |
| **10. Bug real pego em teste manual na Demo UI** | *"Pedi folha de outubro no valor de R\$ 43 e enviou R\$ 1.572.281,03 — informei o valor errado, o que as regras dizem?"* | Diagnóstico: regex de valor só capturava números com centavos (`,00`), ignorando inteiros como `R\$ 43` e violando a Regra 5. | Corrigido extrator para capturar valores inteiros explícitos (`R\$ 43`, `valor de 43`, `43 reais`) + teste de regressão em `pytest`, garantindo `escalar` (Regra 5). | **Corrigido:** erro real descoberto pelo candidato durante teste interativo na interface web. |

---

*(Novas entradas serão registradas aqui conforme avançarmos na análise de dados, implementação do ETL, FastAPI, Agente e Testes.)*
