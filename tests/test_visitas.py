"""Rodada 20 — Calendário e agendamento automático de visitas.

Cadastro manual, conclusão, última visita realizada, histórico preservado, geração automática pela curva,
mudança de curva, cancelamento, prevenção de duplicidades e alertas.
"""
from datetime import date

import pytest

from clientes import visitas

HOJE = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: HOJE)


def cliente(client, codigo, valor=None, mes="2026-11", vendedor="Ana"):
    """Cliente com valor no mês (define a curva: 1000+ = A+, 400 = A, 180 = B, 0 = C)."""
    corpo = {"codigo": codigo, "razao_social": f"Empresa {codigo}", "vendedor": vendedor}
    if valor is not None:
        corpo.update(valor=str(valor), mes=mes)
    r = client.post("/api/clientes", json=corpo)
    assert r.status_code == 201, r.json
    return r.json["id"]


def nova(client, cid, data, status="agendada", esperado=201, **kw):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "status": status, **kw})
    assert r.status_code == esperado, r.json
    return r.json


def editar(client, vid, esperado=200, **kw):
    r = client.put(f"/api/visitas/{vid}", json=kw)
    assert r.status_code == esperado, r.json
    return r.json


def configurar(client, esperado=200, **kw):
    corpo = {"intervalo_meses": {"A+": None, "A": None, "B": None, "C": None}, "visitas_iniciais_manuais": None,
             "dias_proximas": 7, "meses_sem_visita": None}
    corpo.update(kw)
    r = client.put("/api/configuracoes/visitas", json=corpo)
    assert r.status_code == esperado, r.json
    return r.json


def ficha(client, cid):
    return client.get(f"/api/clientes/{cid}").json["visitas"]


def todas(consulta, cid):
    return [dict(r) for r in consulta("SELECT * FROM visitas WHERE cliente_id = %s ORDER BY id", (cid,))]


# ----------------------------------------------------------------------------- cadastro manual e status

def test_cadastro_manual_vinculado_ao_cliente_e_vendedor(client):
    cid = cliente(client, "1", 500, vendedor="Bruno")
    d = nova(client, cid, "2026-12-15", hora="09:30", vendedor="Bruno", observacoes="Levar proposta")
    v = d["visita"]
    assert (v["cliente_id"], v["data"], v["hora"], v["vendedor"], v["status"], v["origem"]) == \
           (cid, "2026-12-15", "09:30", "Bruno", "agendada", "manual")
    assert v["curva_atual"] == "A" and v["cliente_nome"] == "Empresa 1"
    lista = client.get("/api/visitas?de=2026-12-01&ate=2026-12-31").json["visitas"]
    assert [x["id"] for x in lista] == [v["id"]]
    f = ficha(client, cid)
    assert f["proxima_visita"]["id"] == v["id"] and f["ultima_visita_realizada"] is None


def test_validacoes_do_cadastro(client):
    cid = cliente(client, "1")
    r = client.post("/api/visitas", json={"cliente_id": 999999, "data": "2026-13-40", "hora": "25:00", "status": "x"})
    assert r.status_code == 400
    assert set(r.json["campos"]) >= {"cliente_id", "data", "hora", "status"}
    # visita futura não pode nascer realizada
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": "2026-12-20", "status": "realizada"})
    assert r.status_code == 400 and "futura" in r.json["campos"]["status"]


def test_realizada_atualiza_ultima_visita_e_os_outros_status_nao(client, consulta):
    cid = cliente(client, "1", 500)
    a = nova(client, cid, "2026-12-01")["visita"]
    b = nova(client, cid, "2026-12-03")["visita"]
    c = nova(client, cid, "2026-12-05")["visita"]
    editar(client, a["id"], status="cancelada")
    editar(client, b["id"], status="nao_realizada")
    assert ficha(client, cid)["ultima_visita_realizada"] is None
    d = editar(client, c["id"], status="realizada")
    assert d["visita"]["realizada_em"] == "2026-12-05"               # data registrada automaticamente
    assert d["cliente"]["ultima_visita_realizada"] == "2026-12-05"
    assert consulta("SELECT ultima_visita_realizada FROM clientes WHERE id = %s", (cid,))[0][0] == "2026-12-05"
    # visita futura marcada como realizada depois de acontecer hoje: realização = hoje
    e = nova(client, cid, "2026-12-08")["visita"]
    assert editar(client, e["id"], status="realizada")["cliente"]["ultima_visita_realizada"] == "2026-12-08"


def test_data_de_realizacao_informada_e_validada(client):
    cid = cliente(client, "1")
    v = nova(client, cid, "2026-12-07")["visita"]
    r = client.put(f"/api/visitas/{v['id']}", json={"status": "realizada", "realizada_em": "2026-12-30"})
    assert r.status_code == 400 and "futura" in r.json["campos"]["realizada_em"]
    d = editar(client, v["id"], status="realizada", realizada_em="2026-12-06")
    assert d["visita"]["realizada_em"] == "2026-12-06" and d["cliente"]["ultima_visita_realizada"] == "2026-12-06"


def test_visita_realizada_nao_e_alterada_nem_apagada(client, consulta):
    cid = cliente(client, "1")
    v = nova(client, cid, "2026-12-02", status="realizada", observacoes="ok")["visita"]
    for mudanca in ({"status": "cancelada"}, {"data": "2026-12-03"}, {"vendedor": "Outro"}, {"status": "agendada"}):
        r = client.put(f"/api/visitas/{v['id']}", json=mudanca)
        assert r.status_code == 409 and "não pode ser alterada" in r.json["erro"]
    assert editar(client, v["id"], observacoes="ok — cliente pediu retorno")["visita"]["observacoes"].endswith("retorno")
    assert client.delete(f"/api/visitas/{v['id']}").status_code == 405     # não existe exclusão de visita
    linha = todas(consulta, cid)[0]
    assert (linha["status"], linha["data"], linha["realizada_em"]) == ("realizada", "2026-12-02", "2026-12-02")
    # outra visita realizada depois não substitui a anterior: o histórico guarda as duas
    nova(client, cid, "2026-12-07", status="realizada")
    hist = ficha(client, cid)["historico"]
    assert [h["data"] for h in hist] == ["2026-12-07", "2026-12-02"]
    assert ficha(client, cid)["ultima_visita_realizada"] == "2026-12-07"


def test_cliente_da_visita_nao_pode_ser_trocado(client):
    a, b = cliente(client, "1"), cliente(client, "2")
    v = nova(client, a, "2026-12-20")["visita"]
    r = client.put(f"/api/visitas/{v['id']}", json={"cliente_id": b})
    assert r.status_code == 400 and "não pode ser trocado" in r.json["erro"]


# ----------------------------------------------------------------------------- configuração

def test_sem_configuracao_nada_e_gerado(client, consulta):
    c = client.get("/api/configuracoes/visitas").json
    assert c["intervalo_meses"] == {"A+": None, "A": None, "B": None, "C": None}   # nenhum intervalo presumido
    assert c["visitas_iniciais_manuais"] is None and c["automatico_ativo"] is False
    cid = cliente(client, "1", 1500)
    nova(client, cid, "2026-12-01", status="realizada")
    assert len(todas(consulta, cid)) == 1
    assert client.post("/api/visitas/sincronizar", json={}).json["criadas"] == 0


def test_configuracao_validada(client):
    r = client.put("/api/configuracoes/visitas", json={"intervalo_meses": {"A+": "0", "A": "abc", "B": 61},
                                                      "visitas_iniciais_manuais": -1, "dias_proximas": None})
    assert r.status_code == 400
    assert set(r.json["campos"]) >= {"intervalo.A+", "intervalo.A", "intervalo.B", "visitas_iniciais_manuais",
                                     "dias_proximas"}
    c = configurar(client, intervalo_meses={"A+": "1", "A": 2, "B": None, "C": ""}, visitas_iniciais_manuais="0")
    assert c["intervalo_meses"] == {"A+": 1, "A": 2, "B": None, "C": None} and c["automatico_ativo"] is True


# ----------------------------------------------------------------------------- agendamento automático

def test_automatico_depois_das_visitas_iniciais_manuais(client, consulta):
    configurar(client, intervalo_meses={"A+": 1, "A": 2, "B": 3, "C": 6}, visitas_iniciais_manuais=2)
    cid = cliente(client, "1", 500)                          # curva A -> a cada 2 meses
    nova(client, cid, "2026-10-01", status="realizada")
    assert len(todas(consulta, cid)) == 1                    # 1 de 2 visitas iniciais: ainda manual
    d = nova(client, cid, "2026-11-10", status="realizada")
    prox = d["cliente"]["proxima_visita"]
    assert prox["origem"] == "automatica" and prox["data"] == "2027-01-10" and prox["vendedor"] == "Ana"
    assert d["cliente"]["automatico_ativo"] is True and d["cliente"]["frequencia_meses"] == 2
    # concluir a visita automática gera a seguinte, a partir da data efetivamente realizada
    d = editar(client, prox["id"], status="realizada", realizada_em="2026-12-08")
    assert d["cliente"]["ultima_visita_realizada"] == "2026-12-08"
    assert d["cliente"]["proxima_visita"]["data"] == "2027-02-08"
    assert [v["status"] for v in todas(consulta, cid)] == ["realizada", "realizada", "realizada", "agendada"]


def test_proxima_no_passado_vai_para_hoje(client):
    configurar(client, intervalo_meses={"A+": 1}, visitas_iniciais_manuais=0)
    cid = cliente(client, "1", 2000)
    d = nova(client, cid, "2026-06-01", status="realizada")   # +1 mês = julho, já passou
    assert d["cliente"]["proxima_visita"]["data"] == "2026-12-08"
    assert d["cliente"]["fora_do_intervalo"] is True


def test_sem_duplicidade_e_respeita_visita_manual(client, consulta):
    configurar(client, intervalo_meses={"A": 1}, visitas_iniciais_manuais=0)
    a = cliente(client, "1", 500)
    b = cliente(client, "2", 500)
    nova(client, a, "2026-12-01", status="realizada")
    for _ in range(3):                                       # sincronizar de novo nunca duplica
        assert client.post("/api/visitas/sincronizar", json={}).json["criadas"] == 0
    assert sum(1 for v in todas(consulta, a) if v["status"] == "agendada") == 1
    # cliente com visita futura já agendada pelo usuário: nada automático é criado
    manual = nova(client, b, "2026-12-20")["visita"]
    nova(client, b, "2026-12-02", status="realizada")
    pend = [v for v in todas(consulta, b) if v["status"] == "agendada"]
    assert [v["id"] for v in pend] == [manual["id"]] and pend[0]["origem"] == "manual"
    # o banco também impede duas automáticas pendentes para o mesmo cliente
    with pytest.raises(Exception):
        consulta("INSERT INTO visitas (cliente_id, data, status, origem, criado_em, atualizado_em) "
                 "VALUES (%s, '2027-03-01', 'agendada', 'automatica', 'x', 'x')", (a,))


def test_visita_automatica_editada_vira_manual_e_nao_e_sobrescrita(client, consulta):
    configurar(client, intervalo_meses={"A": 1, "B": 3}, visitas_iniciais_manuais=0)
    cid = cliente(client, "1", 500)
    auto = nova(client, cid, "2026-12-01", status="realizada")["cliente"]["proxima_visita"]
    assert auto["data"] == "2027-01-01"
    d = editar(client, auto["id"], data="2027-01-05", hora="14:00")
    assert d["visita"]["origem"] == "manual"
    # mudança de curva depois disso não mexe na visita que o usuário ajustou
    client.put(f"/api/clientes/{cid}", json={"codigo": "1", "razao_social": "Empresa 1", "valor": "200", "mes": "2026-11"})
    v = [x for x in todas(consulta, cid) if x["status"] == "agendada"]
    assert len(v) == 1 and (v[0]["data"], v[0]["hora"], v[0]["origem"]) == ("2027-01-05", "14:00", "manual")


def test_mudanca_de_curva_recalcula_so_a_pendente(client, consulta):
    configurar(client, intervalo_meses={"A+": 1, "A": 2, "B": 4}, visitas_iniciais_manuais=0)
    cid = cliente(client, "1", 500)                          # A: 2 meses
    nova(client, cid, "2026-11-20", status="realizada")
    antes = todas(consulta, cid)
    assert antes[-1]["data"] == "2027-01-20" and antes[-1]["curva"] == "A"
    # o cliente vira B (valor do mês menor): a pendente segue a nova frequência
    r = client.put(f"/api/clientes/{cid}", json={"codigo": "1", "razao_social": "Empresa 1", "valor": "200", "mes": "2026-11"})
    assert r.status_code == 200
    depois = todas(consulta, cid)
    assert len(depois) == 2 and depois[-1]["id"] == antes[-1]["id"]
    assert (depois[-1]["data"], depois[-1]["curva"]) == ("2027-03-20", "B")
    assert depois[0] == antes[0]                             # histórico intacto
    # mudar o intervalo na configuração também recalcula
    configurar(client, intervalo_meses={"A+": 1, "A": 2, "B": 1}, visitas_iniciais_manuais=0)
    assert todas(consulta, cid)[-1]["data"] == "2026-12-20"


def test_mudanca_de_curva_pela_curva_abc(client, consulta):
    configurar(client, intervalo_meses={"A+": 1, "A": 3}, visitas_iniciais_manuais=0)
    cid = cliente(client, "1", 500)                          # A
    nova(client, cid, "2026-12-01", status="realizada")
    assert todas(consulta, cid)[-1]["data"] == "2027-03-01"
    faixas = [{"classificacao": "A+", "minimo": "400,00", "maximo": ""},
              {"classificacao": "A", "minimo": "180,00", "maximo": "399,99"},
              {"classificacao": "B", "minimo": "100,00", "maximo": "179,99"},
              {"classificacao": "C", "minimo": "0,00", "maximo": "99,99"}]
    assert client.put("/api/configuracoes/curva-abc", json={"faixas": faixas}).status_code == 200
    v = todas(consulta, cid)[-1]
    assert (v["curva"], v["data"]) == ("A+", "2027-01-01")


def test_cancelar_a_automatica_nao_gera_outra_na_hora_mas_a_sincronizacao_repoe(client, consulta):
    configurar(client, intervalo_meses={"A": 1}, visitas_iniciais_manuais=0)
    cid = cliente(client, "1", 500)
    auto = nova(client, cid, "2026-12-01", status="realizada")["cliente"]["proxima_visita"]
    d = editar(client, auto["id"], status="cancelada")
    # cancelada fica no histórico; a próxima automática é reposta (mesma regra: última realizada + intervalo)
    st = [(v["status"], v["origem"]) for v in todas(consulta, cid)]
    assert st == [("realizada", "manual"), ("cancelada", "automatica"), ("agendada", "automatica")]
    assert d["cliente"]["ultima_visita_realizada"] == "2026-12-01"


# ----------------------------------------------------------------------------- alertas e ficha

def test_alertas(client):
    configurar(client, intervalo_meses={"A+": 1, "A": 2}, visitas_iniciais_manuais=None, dias_proximas=10,
               meses_sem_visita=3)
    ap_nunca = cliente(client, "1", 1500)                    # A+ nunca visitado: fora do intervalo
    a_ok = cliente(client, "2", 500)
    b_antigo = cliente(client, "3", 200)
    nova(client, a_ok, "2026-11-20", status="realizada")     # A: prevista 20/01 -> dentro do intervalo
    nova(client, b_antigo, "2026-07-01", status="realizada")  # B, sem visita há mais de 3 meses
    nova(client, a_ok, "2026-12-12")                         # próxima
    nova(client, b_antigo, "2026-12-01")                     # atrasada
    nova(client, b_antigo, "2026-12-30")                     # fora da janela de próximas
    a = client.get("/api/visitas/alertas").json
    assert [v["data"] for v in a["proximas"]] == ["2026-12-12"]
    assert [v["data"] for v in a["atrasadas"]] == ["2026-12-01"] and a["atrasadas"][0]["atrasada"] is True
    assert [c["cliente_id"] for c in a["sem_visita"]] == [b_antigo]
    assert [c["cliente_id"] for c in a["fora_intervalo"]] == [ap_nunca]
    assert a["fora_intervalo"][0]["prevista"] is None and a["fora_intervalo"][0]["curva_atual"] == "A+"
    assert [v["id"] for v in client.get("/api/visitas?status=atrasada").json["visitas"]] == [a["atrasadas"][0]["id"]]


def test_ficha_do_cliente_mostra_resumo_das_visitas(client):
    configurar(client, intervalo_meses={"B": 3}, visitas_iniciais_manuais=1)
    cid = cliente(client, "1", 200, vendedor="Carla")
    f = ficha(client, cid)
    assert (f["curva_atual"], f["frequencia_meses"], f["ultima_visita_realizada"], f["proxima_visita"]) == ("B", 3, None, None)
    assert f["automatico_ativo"] is False and f["historico"] == []
    nova(client, cid, "2026-12-01", status="realizada", vendedor="Carla", observacoes="Primeira visita")
    f = ficha(client, cid)
    assert f["ultima_visita_realizada"] == "2026-12-01" and f["automatico_ativo"] is True
    assert f["proxima_visita"]["data"] == "2027-03-01" and f["proxima_visita"]["origem"] == "automatica"
    h = f["historico"][-1]
    assert (h["data"], h["vendedor"], h["status_rotulo"], h["observacoes"]) == \
           ("2026-12-01", "Carla", "Realizada", "Primeira visita")


def test_cliente_sem_curva_nao_tem_automatico(client, consulta):
    configurar(client, intervalo_meses={"A+": 1, "A": 1, "B": 1, "C": 1}, visitas_iniciais_manuais=0)
    cid = cliente(client, "1")                               # sem valor: sem curva
    nova(client, cid, "2026-12-01", status="realizada")
    assert len(todas(consulta, cid)) == 1
    assert ficha(client, cid)["curva_atual"] is None


def test_exclusao_do_cliente_continua_funcionando(client, consulta):
    cid = cliente(client, "1")
    nova(client, cid, "2026-12-01", status="realizada")
    assert client.delete(f"/api/clientes/{cid}").status_code == 200
    assert consulta("SELECT COUNT(*) FROM visitas")[0][0] == 0


def test_importacao_que_muda_a_curva_recalcula_a_pendente(client, consulta):
    from apoio_importacao import corpo_duas, enviar_arquivo, xlsx
    configurar(client, intervalo_meses={"A": 2, "B": 4}, visitas_iniciais_manuais=0)

    def importar(valor):
        cli = enviar_arquivo(client, xlsx([["Código", "Razão Social", "CNPJ"], [1, "Alfa", "11222333000181"]]),
                             "clientes.xlsx", "clientes")
        con = enviar_arquivo(client, xlsx([["Documento Cliente", "Nº Contrato", "Valor Mensal"],
                                           ["11222333000181", "C-1", valor]]), "contratos.xlsx", "contratos")
        r = client.post("/api/importacao/confirmar", json=corpo_duas(cli, con, chave="cnpj"))
        assert r.status_code == 200, r.json
        return r.json

    importar(500)                                           # curva A
    cid = consulta("SELECT id FROM clientes")[0][0]
    nova(client, cid, "2026-11-15", status="realizada")
    assert todas(consulta, cid)[-1]["data"] == "2027-01-15"
    feito = importar(200)                                   # vira B
    assert feito["visitas"]["recalculadas"] == 1
    v = todas(consulta, cid)
    assert len(v) == 2 and (v[-1]["curva"], v[-1]["data"]) == ("B", "2027-03-15")
