"""Rodadas 20 e 21 — Calendário, visitas e tarefas geradas pela tabela oficial de meses (região × curva × tipo).

Cadastro manual, conclusão, última visita realizada (só presencial), histórico preservado, geração pelos meses da
Zona Leste, mudança de curva/região/regra, cancelamento, prevenção de duplicidades e alertas.
"""
from datetime import date

import pytest

from clientes import visitas

HOJE = date(2026, 12, 8)          # terça-feira; horizonte padrão: dez/2026 a nov/2027
CEP_LESTE = "03167-000"           # Mooca -> Zona Leste
CEP_CENTRO = "01310-100"          # Consolação -> Centro
# 1º dia útil de cada mês do horizonte (dezembro já passou do 1º dia útil: nasce para hoje; 01/01 é feriado)
DIA = {"2026-12": "2026-12-08", "2027-01": "2027-01-04", "2027-02": "2027-02-01", "2027-03": "2027-03-01",
       "2027-04": "2027-04-01", "2027-05": "2027-05-03", "2027-06": "2027-06-01", "2027-07": "2027-07-01",
       "2027-08": "2027-08-02", "2027-09": "2027-09-01", "2027-10": "2027-10-01", "2027-11": "2027-11-01"}


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: HOJE)


def cliente(client, codigo, valor=None, cep=CEP_LESTE, vendedor="Ana"):
    """Cliente com valor no mês 2026-11 (curva pelas faixas padrão: 1500 = A+, 500 = A, 200 = B, 50 = C)."""
    corpo = {"codigo": codigo, "razao_social": f"Empresa {codigo}", "vendedor": vendedor, "cep": cep}
    if valor is not None:
        corpo.update(valor=str(valor), mes="2026-11")
    r = client.post("/api/clientes", json=corpo)
    assert r.status_code == 201, r.json
    return r.json["id"]


def mudar_valor(client, cid, codigo, valor, cep=CEP_LESTE):
    r = client.put(f"/api/clientes/{cid}", json={"codigo": codigo, "razao_social": f"Empresa {codigo}", "cep": cep,
                                                 "valor": str(valor), "mes": "2026-11", "vendedor": "Ana"})
    assert r.status_code == 200, r.json


def nova(client, cid, data, status="agendada", esperado=201, **kw):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "status": status, **kw})
    assert r.status_code == esperado, r.json
    return r.json


def editar(client, vid, esperado=200, **kw):
    r = client.put(f"/api/visitas/{vid}?resumo=1", json=kw)
    assert r.status_code == esperado, r.json
    return r.json


def ficha(client, cid):
    return client.get(f"/api/clientes/{cid}").json["visitas"]


def todas(consulta, cid, **filtro):
    linhas = [dict(r) for r in consulta("SELECT * FROM visitas WHERE cliente_id = %s ORDER BY data, id", (cid,))]
    return [v for v in linhas if all(v[k] == x for k, x in filtro.items())]


def config_oficial(client):
    return client.get("/api/configuracoes/visitas").json


def salvar_config(client, esperado=200, **mudancas):
    c = config_oficial(client)
    corpo = {k: c[k] for k in ("tipos", "regras", "dia_util", "horizonte_meses", "dias_proximas", "meses_sem_visita")}
    corpo.update(mudancas)
    r = client.put("/api/configuracoes/visitas", json=corpo)
    assert r.status_code == esperado, r.json
    return r.json


# ----------------------------------------------------------------------------- tabela oficial

def test_configuracao_padrao_e_a_tabela_oficial_da_zona_leste(client):
    c = config_oficial(client)
    assert c["regras_oficiais"] is True
    regras = {(r["regiao1"], r["curva"], r["tipo"]): r["meses"] for r in c["regras"]}
    assert regras == {("Zona Leste", "A+", "presencial"): list(range(1, 13)),
                      ("Zona Leste", "A", "presencial"): [1, 3, 5, 7, 9, 11],
                      ("Zona Leste", "B", "presencial"): [1, 4, 7, 10],
                      ("Zona Leste", "B", "whatsapp"): [2, 3, 5, 6, 8, 9, 11],
                      ("Zona Leste", "C", "homio"): [1, 3, 5, 7, 9, 11]}
    assert {k: (t["simbolo"], t["rotulo"]) for k, t in c["tipos"].items()} == {
        "presencial": ("●", "Visita presencial"), "whatsapp": ("◆", "Contato por WhatsApp"), "homio": ("✉", "Ação HOMIO")}
    assert c["tipos"]["homio"]["descricao"] is None          # significado da ação HOMIO não é presumido
    assert (c["dia_util"], c["horizonte_meses"]) == (1, 12)


def test_tarefas_geradas_nos_meses_de_cada_curva(client, consulta):
    ap, a, b, c = (cliente(client, str(i), v) for i, v in enumerate((1500, 500, 200, 50), 1))
    datas = lambda cid, tipo: [v["data"] for v in todas(consulta, cid, tipo=tipo)]
    assert datas(ap, "presencial") == [DIA[m] for m in sorted(DIA)]                       # A+: todo mês
    assert datas(a, "presencial") == [DIA[m] for m in ("2027-01", "2027-03", "2027-05", "2027-07", "2027-09", "2027-11")]
    assert datas(b, "presencial") == [DIA[m] for m in ("2027-01", "2027-04", "2027-07", "2027-10")]
    assert datas(b, "whatsapp") == [DIA[m] for m in ("2027-02", "2027-03", "2027-05", "2027-06", "2027-08", "2027-09",
                                                     "2027-11")]
    assert datas(c, "homio") == [DIA[m] for m in ("2027-01", "2027-03", "2027-05", "2027-07", "2027-09", "2027-11")]
    assert datas(c, "presencial") == [] and datas(a, "whatsapp") == [] and datas(ap, "homio") == []
    v = todas(consulta, a)[0]
    assert (v["origem"], v["status"], v["vendedor"], v["curva"], v["regiao"], v["competencia"], v["ajustada"]) == \
           ("automatica", "agendada", "Ana", "A", "Zona Leste", "2027-01", False)


def test_respeita_regiao_e_curva(client, consulta):
    centro = cliente(client, "1", 1500, cep=CEP_CENTRO)       # sem regra para o Centro
    sem_curva = cliente(client, "2")                          # sem valor no mês: sem curva
    assert todas(consulta, centro) == [] and todas(consulta, sem_curva) == []
    # o cliente muda para a Zona Leste (novo CEP): passa a seguir a tabela
    mudar_valor(client, centro, "1", 1500, cep=CEP_LESTE)
    assert len(todas(consulta, centro, tipo="presencial")) == 12


def test_sem_duplicidade(client, consulta):
    a = cliente(client, "1", 1500)
    for _ in range(3):
        r = client.post("/api/visitas/sincronizar", json={}).json
        assert (r["criadas"], r["removidas"], r["remarcadas"]) == (0, 0, 0)
    assert len(todas(consulta, a)) == 12
    with pytest.raises(Exception):     # o banco também impede duas automáticas do mesmo tipo no mesmo mês
        consulta("INSERT INTO visitas (cliente_id, data, status, origem, tipo, competencia, criado_em, atualizado_em) "
                 "VALUES (%s, '2027-03-15', 'agendada', 'automatica', 'presencial', '2027-03', 'x', 'x')", (a,))


def test_tarefa_manual_no_mes_substitui_a_automatica(client, consulta):
    a = cliente(client, "1", 1500)
    m = nova(client, a, "2027-02-15", hora="10:00", observacoes="Combinado com o cliente")["visita"]
    fev = [v for v in todas(consulta, a, tipo="presencial") if v["data"].startswith("2027-02")]
    assert [v["id"] for v in fev] == [m["id"]] and fev[0]["origem"] == "manual"
    # cancelar a manual não faz o sistema repor a automática daquele mês (o usuário já tratou o mês)
    editar(client, m["id"], status="cancelada")
    assert client.post("/api/visitas/sincronizar", json={}).json["criadas"] == 0
    fev = [v for v in todas(consulta, a, tipo="presencial") if v["data"].startswith("2027-02")]
    assert [(v["id"], v["status"]) for v in fev] == [(m["id"], "cancelada")]
    # outro tipo no mesmo mês não interfere
    nova(client, a, "2027-03-10", tipo="whatsapp")
    assert len([v for v in todas(consulta, a, tipo="presencial") if v["data"].startswith("2027-03")]) == 1


def test_mudanca_de_curva_preserva_historico_e_segue_a_nova_regra(client, consulta):
    cid = cliente(client, "1", 500)                          # A: jan, mar, mai, jul, set, nov
    jan, mar = todas(consulta, cid)[:2]
    editar(client, jan["id"], status="realizada")             # concluída antes da data: realizada hoje
    editar(client, mar["id"], hora="10:00")                   # ajustada pelo usuário
    mudar_valor(client, cid, "1", 200)                        # vira B
    linhas = todas(consulta, cid)
    por_id = {v["id"]: v for v in linhas}
    assert por_id[jan["id"]]["status"] == "realizada" and por_id[jan["id"]]["curva"] == "A"
    assert por_id[mar["id"]]["ajustada"] is True and por_id[mar["id"]]["hora"] == "10:00"
    pres = [v["competencia"] for v in linhas if v["tipo"] == "presencial"]
    assert pres == ["2027-01", "2027-03", "2027-04", "2027-07", "2027-10"]   # mai/set/nov da curva A saíram
    assert [v["competencia"] for v in linhas if v["tipo"] == "whatsapp"] == \
           ["2027-02", "2027-03", "2027-05", "2027-06", "2027-08", "2027-09", "2027-11"]
    assert all(v["curva"] == "B" for v in linhas if v["id"] not in (jan["id"], mar["id"]))


def test_mudanca_de_curva_pelas_faixas_da_curva_abc(client, consulta):
    cid = cliente(client, "1", 500)                          # A
    faixas = [{"classificacao": "A+", "minimo": "400,00", "maximo": ""},
              {"classificacao": "A", "minimo": "180,00", "maximo": "399,99"},
              {"classificacao": "B", "minimo": "100,00", "maximo": "179,99"},
              {"classificacao": "C", "minimo": "0,00", "maximo": "99,99"}]
    assert client.put("/api/configuracoes/curva-abc", json={"faixas": faixas}).status_code == 200
    assert len(todas(consulta, cid, tipo="presencial", curva="A+")) == 12


def test_importacao_que_muda_a_curva_regera_as_tarefas(client, consulta):
    from apoio_importacao import corpo_duas, enviar_arquivo, xlsx

    def importar(valor):
        cli = enviar_arquivo(client, xlsx([["Código", "Razão Social", "CNPJ", "CEP"],
                                           [1, "Alfa", "11222333000181", "03167000"]]), "clientes.xlsx", "clientes")
        con = enviar_arquivo(client, xlsx([["Documento Cliente", "Nº Contrato", "Valor Mensal"],
                                           ["11222333000181", "C-1", valor]]), "contratos.xlsx", "contratos")
        r = client.post("/api/importacao/confirmar", json=corpo_duas(cli, con, chave="cnpj"))
        assert r.status_code == 200, r.json
        return r.json

    feito = importar(500)                                   # A
    cid = consulta("SELECT id FROM clientes")[0][0]
    assert feito["visitas"]["criadas"] == 6
    feito = importar(50)                                    # vira C
    assert (feito["visitas"]["removidas"], feito["visitas"]["criadas"]) == (6, 6)
    assert [v["tipo"] for v in todas(consulta, cid)] == ["homio"] * 6


# ----------------------------------------------------------------------------- configuração das regras

def test_regras_configuraveis(client, consulta):
    leste_c = cliente(client, "1", 50)
    centro_b = cliente(client, "2", 200, cep=CEP_CENTRO)
    c = config_oficial(client)
    regras = [r for r in c["regras"] if r["curva"] != "C"]   # tira a regra de C da Zona Leste
    regras.append({"regiao1": "centro", "curva": "B", "tipo": "presencial", "meses": [6, "12"]})
    tipos = {**c["tipos"], "homio": {"rotulo": "Ação HOMIO", "descricao": "Descrição definida pelo usuário"}}
    d = salvar_config(client, regras=regras, tipos=tipos, dia_util="2")
    assert d["regras_oficiais"] is False and d["tipos"]["homio"]["descricao"] == "Descrição definida pelo usuário"
    assert d["sincronizacao"]["removidas"] == 6               # tarefas HOMIO futuras do cliente C
    assert todas(consulta, leste_c) == []
    datas = [v["data"] for v in todas(consulta, centro_b)]
    assert datas == ["2026-12-08", "2027-06-02"]              # dezembro (2º dia útil já passou -> hoje) e junho


def test_dia_util_remarca_so_as_nao_tocadas(client, consulta):
    cid = cliente(client, "1", 500)
    jan, mar = todas(consulta, cid)[:2]
    editar(client, mar["id"], data="2027-03-10")              # ajustada
    salvar_config(client, dia_util=3)
    linhas = {v["id"]: v["data"] for v in todas(consulta, cid)}
    assert linhas[jan["id"]] == "2027-01-06"                 # 3º dia útil de janeiro (01/01 é feriado)
    assert linhas[mar["id"]] == "2027-03-10"


def test_validacao_da_configuracao(client):
    c = config_oficial(client)
    ruins = [{"regiao1": "", "curva": "A", "tipo": "presencial", "meses": [1]},
             {"regiao1": "Zona Sul", "curva": "X", "tipo": "presencial", "meses": [1]},
             {"regiao1": "Zona Sul", "curva": "A", "tipo": "email", "meses": [1]},
             {"regiao1": "Zona Sul", "curva": "A", "tipo": "presencial", "meses": []},
             {"regiao1": "Zona Sul", "curva": "B", "tipo": "presencial", "meses": [13]},
             {"regiao1": "Zona Leste", "curva": "A", "tipo": "presencial", "meses": [2]},
             {"regiao1": "zona  leste", "curva": "A", "tipo": "presencial", "meses": [4]}]
    r = client.put("/api/configuracoes/visitas", json={"tipos": c["tipos"], "regras": ruins, "dia_util": 0,
                                                      "horizonte_meses": 30, "dias_proximas": 7})
    assert r.status_code == 400
    assert set(r.json["campos"]) == {"regra.0", "regra.1", "regra.2", "regra.3", "regra.4", "regra.6",
                                     "dia_util", "horizonte_meses"}
    assert "repetida" in r.json["campos"]["regra.6"]
    assert config_oficial(client)["regras_oficiais"] is True  # nada foi gravado


# ----------------------------------------------------------------------------- cadastro, status e histórico

def test_cadastro_manual(client):
    cid = cliente(client, "1", vendedor="Bruno")
    v = nova(client, cid, "2026-12-15", hora="09:30", vendedor="Bruno", tipo="whatsapp", observacoes="Retorno")["visita"]
    assert (v["cliente_id"], v["data"], v["hora"], v["vendedor"], v["status"], v["origem"], v["tipo"]) == \
           (cid, "2026-12-15", "09:30", "Bruno", "agendada", "manual", "whatsapp")
    assert (v["simbolo"], v["tipo_rotulo"]) == ("◆", "Contato por WhatsApp")
    lista = client.get("/api/visitas?de=2026-12-01&ate=2026-12-31&tipo=whatsapp").json["visitas"]
    assert [x["id"] for x in lista] == [v["id"]]
    assert client.get("/api/visitas?de=2026-12-01&ate=2026-12-31&tipo=homio").json["visitas"] == []


def test_validacoes_do_cadastro(client):
    cid = cliente(client, "1")
    r = client.post("/api/visitas", json={"cliente_id": 999999, "data": "2026-13-40", "hora": "25:00", "status": "x",
                                          "tipo": "email"})
    assert r.status_code == 400
    assert set(r.json["campos"]) >= {"cliente_id", "data", "hora", "status", "tipo"}
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": "2026-12-20", "status": "realizada"})
    assert r.status_code == 400 and "futura" in r.json["campos"]["status"]


def test_so_visita_presencial_atualiza_a_ultima_visita(client, consulta):
    cid = cliente(client, "1", 200)                          # B: presencial + WhatsApp
    w = nova(client, cid, "2026-12-02", tipo="whatsapp")["visita"]
    h = nova(client, cid, "2026-12-03", tipo="homio")["visita"]
    a = nova(client, cid, "2026-12-01")["visita"]
    b = nova(client, cid, "2026-12-04")["visita"]
    editar(client, w["id"], status="realizada")
    editar(client, h["id"], status="realizada")
    editar(client, a["id"], status="cancelada")
    editar(client, b["id"], status="nao_realizada")
    assert ficha(client, cid)["ultima_visita_realizada"] is None
    c = nova(client, cid, "2026-12-05")["visita"]
    d = editar(client, c["id"], status="realizada")              # finalizada hoje (08/12), agendada para 05/12
    assert d["visita"]["realizada_em"] == "2026-12-08" and d["cliente"]["ultima_visita_realizada"] == "2026-12-08"
    assert d["visita"]["data"] == "2026-12-05"                      # a data agendada não muda
    assert consulta("SELECT ultima_visita_realizada FROM clientes WHERE id = %s", (cid,))[0][0] == "2026-12-08"
    # visita automática de janeiro concluída antes da data: realização = hoje
    jan = todas(consulta, cid, tipo="presencial", competencia="2027-01")[0]
    assert editar(client, jan["id"], status="realizada")["cliente"]["ultima_visita_realizada"] == "2026-12-08"


def test_data_de_realizacao_informada(client):
    cid = cliente(client, "1")
    v = nova(client, cid, "2026-12-07")["visita"]
    r = client.put(f"/api/visitas/{v['id']}?resumo=1", json={"status": "realizada", "realizada_em": "2026-12-30"})
    assert r.status_code == 400 and "futura" in r.json["campos"]["realizada_em"]
    d = editar(client, v["id"], status="realizada", realizada_em="2026-12-06")
    assert d["cliente"]["ultima_visita_realizada"] == "2026-12-06"


def test_tarefa_realizada_nao_e_alterada_nem_apagada(client, consulta):
    cid = cliente(client, "1")
    v = nova(client, cid, "2026-12-02", status="realizada", observacoes="ok")["visita"]
    for mudanca in ({"status": "cancelada"}, {"data": "2026-12-03"}, {"vendedor": "Outro"}, {"tipo": "homio"}):
        r = client.put(f"/api/visitas/{v['id']}", json=mudanca)
        assert r.status_code == 409 and "não pode ser alterada" in r.json["erro"]
    assert editar(client, v["id"], observacoes="ok — retorno")["visita"]["observacoes"].endswith("retorno")
    r = client.delete(f"/api/visitas/{v['id']}")                   # tarefa realizada é histórico: não é excluída
    assert r.status_code == 409 and consulta("SELECT id FROM visitas WHERE id = %s", (v["id"],))
    nova(client, cid, "2026-12-07", status="realizada")
    assert [h["data"] for h in ficha(client, cid)["historico"]] == ["2026-12-07", "2026-12-02"]


def test_automatica_concluida_ou_cancelada_fica_no_historico_e_nao_volta(client, consulta):
    cid = cliente(client, "1", 1500)
    dez, jan = todas(consulta, cid)[:2]
    editar(client, dez["id"], status="realizada")
    editar(client, jan["id"], status="cancelada")
    mudar_valor(client, cid, "1", 50)                        # vira C: só HOMIO
    linhas = todas(consulta, cid)
    assert [(v["id"], v["status"]) for v in linhas if v["tipo"] == "presencial"] == \
           [(dez["id"], "realizada"), (jan["id"], "cancelada")]
    mudar_valor(client, cid, "1", 1500)                      # volta a A+: dez e jan não são recriados
    pres = todas(consulta, cid, tipo="presencial")
    assert len(pres) == 12 and len({v["competencia"] for v in pres}) == 12


def test_automatica_editada_fica_ajustada(client, consulta):
    cid = cliente(client, "1", 1500)
    fev = todas(consulta, cid, competencia="2027-02")[0]
    d = editar(client, fev["id"], data="2027-02-10", vendedor="Bruno")
    assert d["visita"]["ajustada"] is True and d["visita"]["origem"] == "automatica"
    mudar_valor(client, cid, "1", 50)                        # vira C: a ajustada não é retirada
    assert todas(consulta, cid, id=fev["id"])[0]["data"] == "2027-02-10"


def test_cliente_da_tarefa_nao_pode_ser_trocado(client):
    a, b = cliente(client, "1"), cliente(client, "2")
    v = nova(client, a, "2026-12-20")["visita"]
    r = client.put(f"/api/visitas/{v['id']}", json={"cliente_id": b})
    assert r.status_code == 400 and "não pode ser trocado" in r.json["erro"]


# ----------------------------------------------------------------------------- alertas e ficha

def test_alertas(client):
    salvar_config(client, dias_proximas=10, meses_sem_visita=3)
    ap = cliente(client, "1", 1500)                          # A+ nunca visitado: visita prevista em nov/2026
    a_ok = cliente(client, "2", 500)
    a_atras = cliente(client, "3", 500)
    centro = cliente(client, "4", 1500, cep=CEP_CENTRO)      # sem regra: não entra em "fora do intervalo"
    b_antigo = cliente(client, "5", 200)
    nova(client, a_ok, "2026-11-10", status="realizada")
    nova(client, a_atras, "2026-09-10", status="realizada")
    nova(client, b_antigo, "2026-07-01", status="realizada")
    nova(client, b_antigo, "2026-12-01")                     # atrasada
    a = client.get("/api/visitas/alertas").json
    assert [v["data"] for v in a["atrasadas"]] == ["2026-12-01"] and a["total_atrasadas"] == 1
    assert {v["cliente_id"] for v in a["proximas"]} == {ap}  # A+ de dezembro (hoje)
    assert [c["cliente_id"] for c in a["sem_visita"]] == [b_antigo]
    fora = {c["cliente_id"]: c["mes_esperado"] for c in a["fora_intervalo"]}
    assert fora == {ap: "2026-11", a_atras: "2026-11"}
    assert a["fora_intervalo"][0]["cliente_id"] == ap        # A+ primeiro
    assert centro not in fora


def test_ficha_do_cliente(client):
    cid = cliente(client, "1", 200, vendedor="Carla")
    f = ficha(client, cid)
    assert (f["curva_atual"], f["regiao1"], f["ultima_visita_realizada"]) == ("B", "Zona Leste", None)
    assert [(r["tipo"], r["meses"]) for r in f["regras"]] == [("presencial", [1, 4, 7, 10]),
                                                              ("whatsapp", [2, 3, 5, 6, 8, 9, 11])]
    assert f["proxima_visita"]["data"] == "2027-01-04" and f["proxima_visita"]["tipo"] == "presencial"
    assert f["proxima_tarefa"]["data"] == "2027-01-04"
    assert f["automatico_ativo"] is True and f["fora_do_intervalo"] is True and f["mes_esperado"] == "2026-10"
    nova(client, cid, "2026-12-01", status="realizada", vendedor="Carla", observacoes="Primeira visita")
    f = ficha(client, cid)
    assert f["ultima_visita_realizada"] == "2026-12-01" and f["fora_do_intervalo"] is False
    h = [x for x in f["historico"] if x["status"] == "realizada"][0]
    assert (h["data"], h["vendedor"], h["status_rotulo"], h["observacoes"], h["tipo_rotulo"]) == \
           ("2026-12-01", "Carla", "Realizada", "Primeira visita", "Visita presencial")


def test_exclusao_do_cliente_continua_funcionando(client, consulta):
    cid = cliente(client, "1", 1500)
    nova(client, cid, "2026-12-01", status="realizada")
    assert client.delete(f"/api/clientes/{cid}").status_code == 200
    assert consulta("SELECT COUNT(*) FROM visitas")[0][0] == 0


def test_dia_util_ignora_fim_de_semana_e_feriados_nacionais():
    assert visitas._pascoa(2027) == date(2027, 3, 28) and visitas._pascoa(2026) == date(2026, 4, 5)
    assert visitas.dia_util(2027, 1, 1) == date(2027, 1, 4)     # 01/01 feriado, 02 e 03 fim de semana
    assert visitas.dia_util(2026, 4, 3) == date(2026, 4, 6)     # 03/04/2026 é Sexta-feira Santa
    assert visitas.dia_util(2027, 11, 2) == date(2027, 11, 3)   # 02/11 Finados
    assert visitas.dia_util(2027, 2, 30) == date(2027, 2, 26)   # mês com menos dias úteis: último dia útil


# --------------------------------------------------------------------------- finalização pelo calendário (rodada 31)

@pytest.mark.parametrize("agendada", ["2026-12-20", "2026-12-08", "2026-12-01"])   # futura, do dia, atrasada
def test_finalizar_grava_momento_real_e_usuario_sem_mudar_o_agendamento(app, client, consulta, monkeypatch, agendada):
    from datetime import datetime
    app.config["USUARIO_LOCAL"] = "vendedor@empresa.com"          # usuário da sessão (sem login no teste)
    cid = cliente(client, "1")
    v = nova(client, cid, agendada, hora="14:00")["visita"]
    instante = datetime(2026, 12, 8, 14, 35, 12, tzinfo=visitas.FUSO_BRASILIA)
    monkeypatch.setattr(visitas, "agora", lambda: instante)
    r = client.put(f"/api/visitas/{v['id']}?resumo=1", json={"status": "realizada"})
    assert r.status_code == 200, r.json
    f = r.json["visita"]
    assert (f["data"], f["hora"]) == (agendada, "14:00")                          # agendamento preservado
    assert f["status"] == "realizada" and f["realizada_em"] == "2026-12-08"
    assert f["finalizada_em"] == "2026-12-08T14:35:12-03:00"                       # horário real, com fuso
    assert f["finalizada_por"] == "vendedor@empresa.com"
    assert r.json["cliente"]["ultima_visita_realizada"] == "2026-12-08"
    banco = consulta("SELECT data, hora, status, finalizada_em, finalizada_por FROM visitas WHERE id = %s", (v["id"],))[0]
    assert tuple(banco) == (agendada, "14:00", "realizada", "2026-12-08T14:35:12-03:00", "vendedor@empresa.com")
    # sai das pendentes e aparece nas finalizadas
    assert v["id"] not in [x["id"] for x in client.get("/api/visitas?status=agendada").json["visitas"]]
    assert v["id"] in [x["id"] for x in client.get("/api/visitas?status=realizada").json["visitas"]]


def test_horario_do_navegador_e_ignorado(client, monkeypatch):
    cid = cliente(client, "1")
    v = nova(client, cid, "2026-12-20")["visita"]
    r = client.put(f"/api/visitas/{v['id']}", json={"status": "realizada", "finalizada_em": "2030-01-01T00:00:00",
                                                    "finalizada_por": "outra@pessoa.com"})
    f = r.json["visita"]
    assert f["finalizada_em"].startswith("2026-12-08T") and f["finalizada_por"] != "outra@pessoa.com"


def test_hoje_usa_horario_de_brasilia(monkeypatch):
    from datetime import datetime, timezone as tz
    import clientes.visitas as m

    class Relogio(datetime):
        @classmethod
        def now(cls, tzinfo=None):                                 # 01:30 UTC de 17/12 = 22:30 de 16/12 em Brasília
            return datetime(2026, 12, 17, 1, 30, tzinfo=tz.utc).astimezone(tzinfo)
    monkeypatch.setattr(m, "datetime", Relogio)
    monkeypatch.undo()                                             # desfaz o dia fixo do arquivo só para este teste
    monkeypatch.setattr(m, "datetime", Relogio)
    assert m.hoje().isoformat() == "2026-12-16"
