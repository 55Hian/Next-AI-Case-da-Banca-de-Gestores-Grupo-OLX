"""Interface web leve de demonstração para a Banca servida em GET / pela FastAPI."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

demo_router = APIRouter(tags=["Demonstração"])

DEMO_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agente de Comprovantes — Grupo OLX (Next AI)</title>
  <style>
    * { box-sizing: border-box; font-family: "Segoe UI", Arial, sans-serif; }
    body { margin: 0; background: #f8fafc; color: #0f172a; padding: 24px; }
    .container { max-width: 960px; margin: 0 auto; }
    header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }
    h1 { margin: 0; font-size: 22px; color: #0f172a; }
    .sub { color: #64748b; font-size: 13px; margin-top: 4px; }
    .pill-link { font-size: 12px; color: #2563eb; text-decoration: none; border: 1px solid #cbd5e1; padding: 6px 12px; border-radius: 6px; background: #fff; }
    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; margin-bottom: 18px; box-shadow: 0 1px 2px rgba(0,0,0,0.03); }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px; }
    @media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
    label { display: block; font-size: 12px; font-weight: 600; color: #475569; margin-bottom: 4px; }
    select, input, textarea { width: 100%; padding: 9px 11px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 14px; }
    textarea { min-height: 90px; resize: vertical; }
    .presets { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
    .btn-preset { background: #f1f5f9; border: 1px solid #cbd5e1; color: #334155; padding: 6px 10px; border-radius: 6px; font-size: 12px; cursor: pointer; }
    .btn-preset:hover { background: #e2e8f0; }
    .btn-primary { background: #6d28d9; color: #fff; border: none; padding: 11px 20px; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; }
    .btn-primary:hover { background: #5b21b6; }
    .badge { display: inline-block; padding: 5px 12px; border-radius: 999px; font-size: 13px; font-weight: 700; text-transform: uppercase; }
    .b-enviar { background: #dcfce7; color: #166534; }
    .b-pedir { background: #fef3c7; color: #92400e; }
    .b-escalar { background: #fee2e2; color: #991b1b; }
    .draft { background: #f8fafc; border-left: 4px solid #6d28d9; padding: 14px; border-radius: 6px; white-space: pre-line; font-size: 14px; line-height: 1.5; margin: 12px 0; }
    .meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin-top: 12px; }
    .meta-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; font-size: 12.5px; }
    .meta-k { color: #64748b; font-size: 11px; text-transform: uppercase; font-weight: 600; }
    .meta-v { color: #0f172a; font-weight: 600; margin-top: 2px; word-break: break-word; }
    .hidden { display: none; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Agente de Comprovantes de Pagamento</h1>
        <div class="sub">Demonstração interativa — Serviço FastAPI + Agente Híbrido + Motor de Política (6 Regras)</div>
      </div>
      <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
        <span id="llm-status" class="pill-link" style="color:#475569;">Verificando LLM...</span>
        <a href="/docs" class="pill-link" target="_blank">Abrir Swagger API (/docs)</a>
      </div>
    </header>

    <div class="card">
      <div class="grid">
        <div>
          <label for="solicitante">Solicitante (Área Interna)</label>
          <select id="solicitante"></select>
        </div>
        <div>
          <label for="canal">Canal de Origem</label>
          <select id="canal">
            <option value="slack">Slack</option>
            <option value="email">E-mail</option>
            <option value="teams">Microsoft Teams</option>
            <option value="csv">Planilha CSV</option>
          </select>
        </div>
      </div>

      <label for="texto">Mensagem em Linguagem Natural</label>
      <textarea id="texto" placeholder="Ex.: Oi, preciso do comprovante do pagamento de R$ 756,90 para a Vanguarda Treinamentos S.A., feito em 2026-08-14."></textarea>

      <div class="presets">
        <button class="btn-preset" onclick="usarExemplo(1)">1. Envio Autorizado</button>
        <button class="btn-preset" onclick="usarExemplo(2)">2. Pedir Informação (Ambíguo)</button>
        <button class="btn-preset" onclick="usarExemplo(3)">3. Escalar (Folha CC-RH-02)</button>
        <button class="btn-preset" onclick="usarExemplo(4)">4. Escalar (Sem Comprovante)</button>
      </div>

      <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; margin-top:8px;">
        <label style="display:inline-flex; align-items:center; gap:6px; margin:0; cursor:pointer;">
          <input id="forcar-llm" type="checkbox" style="width:auto;" />
          <span>Usar LLM em Nuvem na interpretação e redação (se configurada no <code>.env</code>)</span>
        </label>
        <button class="btn-primary" onclick="processar()">Processar Pedido</button>
      </div>
    </div>

    <div id="resultado" class="card hidden">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
        <span id="badge-acao" class="badge"></span>
        <span id="regra" style="font-size:12px; color:#64748b; font-weight:600;"></span>
      </div>

      <h3 style="margin:14px 0 6px; font-size:14px;">Resposta Rascunho ao Solicitante (≤ 5 linhas, dados protegidos)</h3>
      <div id="rascunho" class="draft"></div>

      <h3 style="margin:14px 0 6px; font-size:14px;">Auditoria &amp; Comprovante Localizado</h3>
      <div id="meta" class="meta-grid"></div>
    </div>
  </div>

  <script>
    let solicitantes = [];
    async function carregarSolicitantes() {
      const [rSol, rHealth] = await Promise.all([fetch('/v1/solicitantes'), fetch('/v1/health')]);
      solicitantes = await rSol.json();
      const health = await rHealth.json();
      const pill = document.getElementById('llm-status');
      const chk = document.getElementById('forcar-llm');
      if (health.llm_ativo) {
        pill.textContent = `LLM Ativa: ${health.llm_provider} (${health.llm_model})`;
        pill.style.background = '#dcfce7';
        pill.style.color = '#166534';
        chk.checked = true;
      } else {
        pill.textContent = 'Modo Local (configure .env para LLM)';
        pill.style.background = '#f1f5f9';
        chk.checked = false;
      }
      const sel = document.getElementById('solicitante');
      sel.innerHTML = solicitantes.map(s =>
        `<option value="${s.email}">${s.nome} — ${s.area}</option>`
      ).join('');
    }

    function selecionarPorArea(area) {
      const found = solicitantes.find(s => s.area === area);
      if (found) document.getElementById('solicitante').value = found.email;
    }

    function usarExemplo(n) {
      if (n === 1) {
        selecionarPorArea('Tech');
        document.getElementById('texto').value = 'Oi, preciso do comprovante do pagamento de R$ 5.926,66 pra Ribeiro & Macedo Tecnologia EPP?';
      } else if (n === 2) {
        selecionarPorArea('Marketing');
        document.getElementById('texto').value = 'Oi! Qual o comprovante da Litoral Telecom ME?';
      } else if (n === 3) {
        selecionarPorArea('Marketing');
        document.getElementById('texto').value = 'Oi, preciso do comprovante do pagamento da folha de outubro, no valor de R$ 1.572.281,03.';
      } else if (n === 4) {
        selecionarPorArea('Comercial');
        document.getElementById('texto').value = 'Podem enviar o comprovante do pagamento para a Sirius Comunicação? Foi em outubro.';
      }
    }

    async function processar() {
      const email = document.getElementById('solicitante').value;
      const canal = document.getElementById('canal').value;
      const texto = document.getElementById('texto').value.trim();
      if (!texto) return alert('Digite uma mensagem de pedido.');

      const forcar_llm = document.getElementById('forcar-llm').checked;
      const resp = await fetch('/v1/pedidos', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id_pedido: 'DEMO-WEB', canal, email, data_hora: '2026-11-25 14:00', texto, forcar_llm })
      });
      const data = await resp.json();

      document.getElementById('resultado').classList.remove('hidden');
      const badge = document.getElementById('badge-acao');
      badge.textContent = data.acao.replace('_', ' ');
      badge.className = 'badge ' + (data.acao === 'enviar' ? 'b-enviar' : data.acao === 'pedir_informacao' ? 'b-pedir' : 'b-escalar');
      document.getElementById('regra').textContent = data.regra_aplicada;
      document.getElementById('rascunho').textContent = data.resposta_rascunho;

      const campos = [
        ['Motor Utilizado', data.usou_llm ? `LLM em Nuvem (${data.llm_modelo})` : '1ª Linha Local (NLP + RapidFuzz • R$ 0,00)'],
        ['Protocolo', data.protocolo || '—'],
        ['Arquivo Origem', data.arquivo || '—'],
        ['Solicitante / Área', `${data.solicitante_nome} (${data.solicitante_area})`],
        ['Fornecedor Resolvido', data.fornecedor_resolvido || '—'],
        ['Centro de Custo / Área Dona', data.centro_custo ? `${data.centro_custo} (${data.area_dona || '?'})` : '—'],
        ['Justificativa', data.justificativa]
      ];
      if (data.comprovante_resumo) {
        campos.push(['Conta Mascarada (Regra 4)', data.comprovante_resumo.conta_mascarada || 'Omitida (Boleto / sem conta)']);
        campos.push(['Via do Comprovante', `${data.comprovante_resumo.via}ª via`]);
      }
      document.getElementById('meta').innerHTML = campos.map(([k, v]) =>
        `<div class="meta-box"><div class="meta-k">${k}</div><div class="meta-v">${v}</div></div>`
      ).join('');
    }
    carregarSolicitantes();
  </script>
</body>
</html>
"""


@demo_router.get("/", response_class=HTMLResponse)
def pagina_demonstracao() -> HTMLResponse:
    return HTMLResponse(content=DEMO_HTML)
