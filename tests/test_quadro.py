"""Rodada 24 — Quadro (Kanban) de tarefas: colunas personalizáveis, mover entre colunas e histórico.

O tipo da coluna define o status gravado (aberta -> agendada, concluida -> realizada...), então as regras de antes
continuam valendo: tarefa realizada não volta, data futura não conclui, só presencial atualiza a última visita.
"""
from datetime import date

import pytest

from clientes import visitas

HOJE = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: HOJE)


def _cliente(client, codigo="1", cep="01310-100"):      # Centro: sem regra automática (só tarefas manuais)
    r = client.post("/api/clientes", json={"codigo": codigo, "razao_social": f"Empresa {codigo}", "cep": cep,
                                           "vendedor": "Ana"})
    assert r.status_code == 201, r.json
    return r.json["id"]


def _tarefa(client, cid, data="2026-12-05", tipo="presencial", **extra):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "tipo": tipo, "vendedor": "Ana", **extra})
    assert r.status_code == 201, r.json
    return r.json["visita"]


def _colunas(client):
    return {c["id"]: c for c in client.get("/api/configuracoes/quadro").json["colunas"]}


def _quadro(client, qs=""):
    return {c["id"]: c for c in client.get(f"/api/visitas/quadro?{qs}").json["colunas"]}


def test_colunas_padrao_e_tarefa_nova_na_entrada(client):
    cols = _colunas(client)
    assert list(cols) == ["pendente", "em_andamento", "em_tratamento", "realizada", "nao_realizada", "cancelada"]
    v = _tarefa(client, _cliente(client))
    assert v["etapa_id"] == "pendente" and v["etapa_nome"] == "Pendente"
    q = _quadro(client)
    assert q["pendente"]["total"] == 1 and [x["id"] for x in q["pendente"]["visitas"]] == [v["id"]]


def test_mover_grava_status_etapa_e_historico(client):
    cid = _cliente(client)
    v = _tarefa(client, cid)
    r = client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "em_andamento"})
    assert r.status_code == 200, r.json
    assert r.json["visita"]["etapa_id"] == "em_andamento" and r.json["visita"]["status"] == "agendada"
    r = client.post(f"/api/visitas/{v['id']}/mover?resumo=1", json={"etapa": "realizada"})
    assert r.json["visita"]["status"] == "realizada" and r.json["visita"]["realizada_em"] == "2026-12-08"  # dia real
    assert r.json["visita"]["data"] == "2026-12-05"                          # agendada continua
    assert r.json["cliente"]["ultima_visita_realizada"] == "2026-12-08"     # presencial concluída atualiza
    h = client.get(f"/api/visitas/{v['id']}/historico").json["historico"]
    assert [(x["etapa_anterior"], x["etapa_nova"]) for x in h] == [("Em andamento", "Realizada"), ("Pendente", "Em andamento")]
    assert h[0]["status_anterior"] == "agendada" and h[0]["status_novo"] == "realizada" and h[0]["alterado_em"]
    # a lista e o quadro mostram a mesma coisa (uma tarefa só, sem duplicar)
    lista = client.get("/api/visitas?status=realizada").json["visitas"]
    assert [x["id"] for x in lista] == [v["id"]] and lista[0]["etapa_nome"] == "Realizada"
    q = _quadro(client)
    assert sum(c["total"] for c in q.values()) == 1 and q["realizada"]["total"] == 1


def test_reabrir_realizada_pelo_quadro_e_futura_conclui_com_data_real(client):
    cid = _cliente(client)
    antiga = _tarefa(client, cid, data="2026-12-01", status="realizada")     # visita já feita, registrada depois
    v = _tarefa(client, cid)
    r = client.post(f"/api/visitas/{v['id']}/mover?resumo=1", json={"etapa": "realizada"})
    assert r.json["cliente"]["ultima_visita_realizada"] == "2026-12-08"
    # qualquer coluna para qualquer coluna: reabrir tira a data da realização e recalcula a última visita
    r = client.post(f"/api/visitas/{v['id']}/mover?resumo=1", json={"etapa": "em_tratamento"})
    assert r.status_code == 200, r.json
    assert r.json["visita"]["status"] == "agendada" and r.json["visita"]["realizada_em"] is None
    assert r.json["visita"]["etapa_id"] == "em_tratamento"
    assert r.json["cliente"]["ultima_visita_realizada"] == "2026-12-01"          # a outra visita realizada
    h = client.get(f"/api/visitas/{v['id']}/historico").json["historico"]
    assert (h[0]["etapa_anterior"], h[0]["etapa_nova"], h[0]["status_anterior"]) == ("Realizada", "Em tratamento", "realizada")
    r = client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "cancelada"})
    assert r.json["visita"]["status"] == "cancelada"
    # fora do quadro a tarefa realizada continua travada (só observações)
    assert client.put(f"/api/visitas/{antiga['id']}", json={"status": "agendada"}).status_code == 409
    # tarefa futura pode ser concluída antes: vale o dia real, a data agendada fica
    futura = _tarefa(client, cid, data="2026-12-20", hora="14:00", tipo="whatsapp")
    r = client.post(f"/api/visitas/{futura['id']}/mover?resumo=1", json={"etapa": "realizada"})
    assert r.status_code == 200, r.json
    f = r.json["visita"]
    assert (f["status"], f["data"], f["hora"], f["realizada_em"]) == ("realizada", "2026-12-20", "14:00", "2026-12-08")
    assert f["finalizada_em"].startswith("2026-12-08T") and f["finalizada_em"].endswith("-03:00")


def test_coluna_inexistente_nao_grava(client):
    v = _tarefa(client, _cliente(client))
    r = client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "nao_existe"})
    assert r.status_code == 409
    assert next(x for x in client.get("/api/visitas").json["visitas"] if x["id"] == v["id"])["etapa_id"] == "pendente"


def test_finalizar_pela_lista_vai_para_a_coluna_de_entrada_concluida(client):
    v = _tarefa(client, _cliente(client))
    client.post(f"/api/visitas/{v['id']}/mover?resumo=1", json={"etapa": "em_tratamento"})
    r = client.put(f"/api/visitas/{v['id']}", json={"status": "realizada"})
    assert r.json["visita"]["etapa_id"] == "realizada"
    h = client.get(f"/api/visitas/{v['id']}/historico").json["historico"]
    assert h[0]["etapa_anterior"] == "Em tratamento" and h[0]["etapa_nova"] == "Realizada"


def test_editar_so_observacao_nao_muda_etapa_nem_historico(client):
    v = _tarefa(client, _cliente(client))
    client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "em_andamento"})
    r = client.put(f"/api/visitas/{v['id']}", json={"observacoes": "ligar antes"})
    assert r.json["visita"]["etapa_id"] == "em_andamento"
    assert len(client.get(f"/api/visitas/{v['id']}/historico").json["historico"]) == 1


def test_renomear_reordenar_e_criar_coluna(client):
    v = _tarefa(client, _cliente(client))
    client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "em_andamento"})
    cols = list(_colunas(client).values())
    cols[1]["nome"] = "Em tratamento comercial"
    cols[0], cols[1] = cols[1], cols[0]                       # reordena
    cols.append({"nome": "Aguardando cliente", "tipo": "aberta", "cor": "roxo"})
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols})
    assert r.status_code == 200, r.json
    novas = r.json["colunas"]
    assert [c["nome"] for c in novas][:2] == ["Em tratamento comercial", "Pendente"]
    assert novas[-1]["id"] == "aguardando_cliente" and novas[-1]["cor"] == "roxo"
    # a tarefa continua na mesma coluna (id estável), agora com o nome novo; a entrada continua "Pendente"
    atual = next(x for x in client.get("/api/visitas").json["visitas"] if x["id"] == v["id"])
    assert atual["etapa_id"] == "em_andamento" and atual["etapa_nome"] == "Em tratamento comercial"
    nova = _tarefa(client, _cliente(client, "2"))
    assert nova["etapa_id"] == "pendente"


def test_validacoes_das_colunas(client):
    cols = list(_colunas(client).values())
    r = client.put("/api/configuracoes/quadro", json={"colunas": [c for c in cols if c["tipo"] != "concluida"]})
    assert r.status_code == 400 and "Concluída" in r.json["campos"]["colunas"]
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols + [{"nome": "pendente", "tipo": "aberta"}]})
    assert r.status_code == 400 and f"coluna.{len(cols)}" in r.json["campos"]
    mudado = [dict(c) for c in cols]
    mudado[1]["tipo"] = "concluida"                          # mudar o tipo de uma coluna existente não é permitido
    assert client.put("/api/configuracoes/quadro", json={"colunas": mudado}).status_code == 400


def test_excluir_coluna_com_tarefas_pede_destino_e_move(client):
    cid = _cliente(client)
    a = _tarefa(client, cid)
    b = _tarefa(client, cid, data="2026-12-06", tipo="whatsapp")
    client.post(f"/api/visitas/{a['id']}/mover", json={"etapa": "em_andamento"})
    client.post(f"/api/visitas/{b['id']}/mover", json={"etapa": "em_andamento"})
    cols = [c for c in _colunas(client).values() if c["id"] != "em_andamento"]
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols})
    assert r.status_code == 409
    pend = r.json["campos"]["destinos"]
    assert pend[0]["id"] == "em_andamento" and pend[0]["total"] == 2
    assert {o["id"] for o in pend[0]["opcoes"]} == {"pendente", "em_tratamento"}     # só colunas do mesmo tipo
    assert "em_andamento" in _colunas(client)                                      # nada mudou
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols, "destinos": {"em_andamento": "realizada"}})
    assert r.status_code == 409                                                    # destino de outro tipo: recusado
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols, "destinos": {"em_andamento": "em_tratamento"}})
    assert r.status_code == 200, r.json
    q = _quadro(client)
    assert q["em_tratamento"]["total"] == 2 and "em_andamento" not in q
    assert all(x["status"] == "agendada" for x in q["em_tratamento"]["visitas"])
    h = client.get(f"/api/visitas/{a['id']}/historico").json["historico"]
    assert h[0]["etapa_anterior"] == "Em andamento" and h[0]["etapa_nova"] == "Em tratamento"


def test_excluir_coluna_de_entrada_move_as_tarefas_sem_etapa(client):
    v = _tarefa(client, _cliente(client))                      # sem etapa gravada: aparece em "Pendente"
    cols = [c for c in _colunas(client).values() if c["id"] != "pendente"]
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols})
    assert r.status_code == 409 and r.json["campos"]["destinos"][0]["total"] == 1
    r = client.put("/api/configuracoes/quadro", json={"colunas": cols, "destinos": {"pendente": "em_tratamento"}})
    assert r.status_code == 200
    assert next(x for x in client.get("/api/visitas").json["visitas"] if x["id"] == v["id"])["etapa_id"] == "em_tratamento"


def test_tarefa_automatica_movida_nao_e_retirada_pela_geracao(client):
    cid = _cliente(client, "9", cep="03167-000")               # Zona Leste
    client.put(f"/api/clientes/{cid}", json={"codigo": "9", "razao_social": "Empresa 9", "cep": "03167-000",
                                             "valor": "1500", "mes": "2026-11", "vendedor": "Ana"})
    auto = [x for x in client.get(f"/api/visitas?cliente_id={cid}").json["visitas"] if x["origem"] == "automatica"]
    assert auto
    alvo = auto[-1]
    r = client.post(f"/api/visitas/{alvo['id']}/mover", json={"etapa": "em_andamento"})
    assert r.json["visita"]["ajustada"] is True
    # a curva cai para C (sem visita presencial na tabela): a tarefa movida não é apagada
    client.put(f"/api/clientes/{cid}", json={"codigo": "9", "razao_social": "Empresa 9", "cep": "03167-000",
                                             "valor": "50", "mes": "2026-11", "vendedor": "Ana"})
    ids = {x["id"] for x in client.get(f"/api/visitas?cliente_id={cid}").json["visitas"]}
    assert alvo["id"] in ids


def test_quadro_filtros_situacao_e_paginas(client):
    cid = _cliente(client)
    for i in range(35):
        _tarefa(client, cid, data=f"2026-12-{(i % 28) + 1:02d}" if i % 28 + 1 <= 8 else "2026-12-08",
                tipo=["presencial", "whatsapp", "homio"][i % 3])
    q = _quadro(client)
    assert q["pendente"]["total"] == 35 and len(q["pendente"]["visitas"]) == 30
    mais = client.get("/api/visitas/quadro?coluna=pendente&offset=30").json["colunas"]
    assert len(mais) == 1 and len(mais[0]["visitas"]) == 5
    vistos = [x["id"] for x in q["pendente"]["visitas"]] + [x["id"] for x in mais[0]["visitas"]]
    assert len(set(vistos)) == 35                                   # páginas sem repetir tarefas
    todas = ["pendente", "em_andamento", "em_tratamento", "realizada", "nao_realizada", "cancelada"]
    assert list(_quadro(client)) == todas                                   # todas as colunas, mesmo vazias
    assert list(_quadro(client, "status=atrasada")) == todas
    so_whats = _quadro(client, "tipo=whatsapp")
    assert all(x["tipo"] == "whatsapp" for x in so_whats["pendente"]["visitas"])
    assert _quadro(client, "vendedor=Bia")["pendente"]["total"] == 0


def test_criar_tarefa_ja_em_uma_coluna(client):
    v = _tarefa(client, _cliente(client), etapa="em_tratamento")
    assert v["etapa_id"] == "em_tratamento" and v["status"] == "agendada"
