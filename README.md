# Agente de Atendimento de Comprovantes de Pagamento — Case Next AI | Grupo OLX

Sistema agentico desenvolvido para o **Case prático Next AI — Banca de Gestores (Grupo OLX)**, automatizando a triagem, busca, validação de compliance e redação de respostas para solicitações internas de comprovantes de pagamento.

---

## 1. Visão Geral da Solução

O sistema foi desenhado em **6 camadas segregadas por responsabilidade** (veja os diagramas AS-IS e TO-BE em [docs/decisoes_arquitetura.md](docs/decisoes_arquitetura.md)):

1. **Canais / Adaptadores de Entrada:** unificam solicitações de `pedidos.csv`, `slack_export.json` e `emails/*.eml` (e preparados para Teams/webhooks) em um contrato JSON padrão.
2. **Serviço FastAPI (`app.py`, `controller/`):** expõe `POST /v1/pedidos`, `POST /v1/pedidos/lote-csv` e uma **interface web leve de demonstração (`GET /`)** para apresentações ao vivo.
3. **Agente de IA Híbrido (`skills/`):**
   - **1ª linha local (custo R$ 0,00):** extração estruturada em PT-BR (protocolo, CNPJ, data exata/mês/relativa, valor exato/aproximado, folha `CC-RH-02`) + normalização *fuzzy* (`RapidFuzz`) contra os 1.805 fornecedores.
   - **Fallback seletivo via API de LLM em nuvem (`skills/llm_client.py`):** plugável via `.env` (`gemini` ou `openai`) para textos fora do padrão ou demonstrações interativas.
4. **Pipeline ETL Isolado (`tratamento/`):** ingere os 175 arquivos heterogêneos (100 XMLs inclusive 10 malformados, 50 TXTs em 3 layouts/encodings e 25 Excels multi-abas), limpa os dados e deduplica por `protocolo` priorizando sempre a **2ª via**, gerando a **Base Canônica SQLite** (`dados/base_canonica.sqlite`).
5. **Motor de Política Determinístico (`services/politica_service.py`):** aplica em código puro as **6 regras de atendimento** (sigilo de folha `CC-RH-02`, área dona + fallback de CC padrão, desambiguação de múltiplos pagamentos, mascaramento bancário / omissão de código de barras, escalonamento sem invenção e informação mínima).
6. **Human-in-the-Loop (HITL):** casos sem comprovante ou fora de permissão são escalados ao financeiro já triados com protocolo, arquivo e justificativa.

---

## 2. Organização de Pastas (PEP 8)

```text
Next-AI-Case-da-Banca-de-Gestores-Grupo-OLX/
├── app.py                   # Entrypoint FastAPI (rotas REST + interface demo GET /)
├── controller/              # Camada de borda: endpoints REST, schemas Pydantic e UI demo
├── services/                # Orquestração do agente, Motor de Política (6 regras), SQLite e batch
├── skills/                  # Ferramentas do agente (NLP, fuzzy fornecedores, LLM nuvem, redator)
├── tratamento/              # Pipeline ETL isolado (XML, TXT, XLSX -> SQLite) + adaptadores de pedidos
├── dados/                   # Onde colocar a base_candidato/ (NÃO versionada no Git)
├── testes/                  # Testes automatizados pytest (formatos ETL, 6 regras e FastAPI)
├── resultados/              # predicoes.csv (7.800 pedidos) + métricas de ETL e execução
├── docs/                    # Decisões de arquitetura, qualidade de dados, uso de IA, custos e SVGs
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## 3. Como Rodar o Projeto do Zero

### Pré-requisitos
- Python **3.11+**

### Passo 1 — Clonar e instalar dependências
```bash
git clone <url-do-repositorio>
cd Next-AI-Case-da-Banca-de-Gestores-Grupo-OLX
python -m venv .venv

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install -r requirements.txt
```

### Passo 2 — Posicionar a base de dados (não incluída no repositório)
Por regra do exercício, a `base_candidato/` não é republicada no GitHub. Extraia o conteúdo da base diretamente em `./dados/base_candidato/` (sem aninhar outra pasta `base_candidato/` dentro) de modo que a estrutura fique assim:

```text
dados/
└── base_candidato/
    ├── centros_de_custo.xlsx
    ├── comprovantes/
    │   ├── xml/
    │   ├── txt/
    │   └── excel/
    ├── pedidos/
    │   ├── pedidos.csv
    │   ├── slack_export.json
    │   └── emails/
    └── treino/
        └── respostas_treino.csv
```

Em seguida, crie o `.env` a partir do `.env.example`:

```bash
copy .env.example .env
# Opcional: preencha LLM_PROVIDER=gemini e LLM_API_KEY=... para ativar o fallback em nuvem
```

### Passo 3 — Executar o Pipeline ETL (gera a Base Canônica SQLite)
```bash
python -m tratamento.etl_pipeline
```
Isso processa os 175 arquivos (XML, TXT, XLSX), gera `dados/base_canonica.sqlite` (~12s) e salva `resultados/metricas_etl.json`.

### Passo 4 — Gerar `resultados/predicoes.csv` (7.800 pedidos) e avaliar treino (200)
```bash
python -m services.gerar_predicoes
```

### Passo 5 — Subir o Serviço FastAPI e a Interface de Demonstração
```bash
uvicorn app:app --reload
```
- **Interface de demonstração:** `http://127.0.0.1:8000/`
- **Documentação interativa (Swagger):** `http://127.0.0.1:8000/docs`

### Passo 6 — Rodar os testes automatizados
```bash
pytest -v testes/
```

---

## 4. O que Foi Implementado vs. Fora de Escopo

### Implementado (MVP)
- Pipeline ETL tolerante a falhas para XML (`v1`/`v2`, malformados/truncados), TXT (`;`, `|`, largura fixa 103, UTF-8/Latin-1) e Excel (multi-abas, cabeçalho variável, 27 rótulos de colunas).
- Deduplicação por protocolo priorizando a 2ª via e indexação em SQLite.
- Agente Híbrido (1ª linha local + interface plugável de API de LLM em nuvem) + Motor de Política determinístico (Regras 1 a 6).
- Serviço FastAPI (`POST /v1/pedidos`, `POST /v1/pedidos/lote-csv`), interface web leve de demonstração (`GET /`), runner batch (`resultados/predicoes.csv`) e suíte `pytest`.
- Documentação completa em `docs/`.

### Fora de Escopo (Próximos Passos para Produção)
- Autenticação corporativa (SSO / OAuth2) e controle de acesso por perfil.
- Portal web completo para gestão de SLA e fila operacional HITL pelo time financeiro.
- Webhooks reais de produção para Slack, Microsoft Teams e disparo real de e-mails (SMTP/Graph API).
- Orquestrador agendado (Airflow/Cron) para ingestão incremental diária dos arquivos bancários.

---

## 5. Documentação Complementar (`docs/`)

- [Decisões de Arquitetura e Fluxos AS-IS / TO-BE](docs/decisoes_arquitetura.md)
- [Relatório de Qualidade de Dados](docs/relatorio_qualidade_dados.md)
- [Registro do Uso de IA](docs/registro_uso_ia.md)
- [Estimativa de Custo](docs/estimativa_custo.md)
