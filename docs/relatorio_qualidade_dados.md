# Relatório de Qualidade de Dados

> **Status:** Varredura diagnóstica completa concluída sobre 100% da `base_candidato/` (175 arquivos de comprovantes, 8.000 pedidos e 3 abas cadastrais).
> **Entregável do Case:** Mapeamento dos defeitos encontrados na base, como cada um foi tratado e o que foi sinalizado ou descartado.

---

## 1. Inventário Geral da Base Analisada (`base_candidato/`)

| Origem | Arquivos / Volume | Estrutura Encontrada | Integridade Estrutural |
| --- | --- | --- | --- |
| `comprovantes/xml/` | 100 arquivos (~50k reg.) | Layouts `v1` (`<pagamento>`) e `v2` (`<Registro>`); **10 arquivos misturam v1+v2** | **10 arquivos malformados** (exigem saneamento/recuperação antes do parse) |
| `comprovantes/txt/` | 50 arquivos (50.024 linhas) | 20 delimitados por `;`, 15 por `\|`, 15 largura fixa (`103` chars) | **8 arquivos em Latin-1** (42 UTF-8) + linhas truncadas / colunas extras |
| `comprovantes/excel/` | 25 arquivos (58 abas / 50.240 linhas) | 3 padrões de nomes de colunas (27 rótulos); cabeçalho varia da **linha 1 à 5** | 0 arquivos corrompidos; **9 abas `aux`** sem comprovantes (ignoradas) |
| `pedidos/` | 8.000 pedidos (3k CSV, 3k Slack, 2k `.eml`) | 8.000 IDs únicos (`PED-0001` a `PED-8000`) | **100% íntegros:** 0 duplicados, 0 textos vazios, 0 solicitantes desconhecidos |
| `centros_de_custo.xlsx` | 3 abas | 54 CCs, 1.805 fornecedores, 24 solicitantes | 100% consistente com os 8.000 pedidos |
| `treino/respostas_treino.csv` | 200 pedidos | 100 `enviar`, 50 `pedir_informacao`, 50 `escalar` | Gabarito validado para calibração sem vazamento |

---

## 2. Mapa Detalhado de Defeitos Encontrados e Tratamentos

### 2.1 Comprovantes XML (`comprovantes/xml/` — 100 arquivos)

| Defeito Identificado | Ocorrência Medida | Exemplos Reais | Tratamento no ETL | Ação (Tratado / Sinalizado / Descartado) |
| --- | --- | --- | --- | --- |
| **XML malformado por `&` não escapado** | Parte dos 10 XMLs quebrados | `Silva & Araújo`, `Pinheiro & Carvalho`, `Ribeiro & Araújo` em `export_banco_011.xml`, `lote_202606_58.xml`, `pagamentos_set_83.xml` | Pré-saneamento escapando `&` soltos para `&amp;` antes do parse | **Tratado** (registros recuperados) |
| **Tags mal fechadas (`mismatched tag`)** | Parte dos 10 XMLs quebrados | `lote_202602_19.xml`, `remessa_1206_1606.xml`, `retorno_0013.xml`, `retorno_0056.xml` | Parse tolerante (`lxml` com `recover=True`) + extração por bloco de registro | **Tratado e Sinalizado** |
| **Arquivo truncado no final (`unclosed token`)** | Parte dos 10 XMLs quebrados | `pagamentos_jul_71.xml` (linha 502 termina em `<Registro protocolo="PAG-`), `remessa_0705_1105.xml`, `remessa_2403_2703.xml` | Recupera todos os registros íntegros anteriores; descarta apenas o fragmento truncado final | **Fragmento final descartado e sinalizado** |
| **Layouts `v1` e `v2` misturados no mesmo arquivo** | **10 arquivos** (25.482 `v1` + 19.511 `v2` nos 90 íntegros) | `<pagamento>` e `<Registro>` coexistindo no mesmo lote | Parser iterativo detecta tag elemento a elemento | **Tratado** |
| **Formatos heterogêneos de data + datas vazias** | 4 formatos (`DD/MM/YYYY`: 9.996; `DD-mon-YYYY`: 9.926; `YYYY-MM-DD`: 8.143; `DD/MM/YY`: milhares) + **377 vazias** | `07-jan-2026`, `2026-01-07`, `03/04/26` | Parser multi-formato normalizando para ISO `YYYY-MM-DD` (datas vazias marcadas como `NULL` e sinalizadas) | **Tratado / Vazias sinalizadas** |
| **Formatos heterogêneos de valor + vazios/inválidos** | `R$ ...` (12.152), `1234,56` (11.498), `1.234,56` (10.581), `1234.56` (10.431), **331 vazios**, **560 inválidos/≤ 0** | `5941.69` vs `R$ 993,31` no mesmo arquivo | Normalizador monetário para `float` (2 casas); valores `≤ 0` ou vazios sinalizados na quarentena | **Tratado / Inválidos sinalizados** |
| **Centro de custo ausente** | **443 registros** (nos 90 XMLs íntegros) | `<centroCusto/>` vazio | Fallback determinístico para `centro_custo_padrao` na aba `fornecedores` (Regra 2) | **Tratado (Regra 2)** |
| **Protocolos e CNPJs fora do padrão** | **275 protocolos** anômalos; **911 CNPJs** ≠ 14 dígitos | Protocolo sem hífen ou incompleto; CNPJ truncado/sem zero à esquerda | Normalização de protocolo (`PAG-YYYY-NNNNNN`) e CNPJ (somente dígitos); irreparáveis sinalizados | **Tratado / Irreparáveis sinalizados** |

---

### 2.2 Comprovantes TXT (`comprovantes/txt/` — 50 arquivos / 50.024 linhas)

| Defeito Identificado | Ocorrência Medida | Exemplos Reais | Tratamento no ETL | Ação |
| --- | --- | --- | --- | --- |
| **Encoding diferente de UTF-8** | **8 arquivos em Latin-1 (CP1252)** vs. 42 UTF-8 | Acentos quebrados ao abrir em UTF-8 estrito | Detecção automática de encoding (`utf-8-sig` → `utf-8` → `latin-1`) | **Tratado** |
| **3 layouts distintos sem indicação no nome do arquivo** | 20 `;` c/ cabeçalho, 15 `\|` s/ cabeçalho, 15 largura fixa (`103` chars) | `CNAB_0207.txt` (pipe), outros `;` ou fixo | Detector automático de layout pela estrutura das primeiras linhas | **Tratado** |
| **Linhas com colunas extras ou faltantes** | **68** linhas `\|` com 10 cols, **8** com 3 cols; **93** linhas `;` com 8 cols, **4** com 3 cols | Quebra de delimitador ou linha incompleta | Recuperação quando há delimitador no nome; linhas severamente truncadas (3 cols) descartadas em quarentena | **Recuperado ou Descartado em quarentena** |
| **Linhas de largura fixa truncadas (< 103 chars)** | Dezenas de linhas (tamanhos de 23 a 94 caracteres) | Registro cortado antes de completar os 103 chars | Descartadas para quarentena e contabilizadas no log do ETL | **Descartado e Sinalizado** |
| **Variação livre na forma de pagamento** | 12+ grafias distintas | `PIX`, `pix`, `Pix`, `Transferência PIX`, `Transf. TED`, `BOL`, `Bol.`, `boleto bancário` | Mapeamento canônico para `PIX`, `TED`, `BOLETO` | **Tratado** |
| **Centro de custo ausente** | **558 registros** | Campo vazio entre delimitadores | Fallback para `centro_custo_padrao` (Regra 2) | **Tratado (Regra 2)** |

---

### 2.3 Comprovantes Excel (`comprovantes/excel/` — 25 arquivos / 58 abas / 50.240 linhas)

| Defeito Identificado | Ocorrência Medida | Exemplos Reais | Tratamento no ETL | Ação |
| --- | --- | --- | --- | --- |
| **Abas auxiliares sem comprovantes** | **9 abas `aux`** (das 58 abas) | Abas nomeadas `aux` | Ignoradas automaticamente pelo detector de cabeçalho | **Ignorado e Sinalizado** |
| **Posição variável da linha de cabeçalho** | Linha 1 (10 abas), Linha 2 (7), Linha 3 (5), Linha 4 (10), Linha 5 (17) | Títulos/linhas em branco antes da tabela | Scanner dinâmico nas primeiras 10 linhas identificando o cabeçalho | **Tratado** |
| **3 esquemas diferentes de nomes de colunas** | 27 rótulos distintos entre arquivos/abas | `ID`/`Dt. Pagamento`/`Valor (R$)` vs `Protocolo`/`Data`/`Valor` vs `protocolo`/`data_pgto`/`vlr` | Dicionário de sinônimos mapeando todos os 27 rótulos para as 9 colunas canônicas | **Tratado** |

---

### 2.4 Comprovantes (Visão Consolidada — Resultado Real da Execução do ETL)
A execução completa do pipeline (`python -m tratamento.etl_pipeline`) processou os **175 arquivos em 11,51 segundos**, produzindo os números consolidados abaixo:

| Métrica Consolidada do ETL | XML (100 arqs) | TXT (50 arqs) | Excel (25 arqs) | Total |
| --- | ---: | ---: | ---: | ---: |
| **Registros brutos lidos** | 49.990 | 49.944 | 50.040 | **149.974** |
| **Linhas/registros descartados (quarentena)** | 311 *(prot. inválido)* | 399 *(80 truncadas + 319 prot.)* | 329 *(prot. inválido)* | **1.039** |
| **Registros válidos pré-deduplicação** | 49.679 | 49.625 | 49.711 | **149.015** |
| **Centros de custo ausentes (fallback Regra 2)** | 495 | 558 | 503 | **1.556** |
| **Datas inválidas/vazias sinalizadas** | 598 | 576 | 619 | **1.793** |
| **Valores inválidos/vazios sinalizados** | 619 | 652 | 640 | **1.911** |
| **CNPJs fora de 14 dígitos sinalizados** | 1.006 | 1.084 | 1.087 | **3.177** |
| **Tratamentos especiais aplicados** | 422 `&` corrigidos; 7 XMLs recuperados bloco a bloco | 8 arqs Latin-1; 3 layouts | 49 abas lidas; 9 abas `aux` ignoradas | — |

- **Deduplicação por protocolo:** de **149.015** registros válidos, **1.840 duplicatas** foram consolidadas em **147.175 pagamentos únicos canônicos** no SQLite, com **499 segundas vias (`via = 2`) priorizadas** sobre a 1ª via.

---

### 2.5 Pedidos (8.000 solicitações — CSV, Slack e E-mail)
- **Integridade estrutural:** **100% dos 8.000 pedidos** possuem `id_pedido` único, texto não vazio e solicitante válido presente em `centros_de_custo.xlsx`.
- **Desafios semânticos mapeados (tratados na Camada de IA):**
  - **Slack sem coluna `area`:** resolvido via join por `id_slack` na aba `solicitantes`.
  - **Datas relativas** (*"que saiu ontem"*): resolvidas com base no timestamp (`ts` / `Date` / `data_hora`).
  - **Erros de grafia em fornecedores** (*"Pama Engenharia ME"*, *"Orbitl Comunicação Ltda"*): resolvidos via *fuzzy matching* (`RapidFuzz`) contra os 1.805 fornecedores + fallback LLM.
  - **Valores aproximados** (*"cerca de R\$ 8,2 mil"*, *"uns R\$ 15,4 mil"*): tratados com tolerância controlada na busca.
  - **Pedidos incompletos ou ambíguos:** apenas fornecedor (`25/200` no treino) ou fornecedor + mês com múltiplos pagamentos (`25/200` no treino) → `pedir_informacao`.
