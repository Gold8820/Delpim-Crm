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
