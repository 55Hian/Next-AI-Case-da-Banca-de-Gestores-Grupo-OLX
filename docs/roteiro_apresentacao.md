# Roteiro da Apresentação — Banca de Gestores (Grupo OLX)

> **Formato:** Até 10 slides | **Tempo:** 15 min apresentação + 10 min Q&A
> **Público:** Time financeiro e liderança (não técnico) — foco em **problema, resultados e impacto de negócio**.
> **Status:** Esqueleto vivo alimentado conforme os entregáveis evoluem.

---

## Estrutura Sugerida (9 a 10 Slides — 6 Passos do Roteiro)

| Slide | Passo do Roteiro | Objetivo de Negócio | Status / Fonte |
| --- | --- | --- | --- |
| **1** | Capa | Título, objetivo do agente e resumo executivo em 1 frase. | A finalizar |
| **2** | 1. O problema atual e o custo de não resolver | Fluxo **AS-IS** (100% manual): 8.000 pedidos em 3 canais + 175 arquivos sem padrão + riscos de compliance (Folha `CC-RH-02`, área incorreta, vazamento bancário). | **Base pronta** ([decisoes_arquitetura.md](file:///c:/Users/hiand/Downloads/Case%20Grupo%20OLX/entregaveis/decisoes_arquitetura.md) + `imagens/fluxo_as_is.svg`) |
| **3** | 2. O processo proposto e atuação humana | Fluxo **TO-BE** simplificado: automação ponta a ponta + **Human-in-the-Loop** apenas nas exceções críticas (sem comprovante, área restrita, folha). | **Base pronta** ([decisoes_arquitetura.md](file:///c:/Users/hiand/Downloads/Case%20Grupo%20OLX/entregaveis/decisoes_arquitetura.md) + `imagens/fluxo_to_be.svg`) |
| **4** | 3. Arquitetura visual simples | Desenho limpo em camadas (Canais → Serviço API → Agente IA + Base Limpa → Guardrails de Política → Financeiro HITL), explicando **por que regras críticas não ficam na mão da IA**. | **Base pronta** ([decisoes_arquitetura.md](file:///c:/Users/hiand/Downloads/Case%20Grupo%20OLX/entregaveis/decisoes_arquitetura.md)) |
| **5** | 3b. Saneamento da Base (Qualidade de Dados) | 175 arquivos (149.974 reg.) limpos em 11,5s → 147.175 pagamentos únicos; 7 XMLs malformados recuperados, 422 `&` corrigidos, 8 TXTs Latin-1, 9 abas `aux` ignoradas, 499 2ªs vias priorizadas. | **Pronto** ([relatorio_qualidade_dados.md](file:///c:/Users/hiand/Downloads/Case%20Grupo%20OLX/entregaveis/relatorio_qualidade_dados.md)) |
| **6** | 4. Resultados medidos (Treino — 200 casos) | **100% de acurácia** em `acao` (200/200), `arquivo` (200/200) e `protocolo` (`enviar`/`escalar`), com **0 erros graves de compliance** e **0 violações da Regra 4**. | **Pronto** (`metricas_execucao.json`) |
| **7** | 4b. Resultados na Base Completa (7.800 pedidos) | **3.894 `enviar` (49,9%)**, **1.942 `pedir_informacao` (24,9%)** e **1.964 `escalar` (25,2%)** processados em 36,7s — 74,8% resolvidos sem intervenção manual. | **Pronto** (`resultados/predicoes.csv`) |
| **8** | 5. Impacto estimado (Horas economizadas e ROI) | Economia de **~600 horas/mês** (~3,7 FTEs; premissa: 5 min manual vs. 0 min auto / 2 min triado) com custo projetado em produção de **~R\$ 121/mês** (R\$ 0,00 no exercício). | **Pronto** ([estimativa_custo.md](file:///c:/Users/hiand/Downloads/Case%20Grupo%20OLX/entregaveis/estimativa_custo.md)) |
| **9** | 6. Riscos mapeados e mitigação | Riscos reais (novos layouts bancários, erros de digitação extremos, mudança de política/alçada, governança LGPD) e como cada um é mitigado. | A consolidar |
| **10** | 6b. Próximos passos para Produção | Roadmap prático (piloto assistido / shadow mode → integração Slack/E-mail real via FastAPI → monitoramento contínuo e alertas de qualidade). | A consolidar |
