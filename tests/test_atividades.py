"""Rodada 35 — Tarefas · Listagem no formato de atividades (referência: Agendor).

Filtros Todas/Pendentes/Finalizadas e "Agendadas para / Criadas em / Finalizadas em" só filtram a mesma lista;
"mais urgentes primeiro"; quem criou a atividade; excluir só atividade manual pendente; exportar CSV; importar
planilha (cliente pelo CPF/CNPJ ou código, nada gravado enquanto houver erro, sem duplicar).
"""
from datetime import date

import pytest

from clientes import visitas

HOJE = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: HOJE)


@pytest.fixture()
def usuario(app):
    app.config["USUARIO_LOCAL"] = "ana@exemplo.com"


def _cliente(client, codigo, cnpj=None):
    corpo = {"codigo": codigo, "razao_social": f"Empresa {codigo}", "vendedor": "", "cep": "03167-000"}
    if cnpj:
        corpo["cnpj"] = cnpj
    r = client.post("/api/clientes", json=corpo)
    assert r.status_code == 201, r.json
    return r.json["id"]


def _tarefa(client, cid, data, **campos):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "tipo": "whatsapp", "vendedor": "Ana",
                                          **campos})
    assert r.status_code == 201, r.json
    return r.json["visita"]


def test_criada_por_e_momento_da_criacao(client, usuario):
    cid = _cliente(client, "1")
    v = _tarefa(client, cid, "2026-12-10")
    assert v["criado_por"] == "ana@exemplo.com"
    assert v["criado_br"] and len(v["criado_br"]) == 16
    assert v["pode_excluir"] is True


def test_situacao_campo_e_mais_urgentes(client):
    cid = _cliente(client, "2")
    atrasada = _tarefa(client, cid, "2026-12-01")
    hoje_cedo = _tarefa(client, cid, "2026-12-08", hora="08:00")
    futura = _tarefa(client, cid, "2026-12-20")
    feita = _tarefa(client, cid, "2026-12-05")
    assert client.put(f"/api/visitas/{feita['id']}", json={"status": "realizada"}).status_code == 200

    lista = client.get("/api/visitas?pagina=1&ordem=urgentes").json["visitas"]
    assert [v["id"] for v in lista] == [atrasada["id"], hoje_cedo["id"], futura["id"], feita["id"]]

    pend = client.get("/api/visitas?pagina=1&status=agendada").json
    assert pend["total"] == 3 and all(v["status"] == "agendada" for v in pend["visitas"])
    fin = client.get("/api/visitas?pagina=1&status=realizada").json
    assert [v["id"] for v in fin["visitas"]] == [feita["id"]]

    # período pela data de finalização (hoje) e pela data de criação
    r = client.get("/api/visitas?pagina=1&campo=realizada&de=2026-12-08&ate=2026-12-08").json
    assert [v["id"] for v in r["visitas"]] == [feita["id"]]
    assert client.get("/api/visitas?pagina=1&campo=criado&de=2000-01-01&ate=2100-12-31").json["total"] == 4
    assert client.get("/api/visitas?pagina=1&campo=criado&de=2000-01-01&ate=2000-12-31").json["total"] == 0


def test_excluir_so_atividade_manual_pendente(client, consulta):
    cid = _cliente(client, "3")
    a = _tarefa(client, cid, "2026-12-10")
    b = _tarefa(client, cid, "2026-12-05")
    client.put(f"/api/visitas/{b['id']}", json={"status": "realizada"})
    r = client.delete(f"/api/visitas/{b['id']}")
    assert r.status_code == 409 and "histórico" in r.json["erro"]
    assert client.delete(f"/api/visitas/{a['id']}").status_code == 200
    assert consulta("SELECT id FROM visitas WHERE id = %s", (a["id"],)) == []
    assert client.delete("/api/visitas/999999").status_code == 404
    consulta("UPDATE visitas SET origem = 'automatica', competencia = '2026-12' WHERE id = %s", (b["id"],))
    c = _tarefa(client, cid, "2026-12-11")
    consulta("UPDATE visitas SET origem = 'automatica', competencia = '2027-01' WHERE id = %s", (c["id"],))
    r = client.delete(f"/api/visitas/{c['id']}")
    assert r.status_code == 409 and "Cancelada" in r.json["erro"]


def test_exportar_csv_com_filtros(client, usuario):
    cid = _cliente(client, "4")
    _tarefa(client, cid, "2026-12-10", observacoes="Levar proposta")
    _tarefa(client, cid, "2026-12-11", tipo="presencial")
    r = client.get("/api/visitas/exportar.csv?tipo=whatsapp")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    texto = r.get_data(as_text=True)
    linhas = [ln for ln in texto.lstrip("﻿").splitlines() if ln]
    assert linhas[0].startswith("Código;Cliente;Tipo;Data")
    assert len(linhas) == 2 and "Levar proposta" in linhas[1] and "ana@exemplo.com" in linhas[1]


def _linhas(*dados, cabecalho=("CPF/CNPJ", "Código", "Data", "Hora", "Tipo", "Responsável", "Observações")):
    return [[1, list(cabecalho)]] + [[i + 2, list(d)] for i, d in enumerate(dados)]


def test_importar_confere_antes_e_grava_sem_duplicar(client, consulta, usuario):
    c1 = _cliente(client, "500", cnpj="11.222.333/0001-81")
    c2 = _cliente(client, "501")
    linhas = _linhas(["11222333000181", "", "20/12/2026", "10:00", "Visita presencial", "Ana", "Apresentação"],
                     ["", "501", {"$d": "2026-12-21T00:00:00"}, "", "WhatsApp", "", ""],
                     ["", "501", "2026-12-21", "", "whatsapp", "", ""])          # repetida na própria planilha
    r = client.post("/api/visitas/importar", json={"linhas": linhas})
    assert r.status_code == 200, r.json
    d = r.json
    assert d["linhas"] == 3 and d["validas"] == 2 and d["repetidas"] == [4] and d["total_erros"] == 0
    assert consulta("SELECT count(*) AS n FROM visitas WHERE origem = 'manual'")[0]["n"] == 0   # só conferiu

    r = client.post("/api/visitas/importar", json={"linhas": linhas, "confirmar": True})
    assert r.status_code == 200 and r.json["criadas"] == 2
    rows = consulta("SELECT cliente_id, data, hora, tipo, vendedor, criado_por, status FROM visitas "
                    "WHERE origem = 'manual' ORDER BY data")
    assert [(x["cliente_id"], x["data"], x["hora"], x["tipo"]) for x in rows] == [
        (c1, "2026-12-20", "10:00", "presencial"), (c2, "2026-12-21", None, "whatsapp")]
    assert all(x["criado_por"] == "ana@exemplo.com" and x["status"] == "agendada" for x in rows)

    again = client.post("/api/visitas/importar", json={"linhas": linhas}).json   # já cadastradas: nada novo
    assert again["validas"] == 0 and again["repetidas"] == [2, 3, 4]


def test_importar_com_erro_nao_grava_nada(client, consulta):
    _cliente(client, "600")
    linhas = _linhas(["", "600", "20/12/2026", "", "", "", ""],
                     ["", "999", "20/12/2026", "", "", "", ""],                 # cliente inexistente
                     ["", "600", "31/02/2026", "", "Reunião", "", ""])           # data e tipo inválidos
    d = client.post("/api/visitas/importar", json={"linhas": linhas}).json
    assert d["validas"] == 1 and d["total_erros"] == 2
    assert "cliente não encontrado (999)" in d["erros"][0]["mensagem"]
    assert "tipo" in d["erros"][1]["mensagem"] and "data" in d["erros"][1]["mensagem"]
    r = client.post("/api/visitas/importar", json={"linhas": linhas, "confirmar": True})
    assert r.status_code == 400
    assert consulta("SELECT count(*) AS n FROM visitas")[0]["n"] == 0


def test_importar_exige_colunas(client):
    r = client.post("/api/visitas/importar", json={"linhas": [[1, ["Nome", "Telefone"]], [2, ["x", "y"]]]})
    assert r.status_code == 400 and "CPF/CNPJ ou Código" in r.json["erro"] and "Data" in r.json["erro"]
