"""Rodada 22 — telas em uma requisição só (cada requisição ao Worker custa ~0,4 s) e lista de tarefas paginada.

As rotas agregadas devolvem exatamente o mesmo conteúdo das rotas individuais (nenhum dado diferente ou resumido).
"""
from datetime import date

import pytest

from clientes import visitas


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: date(2026, 12, 8))


def _cliente(client, codigo, valor):
    r = client.post("/api/clientes", json={"codigo": codigo, "razao_social": f"Empresa {codigo}", "vendedor": "Ana",
                                           "cep": "03167-000", "valor": str(valor), "mes": "2026-11"})
    assert r.status_code == 201, r.json
    return r.json["id"]


def test_inicio_igual_as_rotas_individuais(client):
    _cliente(client, "10", 1500)
    _cliente(client, "11", 50)
    qs = "q=Empresa&ordem=nome&direcao=desc&pagina=1&por_pagina=25"
    d = client.get(f"/api/inicio?{qs}").json
    assert d["meta"] == client.get("/api/meta").json
    assert d["diagnostico"] == client.get("/api/perfil/diagnostico").json
    assert d["clientes"] == client.get(f"/api/clientes?{qs}").json
    assert d["sessao"] == client.get("/api/auth/sessao").json
    assert [c["codigo"] for c in d["clientes"]["clientes"]] == ["11", "10"]


def test_configuracoes_tela_igual_as_rotas_individuais(client):
    d = client.get("/api/configuracoes/tela").json
    assert set(d) == {"/api/importacao/configuracoes", "/api/configuracoes/curva-abc", "/api/configuracoes/visitas",
                      "/api/configuracoes/fonte-valor", "/api/configuracoes/regioes", "/api/perfil/diagnostico"}
    for url, corpo in d.items():
        assert corpo == client.get(url).json, url


def test_visitas_tela_traz_alertas_e_pagina(client):
    for i in range(3):
        _cliente(client, f"2{i}", 1500)            # A+ na Zona Leste: uma visita por mês
    assert client.post("/api/visitas/sincronizar").status_code == 200
    todas = client.get("/api/visitas?status=agendada").json["visitas"]
    assert len(todas) > 12
    d = client.get("/api/visitas/tela?status=agendada&pagina=2&por_pagina=10").json
    assert d["total"] == len(todas) and d["pagina"] == 2 and d["por_pagina"] == 10
    assert [v["id"] for v in d["visitas"]] == [v["id"] for v in todas[10:20]]
    assert d["alertas"] == client.get("/api/visitas/alertas").json
    assert set(d["tipos"]) >= {"presencial", "whatsapp", "homio"}
    sem_pagina = client.get("/api/visitas/tela?status=agendada").json
    assert "total" not in sem_pagina and len(sem_pagina["visitas"]) == len(todas)


# --------------------------------------------------------------------------- auditoria: salvar tarefa (rodada 30)

class _Contador:
    """Conta as consultas da requisição (envolve a conexão aberta por get_db)."""

    def __init__(self, monkeypatch):
        from clientes import db as dbmod
        self.sqls = []
        original = dbmod.connect

        def connect(*a, **k):
            conn = original(*a, **k)
            execute = conn.execute

            def contar(sql, params=None):
                self.sqls.append(" ".join(str(sql).split()) + f" {params!r}")
                return execute(sql, params)
            conn.execute = contar
            return conn
        monkeypatch.setattr(dbmod, "connect", connect)


def test_salvar_tarefa_faz_poucas_consultas_e_nao_repete_leituras(client, monkeypatch):
    cid = _cliente(client, "20", 1500)
    v = client.post("/api/visitas", json={"cliente_id": cid, "data": "2026-12-10", "vendedor": "Ana"}).json["visita"]
    cont = _Contador(monkeypatch)
    r = client.put(f"/api/visitas/{v['id']}", json={"observacoes": "ligar antes"})
    assert r.status_code == 200 and r.json["visita"]["observacoes"] == "ligar antes"
    assert "cliente" not in r.json                       # o histórico do cliente só vai com ?resumo=1
    cfg = [s for s in cont.sqls if "FROM configuracoes_sistema" in s]
    assert len(cfg) == len(set(cfg)), cfg                 # cada configuração lida uma vez só
    assert len(cont.sqls) <= 10, cont.sqls                # eram 28 antes da auditoria
    cont.sqls.clear()
    r = client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "em_andamento"})
    assert r.status_code == 200 and r.json["visita"]["etapa_id"] == "em_andamento"
    assert len(cont.sqls) <= 12, cont.sqls                # eram 30


def test_resposta_do_mover_traz_o_que_ficou_gravado(client):
    """A resposta reaproveita a tarefa lida depois da gravação: precisa refletir etapa/ajuste gravados por último."""
    cid = _cliente(client, "21", 1500)
    v = client.post("/api/visitas", json={"cliente_id": cid, "data": "2026-12-10", "vendedor": "Ana"}).json["visita"]
    r = client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "em_tratamento"}).json["visita"]
    lida = [x for x in client.get("/api/visitas?pagina=1&por_pagina=50").json["visitas"] if x["id"] == v["id"]][0]
    assert {k: r[k] for k in ("etapa_id", "status", "ajustada")} == {k: lida[k] for k in ("etapa_id", "status", "ajustada")}


def test_memoria_da_requisicao_esquece_ao_gravar(app):
    """Leitura lembrada na requisição deixa de valer quando alguém grava na tabela de que ela depende."""
    from clientes import db as dbmod
    with app.test_request_context("/"):
        db = dbmod.get_db()
        assert visitas.load_config(db)["dias_proximas"] == 7
        db.execute("INSERT INTO configuracoes_sistema (chave, valor, atualizado_em) VALUES (%s, %s::jsonb, now()) "
                   "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor",
                   (visitas.CHAVE_CONFIG, '{"dias_proximas": 3}'))
        assert visitas.load_config(db)["dias_proximas"] == 3
        c = visitas.load_config(db)
        c["dias_proximas"] = 99                            # quem recebe pode alterar a cópia...
        assert visitas.load_config(db)["dias_proximas"] == 3   # ...sem mudar a lembrança
        db.rollback()
        assert visitas.load_config(db)["dias_proximas"] == 7   # desfeito: lê de novo
