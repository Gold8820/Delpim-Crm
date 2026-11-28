"""Perfil comercial de ponta a ponta: importação → classificação → filtros → edição manual → reimportação."""
from test_importacao_automatica import CAB_CLIENTES, CAB_CONTRATOS, cnpj, etapa, linha_cliente, linha_contrato

CLIENTES = [  # (n, razão social, nome fantasia, bairro, cidade, ramo)  — CEP em CEPS
    (1, "A M DO NASCIMENTO ADEGA * ADEGA PRONTO SOCORRO LOJA 1", "ADEGA PRONTO SOCORRO LOJA 1 * CONTABILIDADE DETECTA",
     "Penha", "São Paulo", "ADEGA"),
    (2, "(INATIVO) HORTIFRUTI ALEXANDRINO LUCIANA MARCOS FREIRE * CONTABILIDADE BATISTA", "", "Parque da Mooca",
     "São Paulo", ""),
    (3, "REVENDA ALESSANDRO * REVENDA CONTABILIDADE NAO UTILIZA", "", "Tatuapé", "São Paulo", ""),
    (4, "MERCADO MINI PRECO (NORDESTE LJ2) * CONTABILIDADE SOLICITAR CONTATO", "", "Cidade Jardim Cumbica",
     "Guarulhos", "MERCADO"),
    (5, "(CONTABILIDADE BATISTA UNIPESSOAL LTDA", "CONTABILIDADE BATISTA", "Penha", "São Paulo", "CONTABILIDADE"),
    (6, "DIOGO DA SILVA ALMEIDA COSTA", "", "Vila Nhocune", "São Paulo", ""),
    (7, "(SEM CONTRATO) 4U WINE LTDA * ADEGA VINHOS 4U WINE", "(SEM CONTRATO) ADEGA VINHOS 4U WINE", "Itaquera",
     "São Paulo", ""),
    (8, "(INATIVO) HORTIFRUTI GIANETTI (SERGIO) * CONTABILIDADE BATISTA", "", "Penha", "São Paulo", ""),
    (9, "(INATIVO) ROUPA DB KIDS MODA INFANTIL CONTABILIDADE 11 97326-5156* ROUPA DB KIDS MODA INFANTIL", "",
     "Jardim da Conquista (Zona Leste)", "São Paulo", ""),
]


# Região 1 = tabela oficial por CEP: 03634 Zn Leste 7 (Penha), 03164 Zn Leste 2, 03310 Zn Leste 4,
# 07171 Guarulhos – SP, 08200 Zn Leste 12; 6 sem CEP e 9 com CEP fora da tabela ficam sem Região 1.
CEPS = {1: "03634-000", 2: "03164-000", 3: "03310-000", 4: "07171-010", 5: "03634-010", 6: "", 7: "08200-100",
        8: "03634-020", 9: "97650-000"}


def linhas_clientes(mudar=None):
    mudar = mudar or {}
    out = []
    for n, razao, fantasia, bairro, cidade, ramo in CLIENTES:
        out.append(linha_cliente(n, cnpj(n), **{"Razão Social": razao, "Nome Fantasia": fantasia, "Bairro": bairro,
                                               "Cidade": cidade, "Ramo Atividade": ramo, "CEP": CEPS[n],
                                               **mudar.get(n, {})}))
    return out


def importar(client):
    _, _, feito_c = etapa(client, "clientes", CAB_CLIENTES, linhas_clientes())
    _, _, feito_k = etapa(client, "contratos", CAB_CONTRATOS,
                          [linha_contrato("100", cnpj(1)), linha_contrato("200", cnpj(2)), linha_contrato("300", cnpj(5))])
    return feito_c, feito_k


def lista(client, **filtros):
    res = client.get("/api/clientes", query_string={"por_pagina": 200, **filtros})
    assert res.status_code == 200, res.json
    return res.json


def por_doc(client):
    return {c["cnpj"].replace(".", "").replace("/", "").replace("-", ""): c for c in lista(client)["clientes"]}


def test_importacao_classifica_e_relata_duvidas(client, consulta):
    feito_c, feito_k = importar(client)
    assert feito_k["perfil"]["processados"] == 9
    c = por_doc(client)
    a = c[cnpj(1)]
    assert (a["tipo_cadastro"], a["escritorio_contabil"], a["regiao1"], a["regiao2"],
            a["situacao_contratual"]) == ("Cliente", "CONTABILIDADE DETECTA", "Zn Leste 7", "Penha", "Contratado")
    assert a["regiao_cep"] == {"prefixo": "03634", "regiao": "Zn Leste 7",       # bairros atendidos: complemento
                               "bairros_atendidos": "PENHA – Penha / Vila Esperança /Vila Ré / Cidade A. E. Carvalho"}
    assert "situacao_contabil" not in a and "segmento_nome" not in a       # campos removidos não aparecem na API
    # salvo nos campos do banco (não só calculado na tela)
    assert tuple(consulta("SELECT escritorio_contabil, regiao1, perfil_auto->>'escritorio_contabil' FROM clientes "
                          "WHERE cnpj = %s", (cnpj(1),))[0].values()) == ("CONTABILIDADE DETECTA", "Zn Leste 7", "CONTABILIDADE DETECTA")
    assert a["razao_social"].startswith("A M DO NASCIMENTO")        # o nome original não é alterado
    assert c[cnpj(2)]["tipo_cadastro"] == "Ex-cliente" and c[cnpj(2)]["razao_social"].startswith("(INATIVO)")
    assert c[cnpj(2)]["regiao2"] == "Parque da Mooca" and c[cnpj(2)]["situacao_contratual"] == "Contratado"
    assert c[cnpj(3)]["tipo_cadastro"] == "Revenda" and c[cnpj(3)]["escritorio_contabil"] is None
    m = c[cnpj(4)]
    assert m["escritorio_contabil"] is None and m["segmento"] == "MERCADO"   # ramo de atividade da planilha
    assert m["regiao1"] == "Guarulhos – SP" and m["regiao2"] == "Cidade Jardim Cumbica"   # nome exato da tabela
    assert m["tipo_cadastro"] == "Cliente" and m["situacao_contratual"] == "Cliente sem contrato"
    assert c[cnpj(5)]["tipo_cadastro"] == "Contabilidade" and c[cnpj(5)]["escritorio_contabil"] is None
    assert c[cnpj(6)]["tipo_cadastro"] == "Cliente" and c[cnpj(6)]["regiao1"] is None     # sem CEP
    assert c[cnpj(6)]["regiao2"] == "Vila Nhocune"                         # a Região 2 não copia a Região 1
    assert c[cnpj(7)]["regiao1"] == "Zn Leste 12" and c[cnpj(2)]["regiao1"] == "Zn Leste 2"
    assert c[cnpj(7)]["tipo_cadastro"] == "Cliente" and c[cnpj(7)]["situacao_contratual"] == "Cliente sem contrato"
    # CEP fora da tabela: sem Região 1, mesmo com "(Zona Leste)" escrito no bairro (nada de zona genérica)
    assert c[cnpj(9)]["regiao1"] is None and c[cnpj(9)]["regiao_cep"] is None
    assert c[cnpj(9)]["escritorio_contabil"] is None
    duvidas = feito_k["perfil"]["duvidas"]
    assert [(d["documento"].replace(".", "").replace("/", "").replace("-", ""), d["campo"]) for d in duvidas] == [
        (cnpj(9), "Escritório de contabilidade")]


def test_filtros_combinados(client):
    importar(client)
    docs = lambda r: sorted(x["cnpj"].replace(".", "").replace("/", "").replace("-", "") for x in r["clientes"])
    assert docs(lista(client, tipo_cadastro="Revenda", regiao1="Zn Leste 4")) == [cnpj(3)]
    assert docs(lista(client, regiao1="Zn Leste 7")) == sorted([cnpj(1), cnpj(5), cnpj(8)])
    assert docs(lista(client, regiao1="Zn Leste 7", regiao2="Penha", contrato="sim")) == sorted([cnpj(1), cnpj(5)])
    assert docs(lista(client, regiao1="Guarulhos – SP")) == [cnpj(4)]
    assert docs(lista(client, regiao1="Zn Leste")) == []        # filtro pelo nome exato, não por zona genérica
    assert docs(lista(client, contrato="nao")) == sorted(cnpj(n) for n in (3, 4, 6, 7, 8, 9))
    assert docs(lista(client, tipo_cadastro="Ex-cliente", escritorio_contabil="contabilidade batista")) == \
        sorted([cnpj(2), cnpj(8)])
    assert docs(lista(client, segmento="ADEGA")) == [cnpj(1)]                 # Ramo de atividade
    assert docs(lista(client, segmento="mercado", regiao1="Zn Leste 7")) == []      # combinado com outro filtro
    assert docs(lista(client, regiao2="Penha", contrato="sim")) == sorted([cnpj(1), cnpj(5)])
    assert docs(lista(client, pendente="regiao1")) == sorted([cnpj(6), cnpj(9)])   # sem CEP / CEP fora da tabela
    assert cnpj(9) in docs(lista(client, pendente="contabilidade"))
    meta = client.get("/api/meta").json["perfil"]
    assert "CONTABILIDADE BATISTA" in meta["opcoes"]["escritorio_contabil"]
    assert meta["opcoes"]["regiao1"] == meta["regioes_cep"]           # filtro = lista completa da tabela de CEP
    assert "Revenda" in meta["tipos"] and len(meta["regioes_cep"]) == 81 and "Centro 1" in meta["regioes_cep"]


def test_filtro_de_regiao_usa_a_classificacao_do_cadastro(client, consulta):
    """Filtros de Região 1: todas as regiões da tabela, filtragem pelo valor gravado, combinação com outros filtros."""
    from clientes import perfil
    docs = lambda r: sorted(x["cnpj"].replace(".", "").replace("/", "").replace("-", "") for x in r["clientes"])
    cab = CAB_CLIENTES + ["Vendedor"]
    vendedores = {1: "Ana", 2: "Bruno", 3: "Ana", 4: "Ana", 5: "Bruno", 6: "Ana", 7: "Ana", 8: "Bruno", 9: ""}
    # 6 e 7 no Centro 1 (Sé e República); os demais como em CEPS
    mudar = {6: {"CEP": "01001-000"}, 7: {"CEP": "01002-000"}}
    linhas = [l + [vendedores[i + 1]] for i, l in enumerate(linhas_clientes(mudar))]
    etapa(client, "clientes", cab, linhas, nome="clientes-vendedor.xls", salvar_padrao=False)

    # 1) todas as regiões da tabela aparecem no filtro (capital primeiro, depois municípios); nada de zona genérica
    meta = client.get("/api/meta").json["perfil"]
    opcoes = meta["opcoes"]["regiao1"]
    assert len(opcoes) == 81 and set(opcoes) == set(perfil.REGIOES_CEP)
    assert opcoes[:7] == ["Centro 1", "Centro 2", "Centro 3", "Centro 4", "Centro 5", "Centro 6", "Zn Leste 1"]
    assert opcoes.index("Zn Leste 9") < opcoes.index("Zn Leste 10") < opcoes.index("Zn Sul 8") < opcoes.index("Arujá – SP")
    assert not {"Zona Leste", "Zona Norte", "Zona Sul", "Zona Oeste", "Centro"} & set(opcoes)

    # 2) cada região traz só os clientes gravados com ela (valor salvo no cadastro, conferido no banco)
    def gravados(regiao):
        return sorted(r[0] for r in consulta("SELECT cnpj FROM clientes WHERE regiao1 = %s", (regiao,)))
    for regiao, esperado in (("Centro 1", [6, 7]), ("Zn Leste 7", [1, 5, 8]), ("Guarulhos – SP", [4])):
        assert docs(lista(client, regiao1=regiao)) == gravados(regiao) == sorted(cnpj(n) for n in esperado), regiao
    assert docs(lista(client, regiao1="Centro 2")) == []
    assert docs(lista(client, regiao1="__vazio__")) == [cnpj(9)]             # sem Região 1 (CEP fora da tabela)

    # 3) combinado com Ramo de atividade, vendedor e tipo de cliente (E: nenhum anula o outro)
    assert docs(lista(client, regiao1="Zn Leste 7", vendedor="Bruno")) == sorted([cnpj(5), cnpj(8)])
    assert docs(lista(client, regiao1="Zn Leste 7", vendedor="Bruno", tipo_cadastro="Ex-cliente")) == [cnpj(8)]
    assert docs(lista(client, regiao1="Zn Leste 7", segmento="ADEGA")) == [cnpj(1)]
    assert docs(lista(client, regiao1="Zn Leste 7", segmento="ADEGA", vendedor="Bruno")) == []
    assert docs(lista(client, regiao1="Guarulhos – SP", segmento="MERCADO", vendedor="Ana", tipo_cadastro="Cliente")) == [cnpj(4)]
    assert docs(lista(client, regiao1="Centro 1", tipo_cadastro="Cliente", vendedor="Ana")) == sorted([cnpj(6), cnpj(7)])
    # 4) sem filtros: todos de volta
    assert len(lista(client)["clientes"]) == 9


def test_classificacao_antiga_por_zona_some_dos_filtros_e_pede_reclassificacao(client, consulta):
    """Banco com a Região 1 gravada pela regra antiga (zonas): as zonas não viram opção de filtro, o aviso
    "Classificar agora" aparece e, depois de reclassificar, o filtro encontra os clientes pela região nova."""
    importar(client)
    consulta("UPDATE clientes SET regiao1 = 'Zona Leste', perfil_auto = (perfil_auto - 'regiao1_cep') "
             "|| '{\"regiao1\": \"Zona Leste\"}'::jsonb")
    meta = client.get("/api/meta").json["perfil"]
    assert meta["nunca_classificados"] == 9 and "Zona Leste" not in meta["opcoes"]["regiao1"]
    assert lista(client, regiao1="Zn Leste 7")["clientes"] == []          # ainda não gravado
    client.post("/api/perfil/reclassificar")
    meta = client.get("/api/meta").json["perfil"]
    assert meta["nunca_classificados"] == 0
    assert len(lista(client, regiao1="Zn Leste 7")["clientes"]) == 3
    assert lista(client, regiao1="Zona Leste")["clientes"] == []


def test_regiao_manual_fora_da_tabela_continua_no_filtro(client):
    importar(client)
    cid = por_doc(client)[cnpj(6)]["id"]
    atual = client.get(f"/api/clientes/{cid}").json
    corpo = {k: atual[k] for k in ("codigo", "razao_social", "nome_fantasia", "cnpj", "cidade", "bairro")}
    assert client.put(f"/api/clientes/{cid}", json={**corpo, "perfil": {"regiao1": "Rota Especial"}}).status_code == 200
    opcoes = client.get("/api/meta").json["perfil"]["opcoes"]["regiao1"]
    assert opcoes[-1] == "Rota Especial" and len(opcoes) == 82
    assert [c["id"] for c in lista(client, regiao1="Rota Especial")["clientes"]] == [cid]


def test_edicao_manual_preservada_na_reimportacao(client):
    importar(client)
    c = por_doc(client)
    cid = c[cnpj(6)]["id"]
    atual = client.get(f"/api/clientes/{cid}").json
    corpo = {**{k: atual[k] for k in ("codigo", "razao_social", "nome_fantasia", "cnpj", "cidade", "bairro")},
             "vendedor": "Carla", "perfil": {"tipo_cadastro": "Revenda", "regiao1": "Zona Leste", "regiao2": "Penha"}}
    r = client.put(f"/api/clientes/{cid}", json=corpo)
    assert r.status_code == 200, r.json
    assert (r.json["tipo_cadastro"], r.json["regiao1"], r.json["regiao2"], r.json["vendedor"]) == \
        ("Revenda", "Zona Leste", "Penha", "Carla")
    assert set(r.json["perfil_manual"]) == {"tipo_cadastro", "regiao1", "regiao2"}
    assert client.put(f"/api/clientes/{cid}", json={**corpo, "perfil": {"tipo_cadastro": "Qualquer"}}).status_code == 400

    # reimportação: a planilha não tem informação nova para esses campos nem coluna de vendedor → nada muda
    importar(client)
    d = client.get(f"/api/clientes/{cid}").json
    assert (d["tipo_cadastro"], d["regiao1"], d["regiao2"], d["vendedor"]) == ("Revenda", "Zona Leste", "Penha", "Carla")
    # o nome passou a ter (INATIVO): informação nova substitui o tipo manual; a região manual continua
    etapa(client, "clientes", CAB_CLIENTES, linhas_clientes({6: {"Razão Social": "(INATIVO) DIOGO DA SILVA ALMEIDA COSTA"}}))
    d = client.get(f"/api/clientes/{cid}").json
    assert (d["tipo_cadastro"], d["regiao1"]) == ("Ex-cliente", "Zona Leste")
    # CEP fora da tabela cadastrado: sem correspondência, a Região 1 manual não é sobrescrita
    etapa(client, "clientes", CAB_CLIENTES, linhas_clientes({6: {"CEP": "97650-000"}}))
    assert client.get(f"/api/clientes/{cid}").json["regiao1"] == "Zona Leste"


def test_regiao1_manual_e_mudanca_de_cep(client, consulta):
    importar(client)
    cid = por_doc(client)[cnpj(1)]["id"]
    atual = client.get(f"/api/clientes/{cid}").json
    campos = ("codigo", "razao_social", "nome_fantasia", "cnpj", "cidade", "bairro", "cep")
    corpo = {k: atual[k] for k in campos}
    # edição manual da Região 1 (valor diferente da tabela) é preservada na reimportação com o mesmo CEP
    r = client.put(f"/api/clientes/{cid}", json={**corpo, "perfil": {"regiao1": "Zn Leste 8"}})
    assert r.status_code == 200 and r.json["regiao1"] == "Zn Leste 8" and "regiao1" in r.json["perfil_manual"]
    importar(client)
    assert client.get(f"/api/clientes/{cid}").json["regiao1"] == "Zn Leste 8"
    # o CEP do cliente mudou para outro prefixo da tabela: a nova classificação substitui
    r = client.put(f"/api/clientes/{cid}", json={**corpo, "cep": "01001-000"})
    assert r.status_code == 200 and r.json["regiao1"] == "Centro 1" and "regiao1" not in r.json["perfil_manual"]
    assert r.json["regiao2"] == "Penha"                                  # a Região 2 continua o bairro
    # novo cadastro manual: a Região 1 vem do CEP
    novo = client.post("/api/clientes", json={"codigo": "N-1", "razao_social": "MERCADO NOVO LTDA",
                                              "cnpj": "11.222.333/0001-81", "cep": "07171-010", "bairro": "Cumbica",
                                              "cidade": "Guarulhos"})
    assert novo.status_code == 201, novo.json
    assert (novo.json["regiao1"], novo.json["regiao2"]) == ("Guarulhos – SP", "Cumbica")
    # a classificação antiga por zona (antes da tabela de CEP) é substituída quando não é manual
    consulta("UPDATE clientes SET regiao1 = 'Zona Leste', perfil_auto = perfil_auto - 'regiao1_cep' "
             "|| '{\"regiao1\": \"Zona Leste\"}'::jsonb WHERE cnpj = %s", (cnpj(3),))
    client.post("/api/perfil/reclassificar")
    assert por_doc(client)[cnpj(3)]["regiao1"] == "Zn Leste 4"


def test_consulta_de_cep_e_tabela(client):
    r = client.get("/api/regioes/cep", query_string={"cep": "03726-000"}).json
    assert r["encontrado"] and r["regiao"] == "Zn Leste 8" and r["prefixo"] == "03726" and r["bairros_atendidos"]
    assert client.get("/api/regioes/cep", query_string={"cep": "97650000"}).json == {"cep_valido": True,
                                                                                     "encontrado": False}
    assert client.get("/api/regioes/cep", query_string={"cep": "123"}).json["cep_valido"] is False


def test_vendedor_da_planilha_e_em_lote(client):
    cab = CAB_CLIENTES + ["Vendedor"]
    linhas = [l + (["Marcos"] if i == 0 else [""]) for i, l in enumerate(linhas_clientes())]
    etapa(client, "clientes", cab, linhas, nome="clientes-vendedor.xls", salvar_padrao=False)
    c = por_doc(client)
    assert c[cnpj(1)]["vendedor"] == "Marcos" and c[cnpj(2)]["vendedor"] is None

    sem_filtro = client.post("/api/clientes/vendedor-em-lote", json={"filtros": {}, "vendedor": "Ana"})
    assert sem_filtro.status_code == 400
    r = client.post("/api/clientes/vendedor-em-lote", json={"filtros": {"regiao2": "Penha"}, "vendedor": "Ana"})
    assert r.status_code == 200 and r.json["alterados"] == 3
    assert {x["vendedor"] for x in lista(client, vendedor="Ana")["clientes"]} == {"Ana"}
    assert len(lista(client, vendedor="ana")["clientes"]) == 3


def test_tabela_de_regioes_em_configuracoes(client):
    importar(client)
    t = client.get("/api/configuracoes/regioes").json
    regioes = {r["regiao"]: r for r in t["regioes"]}
    assert len(regioes) == 81 and t["prefixos"] == 8479 and t["fonte"] == "base_cep_regioes_bairros_atendidos.csv"
    assert regioes["Zn Leste 7"]["clientes"] == 3 and regioes["Guarulhos – SP"]["clientes"] == 1
    assert regioes["Centro 1"]["clientes"] == 0 and regioes["Centro 1"]["bairros_atendidos"]
    assert client.put("/api/configuracoes/regioes", json={"texto": "x"}).status_code == 405   # tabela é só leitura
    assert client.post("/api/perfil/reclassificar").json["processados"] == 9


def test_diagnostico_e_pendentes(client):
    importar(client)
    d = client.get("/api/perfil/diagnostico").json
    campos = {c["campo"]: (c["identificados"], c["pendentes"]) for c in d["campos"]}
    assert d["total"] == 9 and d["nunca_classificados"] == 0
    assert campos["tipo_cadastro"] == (9, 0)
    assert "segmento_nome" not in campos
    assert campos["regiao1"] == (7, 2)                  # 6 sem CEP; 9 com CEP fora da tabela
    assert d["regiao1_cep"]["sem_cep"] == 1 and d["regiao1_cep"]["fora_da_tabela"] == 1
    assert d["regiao1_cep"]["prefixos_fora"] == [{"prefixo": "97650", "cidade": "São Paulo", "clientes": 1}]
    assert campos["regiao2"] == (9, 0)
    assert campos["contabilidade"] == (4, 5)            # 3, 4, 6, 7 e 9 sem escritório; 5 é o próprio escritório
    assert d["situacao_contratual"] == {"Contratado": 3, "Cliente sem contrato": 6}
    assert d["tipos"]["Ex-cliente"] == 3 and "Lead" not in d["tipos"]
    csv = client.get("/api/perfil/pendentes.csv")
    texto = csv.data.decode("utf-8-sig")
    assert csv.status_code == 200 and "Pendente de identificação" in texto and "Região 1 (CEP)" in texto


def test_clientes_existentes_nunca_classificados_aparecem_no_meta(client, consulta):
    importar(client)
    consulta("UPDATE clientes SET perfil_auto = '{}'::jsonb, tipo_cadastro = NULL")
    assert client.get("/api/meta").json["perfil"]["nunca_classificados"] == 9
    client.post("/api/perfil/reclassificar")
    assert client.get("/api/meta").json["perfil"]["nunca_classificados"] == 0


def test_reimportacao_sem_alteracoes_preenche_clientes_antigos(client, consulta):
    """Situação real: clientes importados antes dos campos novos (colunas vazias) e reimportação idêntica."""
    importar(client)
    consulta("UPDATE clientes SET perfil_auto = '{}'::jsonb, tipo_cadastro = NULL, escritorio_contabil = NULL, "
             "regiao1 = NULL, regiao2 = NULL")
    _, _, feito = etapa(client, "clientes", CAB_CLIENTES, linhas_clientes())
    assert feito["clientes_novos"] == 0 and feito["clientes_atualizados"] == 0      # nada mudou no cadastro...
    assert feito["perfil"]["diagnostico"]["nunca_classificados"] == 0               # ...mas o perfil foi preenchido
    c = por_doc(client)[cnpj(1)]
    assert (c["escritorio_contabil"], c["regiao1"], c["regiao2"]) == ("CONTABILIDADE DETECTA", "Zn Leste 7", "Penha")
    assert len(lista(client, segmento="ADEGA", regiao1="Zn Leste 7")["clientes"]) == 1
