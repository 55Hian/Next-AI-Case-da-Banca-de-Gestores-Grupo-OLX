"""Testes automatizados das 6 regras de política e dos endpoints FastAPI."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app import criar_app
from controller.demo_ui import pagina_demonstracao
from controller.pedidos_controller import health, processar_pedido_unitario
from controller.schemas import PedidoRequest
from services.agente_service import AgenteService
from skills.redator_resposta import mascarar_dados_bancarios


def _criar_db_teste(tmp_path: Path) -> str:
    db_path = str(tmp_path / "teste.sqlite")
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE comprovantes (
            protocolo TEXT PRIMARY KEY, data TEXT, valor REAL, favorecido TEXT,
            favorecido_norm TEXT, cnpj TEXT, centro_custo TEXT, forma TEXT,
            conta_destino TEXT, via INTEGER, arquivo TEXT, origem TEXT
        );
        CREATE TABLE centros_de_custo (codigo TEXT PRIMARY KEY, descricao TEXT, area_dona TEXT, restrito TEXT);
        CREATE TABLE fornecedores (razao_social TEXT, razao_norm TEXT, cnpj TEXT, centro_custo_padrao TEXT);
        CREATE TABLE solicitantes (nome TEXT, email TEXT, area TEXT, id_slack TEXT);

        INSERT INTO centros_de_custo VALUES ('CC-MKT-01', 'Marketing', 'Marketing', 'não');
        INSERT INTO centros_de_custo VALUES ('CC-RH-02', 'Folha', 'RH', 'sim');

        INSERT INTO fornecedores VALUES ('Agência Lumen Criativa Ltda', 'agencia lumen criativa ltda', '99100200000100', 'CC-MKT-01');
        INSERT INTO solicitantes VALUES ('Camila Rocha', 'camila@example.com', 'Marketing', 'U001');
        INSERT INTO solicitantes VALUES ('Renata Costa', 'renata@example.com', 'RH', 'U002');
        INSERT INTO solicitantes VALUES ('Carlos Fin', 'carlos@example.com', 'Finanças', 'U003');

        INSERT INTO comprovantes VALUES ('PAG-2026-000100', '2026-05-10', 1500.00, 'Agência Lumen Criativa Ltda', 'agencia lumen criativa ltda', '99100200000100', NULL, 'PIX', '001/1234/56789-0', 2, 'via2.xlsx', 'excel');
        INSERT INTO comprovantes VALUES ('PAG-2026-000101', '2026-05-20', 2500.00, 'Agência Lumen Criativa Ltda', 'agencia lumen criativa ltda', '99100200000100', 'CC-MKT-01', 'BOLETO', 'BOL:123456789012345678901234567890', 1, 'bol.xml', 'xml');
        INSERT INTO comprovantes VALUES ('PAG-2026-000200', '2026-10-05', 1500000.00, 'Folha de pagamento - Colaboradores', 'folha de pagamento - colaboradores', '99999999000100', 'CC-RH-02', 'TED', '341/0001/11111-2', 1, 'folha.txt', 'txt');
        """
    )
    conn.commit()
    conn.close()
    return db_path


def test_mascaramento_regra_4() -> None:
    assert mascarar_dados_bancarios("001/1234/56789-0", "PIX") == "final 7890"
    assert mascarar_dados_bancarios("BOL:12345678901234567890", "BOLETO") is None


def test_api_todas_as_regras(tmp_path: Path) -> None:
    db_path = _criar_db_teste(tmp_path)
    app = criar_app(db_path=db_path)
    rotas = set(app.openapi()["paths"].keys())
    assert "/v1/pedidos" in rotas
    assert "/v1/pedidos/lote-csv" in rotas
    assert "/" in rotas
    assert health() == {"status": "ok"}
    assert pagina_demonstracao().status_code == 200

    agente = AgenteService(db_path)

    # 1. Envio autorizado com fallback de CC + 2ª via + conta mascarada
    d_ok = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-1",
            canal="slack",
            id_slack="U001",
            texto="Preciso do comprovante da Agência Lumen Criativa Ltda de 10/05 no valor de R$ 1.500,00.",
        ),
        agente=agente,
    )
    assert d_ok.acao == "enviar"
    assert d_ok.protocolo == "PAG-2026-000100"
    assert d_ok.arquivo == "via2.xlsx"
    assert "56789-0" not in d_ok.resposta_rascunho
    assert "final 7890" in d_ok.resposta_rascunho

    # 2. Boleto: nunca expõe código de barras
    d_bol = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-2",
            canal="email",
            email="camila@example.com",
            texto="Comprovante da Agência Lumen Criativa Ltda de 20/05 valor 2.500,00",
        ),
        agente=agente,
    )
    assert d_bol.acao == "enviar"
    assert "1234567890" not in d_bol.resposta_rascunho

    # 3. Regra 6: só cita fornecedor com múltiplos pagamentos -> pedir_informacao
    d_ask = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-3",
            canal="csv",
            email="camila@example.com",
            texto="Qual o comprovante da Agência Lumen Criativa Ltda?",
        ),
        agente=agente,
    )
    assert d_ask.acao == "pedir_informacao"

    # 4. Regra 1: Folha CC-RH-02 para Marketing -> escalar; para Finanças -> enviar
    d_folha_mkt = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-4",
            canal="slack",
            id_slack="U001",
            texto="Preciso do comprovante da folha de outubro de 1.500.000,00.",
        ),
        agente=agente,
    )
    assert d_folha_mkt.acao == "escalar"
    assert d_folha_mkt.protocolo == "PAG-2026-000200"

    d_folha_fin = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-5",
            canal="slack",
            id_slack="U003",
            texto="Preciso do comprovante da folha de outubro de 1.500.000,00.",
        ),
        agente=agente,
    )
    assert d_folha_fin.acao == "enviar"

    # 5. Regra 5: Fornecedor inexistente -> escalar
    d_none = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-6",
            canal="csv",
            email="camila@example.com",
            texto="Comprovante da Empresa Fantasma S.A. de outubro.",
        ),
        agente=agente,
    )
    assert d_none.acao == "escalar"
    assert d_none.protocolo == ""

    # 6. Regra 5 (regressão): Folha com valor inteiro divergente ("R$ 43.") -> escalar, nunca enviar
    d_val_errado = processar_pedido_unitario(
        PedidoRequest(
            id_pedido="T-7",
            canal="demo",
            email="renata@example.com",
            texto="Oi, preciso do comprovante do pagamento da folha de outubro, no valor de R$ 43.",
        ),
        agente=agente,
    )
    assert d_val_errado.acao == "escalar"
    assert d_val_errado.protocolo == ""
