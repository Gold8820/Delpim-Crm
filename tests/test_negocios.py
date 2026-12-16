"""Rodada 33 — Negócios (funil de oportunidades) separado de Tarefas.

Negócio é oportunidade comercial: não cria tarefa, não mexe em contrato e tem etapas próprias (personalizáveis,
com histórico). A tela Tarefas passa a ter lista (com filtro por etapa e pesquisa) e calendário.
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


def _cliente(client, codigo, nome=None):
    r = client.post("/api/clientes", json={"codigo": codigo, "razao_social": nome or f"Empresa {codigo}",
                                           "vendedor": "Ana", "cep": "03167-000"})
    assert r.status_code == 201, r.json
    return r.json["id"]


def _negocio(client, **campos):
    corpo = {"titulo": "Plano anual", "empresa": "Prospect Ltda", "valor": "1.500,00", "vendedor": "Ana", **campos}
    r = client.post("/api/negocios", json=corpo)
    assert r.status_code == 201, r.json
    return r.json["negocio"]


def _coluna(d, etapa):
    return next(c for c in d["colunas"] if c["id"] == etapa)


def test_etapas_padrao_e_quadro_vazio(client):
    d = client.get("/api/negocios").json
    assert [c["nome"] for c in d["colunas"]] == ["Novo negócio", "Primeiro contato", "Em negociação",
                                                 "Proposta enviada", "Ganho", "Perdido"]
    assert all(c["total"] == 0 and c["negocios"] == [] for c in d["colunas"])   # colunas vazias aparecem
    assert d["indicadores"] == {"total": 0, "abertos": 0, "valor_aberto": 0, "ganhos": 0, "valor_ganho": 0,
                                "perdidos": 0, "valor_perdido": 0}


def test_cadastrar_com_cliente_ou_empresa_sem_criar_tarefa_nem_contrato(client, consulta, usuario):
    cid = _cliente(client, "10", "Padaria Boa")
    a = _negocio(client, titulo="Upgrade", cliente_id=cid, empresa=None, contato="João", valor="2.000",
                 previsao_fechamento="2026-12-20", observacoes="Ligou pedindo proposta")
    assert a["cliente_id"] == cid and a["nome_empresa"] == "Padaria Boa" and a["valor_centavos"] == 200000
    assert a["etapa"] == "novo" and a["etapa_tipo"] == "aberta" and a["fechado_em"] is None
    assert a["criado_por"] == "ana@exemplo.com"
    b = _negocio(client)                                   # prospecção: sem cliente cadastrado
    assert b["cliente_id"] is None and b["nome_empresa"] == "Prospect Ltda"
    assert consulta("SELECT COUNT(*) FROM visitas")[0][0] == 0         # nenhuma tarefa criada
    assert consulta("SELECT COUNT(*) FROM contratos")[0][0] == 0       # nenhum contrato criado
    h = client.get(f"/api/negocios/{a['id']}").json["historico"]
    assert len(h) == 1 and h[0]["etapa_anterior"] is None and h[0]["etapa_nova"] == "Novo negócio"
    assert h[0]["usuario"] == "ana@exemplo.com"


@pytest.mark.parametrize("corpo, campo", [
    ({"empresa": "X"}, "titulo"),
    ({"titulo": "Sem empresa"}, "empresa"),
    ({"titulo": "T", "cliente_id": 999999}, "cliente_id"),
    ({"titulo": "T", "empresa": "X", "valor": "abc"}, "valor"),
    ({"titulo": "T", "empresa": "X", "previsao_fechamento": "31/02/2026"}, "previsao_fechamento"),
])
def test_validacao(client, corpo, campo):
    r = client.post("/api/negocios", json=corpo)
    assert r.status_code == 400 and campo in r.json["campos"]


def test_mover_grava_etapa_fechamento_e_historico(client, consulta, usuario):
    n = _negocio(client)
    r = client.post(f"/api/negocios/{n['id']}/mover", json={"etapa": "em_negociacao"})
    assert r.status_code == 200 and r.json["negocio"]["etapa"] == "em_negociacao"
    assert r.json["negocio"]["fechado_em"] is None
    g = client.post(f"/api/negocios/{n['id']}/mover", json={"etapa": "ganho"}).json["negocio"]
    assert g["etapa_tipo"] == "ganho" and g["fechado_em"]                   # momento real do ganho
    assert consulta("SELECT etapa FROM negocios WHERE id = %s", (n["id"],))[0][0] == "ganho"
    reaberto = client.post(f"/api/negocios/{n['id']}/mover", json={"etapa": "proposta_enviada"}).json["negocio"]
    assert reaberto["fechado_em"] is None
    h = client.get(f"/api/negocios/{n['id']}").json["historico"]
    assert [(x["etapa_anterior"], x["etapa_nova"]) for x in h] == [
        ("Ganho", "Proposta enviada"), ("Em negociação", "Ganho"), ("Novo negócio", "Em negociação"),
        (None, "Novo negócio")]
    # etapa inexistente: nada muda e a tela recebe o erro (o cartão volta)
    r = client.post(f"/api/negocios/{n['id']}/mover", json={"etapa": "nao_existe"})
    assert r.status_code == 409
    assert consulta("SELECT etapa FROM negocios WHERE id = %s", (n["id"],))[0][0] == "proposta_enviada"
    assert consulta("SELECT COUNT(*) FROM negocios")[0][0] == 1                # mover nunca duplica


def test_indicadores_e_filtros(client):
    _negocio(client, titulo="A", valor="1000", vendedor="Ana")
    _negocio(client, titulo="B", valor="500", vendedor="Bia", etapa="proposta_enviada")
    _negocio(client, titulo="C", valor="300", vendedor="Ana", etapa="ganho")
    _negocio(client, titulo="D", valor="200", vendedor="Ana", etapa="perdido")
    d = client.get("/api/negocios").json
    assert d["indicadores"] == {"total": 4, "abertos": 2, "valor_aberto": 150000, "ganhos": 1, "valor_ganho": 30000,
                                "perdidos": 1, "valor_perdido": 20000}
    assert _coluna(d, "proposta_enviada")["valor_centavos"] == 50000
    ana = client.get("/api/negocios?vendedor=ana").json
    assert ana["indicadores"]["total"] == 3 and ana["indicadores"]["valor_aberto"] == 100000
    busca = client.get("/api/negocios?q=prospect%20b").json            # empresa + título
    assert busca["indicadores"]["total"] == 0 or all(
        n["titulo"] == "B" for c in busca["colunas"] for n in c["negocios"])


def test_previsao_vencida_marca_atraso_so_em_aberto(client):
    a = _negocio(client, previsao_fechamento="2026-12-01")
    g = _negocio(client, previsao_fechamento="2026-12-01", etapa="ganho")
    d = client.get("/api/negocios").json
    por_id = {n["id"]: n for c in d["colunas"] for n in c["negocios"]}
    assert por_id[a["id"]]["atrasado"] is True and por_id[g["id"]]["atrasado"] is False


def test_editar_e_excluir_sem_tocar_cliente(client, consulta):
    cid = _cliente(client, "20")
    n = _negocio(client, cliente_id=cid)
    r = client.put(f"/api/negocios/{n['id']}", json={"titulo": "Renovação", "valor": "", "contato": "Maria"})
    assert r.status_code == 200
    e = r.json["negocio"]
    assert e["titulo"] == "Renovação" and e["valor_centavos"] is None and e["contato"] == "Maria"
    assert e["cliente_id"] == cid and e["etapa"] == "novo"                  # o resto ficou como estava
    assert client.delete(f"/api/negocios/{n['id']}").status_code == 200
    assert client.get(f"/api/negocios/{n['id']}").status_code == 404
    assert consulta("SELECT COUNT(*) FROM clientes WHERE id = %s", (cid,))[0][0] == 1


def test_cliente_excluido_mantem_o_negocio(client):
    cid = _cliente(client, "30", "Mercado Sol")
    n = _negocio(client, cliente_id=cid)
    assert client.delete(f"/api/clientes/{cid}").status_code in (200, 204)
    d = client.get(f"/api/negocios/{n['id']}").json["negocio"]
    assert d["cliente_id"] is None and d["nome_empresa"] == "Mercado Sol"


def test_personalizar_etapas(client, usuario):
    cfg = client.get("/api/configuracoes/negocios").json
    cols = [{k: c[k] for k in ("id", "nome", "tipo", "cor")} for c in cfg["colunas"]]
    n = _negocio(client, etapa="primeiro_contato")
    # renomear e reordenar
    cols[1]["nome"] = "Contato feito"
    cols.insert(0, cols.pop(3))
    d = client.put("/api/configuracoes/negocios", json={"colunas": cols}).json
    assert [c["nome"] for c in d["colunas"]][:2] == ["Proposta enviada", "Novo negócio"]
    assert client.get(f"/api/negocios/{n['id']}").json["negocio"]["etapa_nome"] == "Contato feito"
    # tipo de etapa salva não muda
    mudar = [dict(c) for c in cols]
    mudar[1]["tipo"] = "ganho"
    assert client.put("/api/configuracoes/negocios", json={"colunas": mudar}).status_code == 400
    # precisa de ganho e perdido
    sem_perdido = [c for c in cols if c["tipo"] != "perdido"]
    r = client.put("/api/configuracoes/negocios", json={"colunas": sem_perdido})
    assert r.status_code == 400 and "Perdido" in r.json["campos"]["colunas"]
    # excluir etapa com negócio pede destino do mesmo tipo e move (com histórico)
    sem_contato = [c for c in cols if c["id"] != "primeiro_contato"]
    r = client.put("/api/configuracoes/negocios", json={"colunas": sem_contato})
    assert r.status_code == 409 and r.json["campos"]["destinos"][0]["id"] == "primeiro_contato"
    r = client.put("/api/configuracoes/negocios", json={"colunas": sem_contato, "destinos": {"primeiro_contato": "ganho"}})
    assert r.status_code == 409                                         # destino de outro tipo não vale
    r = client.put("/api/configuracoes/negocios",
                   json={"colunas": sem_contato, "destinos": {"primeiro_contato": "em_negociacao"}})
    assert r.status_code == 200
    d = client.get(f"/api/negocios/{n['id']}").json
    assert d["negocio"]["etapa"] == "em_negociacao"
    assert d["historico"][0]["etapa_anterior"] == "Contato feito" and d["historico"][0]["usuario"] == "ana@exemplo.com"
    # nova etapa
    novas = sem_contato + [{"nome": "Contrato em análise", "tipo": "aberta", "cor": "laranja"}]
    d = client.put("/api/configuracoes/negocios", json={"colunas": novas}).json
    assert any(c["nome"] == "Contrato em análise" and c["id"] for c in d["colunas"])


def test_etapas_de_negocios_nao_mexem_nas_etapas_de_tarefas(client):
    antes = client.get("/api/configuracoes/quadro").json["colunas"]
    cfg = client.get("/api/configuracoes/negocios").json
    cols = [{k: c[k] for k in ("id", "nome", "tipo", "cor")} for c in cfg["colunas"]]
    cols[0]["nome"] = "Lead"
    assert client.put("/api/configuracoes/negocios", json={"colunas": cols}).status_code == 200
    assert client.get("/api/configuracoes/quadro").json["colunas"] == antes


# --------------------------------------------------------------------------- Tarefas: lista com etapa e pesquisa

def _tarefa(client, cid, data, obs=None, vendedor="Ana"):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "tipo": "whatsapp", "status": "agendada",
                                          "vendedor": vendedor, "observacoes": obs})
    assert r.status_code == 201, r.json
    return r.json["visita"]["id"]


def test_lista_de_tarefas_filtra_por_etapa_e_pesquisa(client):
    a = _cliente(client, "40", "Oficina Central")
    b = _cliente(client, "41", "Loja Norte")
    t1 = _tarefa(client, a, "2026-12-10", obs="levar catálogo")
    t2 = _tarefa(client, b, "2026-12-11", vendedor="Bia")
    t3 = _tarefa(client, b, "2026-12-12")
    assert client.post(f"/api/visitas/{t2}/mover", json={"etapa": "em_andamento"}).status_code == 200
    assert client.post(f"/api/visitas/{t3}/mover", json={"etapa": "cancelada"}).status_code == 200
    lista = lambda qs: client.get(f"/api/visitas?pagina=1&{qs}").json
    d = lista("")
    assert d["total"] == 3 and [e["id"] for e in d["etapas"]][:3] == ["pendente", "em_andamento", "em_tratamento"]
    assert [v["id"] for v in lista("etapa=pendente")["visitas"]] == [t1]
    assert [v["id"] for v in lista("etapa=em_andamento")["visitas"]] == [t2]
    assert [v["id"] for v in lista("etapa=cancelada")["visitas"]] == [t3]
    assert lista("etapa=nao_existe")["total"] == 0
    assert [v["id"] for v in lista("q=oficina")["visitas"]] == [t1]         # nome do cliente
    assert [v["id"] for v in lista("q=catalogo")["visitas"]] == [t1]        # observações (sem acento)
    assert lista("q=bia")["total"] == 1                                      # responsável
    assert lista("q=loja&etapa=cancelada")["total"] == 1                     # combinados
