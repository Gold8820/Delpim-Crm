"""Rodada 23 — Início (painel), relatórios e abertura sob demanda.

Os números do painel e dos relatórios vêm das mesmas regras do resto do sistema: a curva é a do mês de referência,
os filtros são os da lista de clientes (o total de uma linha do relatório é o total da lista aberta a partir dela)
e Região 1 e Região 2 ficam em agrupamentos separados.
"""
from datetime import date

import pytest

from clientes import visitas

HOJE = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: HOJE)


def _cliente(client, codigo, valor=None, vendedor="Ana", cep="03167-000"):
    corpo = {"codigo": codigo, "razao_social": f"Empresa {codigo}", "vendedor": vendedor, "cep": cep}
    if valor is not None:
        corpo.update(valor=str(valor), mes="2026-11")
    r = client.post("/api/clientes", json=corpo)
    assert r.status_code == 201, r.json
    return r.json["id"]


def _visita(client, cid, data, tipo="presencial", status="agendada"):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "tipo": tipo, "status": status,
                                          "vendedor": "Ana"})
    assert r.status_code == 201, r.json
    return r.json["visita"]["id"]


def test_painel_indicadores(client):
    a = _cliente(client, "1", 1500)            # A+
    b = _cliente(client, "2", 500)             # A
    _cliente(client, "3", 50)                  # C
    _cliente(client, "4")                      # sem valor
    _visita(client, a, "2026-12-08")                     # visita de hoje
    _visita(client, b, "2026-12-08", tipo="whatsapp")    # tarefa de hoje (não é visita)
    _visita(client, b, "2026-12-01")                     # visita atrasada
    _visita(client, a, "2026-12-20", tipo="homio")       # pendente futura
    d = client.get("/api/painel").json
    assert d["total_clientes"] == 4
    assert d["por_curva"] == {"A+": 1, "A": 1, "B": 0, "C": 1} and d["sem_valor"] == 1
    assert d["visitas_hoje"] == 1 and d["tarefas_hoje"] == 2
    # pendentes incluem as tarefas automáticas geradas pela tabela de frequência (cadastrar visita sincroniza)
    futuras = client.get("/api/visitas?status=agendada&de=2026-12-08").json["visitas"]
    assert d["tarefas_pendentes"] == len(futuras) >= 3
    assert d["visitas_atrasadas"] == 1 and d["tarefas_atrasadas"] == 1
    assert {v["cliente_id"] for v in d["agenda_hoje"]} == {a, b}
    assert len(d["atividades"]) == 4           # tarefas cadastradas à mão aparecem nas atividades


def test_atividades_nao_listam_tarefas_automaticas(client):
    _cliente(client, "1", 1500)                # A+ na Zona Leste: gera visitas mensais
    assert client.post("/api/visitas/sincronizar").status_code == 200
    assert client.get("/api/visitas?status=agendada").json["visitas"]
    assert client.get("/api/painel").json["atividades"] == []


def test_relatorios_batem_com_a_lista_de_clientes(client):
    _cliente(client, "1", 1500, vendedor="Ana")
    _cliente(client, "2", 500, vendedor="Ana")
    _cliente(client, "3", 200, vendedor="Bia", cep="01310-100")    # Centro
    _cliente(client, "4", vendedor="Bia")
    d = client.get("/api/relatorios?mes=2026-11").json
    assert d["total_clientes"] == 4
    assert {c: d["por_curva"][c]["clientes"] for c in ("A+", "A", "B", "C", "sem")} == \
        {"A+": 1, "A": 1, "B": 1, "C": 0, "sem": 1}
    assert d["por_curva"]["A+"]["valor_centavos"] == 150000
    vend = {v["chave"]: v for v in d["por_vendedor"]}
    assert vend["Ana"]["clientes"] == 2 and vend["Ana"]["valor_centavos"] == 200000
    # mesma contagem que a lista de clientes com o mesmo filtro
    for v in ("Ana", "Bia"):
        assert client.get(f"/api/clientes?mes=2026-11&vendedor={v}").json["total"] == vend[v]["clientes"]
    r1 = {r["chave"]: r["clientes"] for r in d["por_regiao1"]}
    for zona, n in r1.items():
        if zona:
            assert client.get(f"/api/clientes?mes=2026-11&regiao1={zona}").json["total"] == n
    # Região 1 e Região 2 em agrupamentos separados (os nomes de uma não aparecem na outra)
    assert not ({k for k in r1 if k} & {r["chave"] for r in d["por_regiao2"] if r["chave"]})
    filtrado = client.get("/api/relatorios?mes=2026-11&vendedor=Bia").json
    assert filtrado["total_clientes"] == 2
    assert [e["mes"] for e in d["evolucao"]] == ["2026-11"] and d["evolucao"][0]["valor_centavos"] == 220000


def test_relatorios_visitas_e_sem_acompanhamento(client):
    a = _cliente(client, "1", 1500)
    b = _cliente(client, "2", 500)
    _visita(client, a, "2026-12-02", status="realizada")       # atualiza a última visita de A
    _visita(client, b, "2026-12-15")
    d = client.get("/api/relatorios?dias=30").json
    dez = next(m for m in d["visitas_por_mes"] if m["mes"] == "2026-12")
    assert dez["realizadas"] == 1 and dez["presenciais"] == 1 and dez["pendentes"] == 1
    assert len(d["visitas_por_mes"]) == 6
    sem = d["sem_acompanhamento"]
    assert sem["total"] == 1 and [c["id"] for c in sem["clientes"]] == [b]


def test_inicio_sob_demanda(client):
    _cliente(client, "1", 1500)
    so_meta = client.get("/api/inicio?incluir=").json
    assert set(so_meta) == {"sessao", "meta"}
    com_painel = client.get("/api/inicio?incluir=painel").json
    assert set(com_painel) == {"sessao", "meta", "painel"}
    assert com_painel["painel"] == client.get("/api/painel").json
    so_lista = client.get("/api/inicio?meta=0&incluir=clientes").json
    assert set(so_lista) == {"diagnostico", "clientes"}


def test_lista_sem_campos_extras_mas_ficha_com(client):
    cid = _cliente(client, "1", 1500)
    item = client.get("/api/clientes").json["clientes"][0]
    assert "dados_extras" not in item and item["id"] == cid
    assert "dados_extras" in client.get(f"/api/clientes/{cid}").json


def test_painel_conta_contratos_e_nao_clientes(client, consulta):
    """'Contratos na carteira' conta cada contrato (um cliente com vários conta várias vezes) e acompanha
    inclusões e exclusões; cliente sem contrato não entra."""
    a = _cliente(client, "1", 1500)
    b = _cliente(client, "2", 500)
    _cliente(client, "3")                                # sem contrato
    assert client.get("/api/painel").json["total_contratos"] == 0
    for cid, numero in ((a, "C-1"), (a, "C-2"), (b, "C-3")):
        consulta("INSERT INTO contratos (cliente_id, numero, situacao, criado_em, atualizado_em) "
                 "VALUES (%s, %s, 'Cancelado', 'x', 'x')", (cid, numero))
    d = client.get("/api/painel").json
    assert d["total_contratos"] == 3 and d["total_clientes"] == 3
    consulta("DELETE FROM contratos WHERE numero = 'C-2'")
    assert client.get("/api/painel").json["total_contratos"] == 2
