"""Perfil comercial de ponta a ponta: importação → classificação → filtros → edição manual → reimportação."""
from test_importacao_automatica import CAB_CLIENTES, cnpj, importar as importar_planilhas, linha_cliente, linha_contrato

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


# Região 1 (Zona) e Região 2 (lista oficial) pela tabela oficial de CEP:
#   03634 Zona Leste / PENHA, 03164 Zona Leste / MOÓCA, 03310 Zona Leste / ANÁLIA FRANCO,
#   07171 Guarulhos – SP / GUARULHOS, 08200 Zona Leste / ITAQUERA; 6 sem CEP e 9 com CEP fora da tabela
#   ficam sem região.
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


CONTRATOS = [("100", 1), ("200", 2), ("300", 5)]     # só 1, 2 e 5 têm contrato


def importar(client, linhas=None, cab=CAB_CLIENTES, **kw):
    """Importa as duas planilhas juntas (clientes de `linhas`, padrão `linhas_clientes()`; sempre os mesmos contratos)."""
    _, _, _, feito = importar_planilhas(client, linhas if linhas is not None else linhas_clientes(),
                                        [linha_contrato(num, cnpj(n)) for num, n in CONTRATOS], cab_cli=cab, **kw)
    return feito


def lista(client, **filtros):
    res = client.get("/api/clientes", query_string={"por_pagina": 200, **filtros})
    assert res.status_code == 200, res.json
    return res.json


def por_doc(client):
    return {c["cnpj"].replace(".", "").replace("/", "").replace("-", ""): c for c in lista(client)["clientes"]}


def docs(r):
    return sorted(x["cnpj"].replace(".", "").replace("/", "").replace("-", "") for x in r["clientes"])


def test_importacao_classifica_e_relata_duvidas(client, consulta):
    feito_k = importar(client)
    assert feito_k["perfil"]["processados"] == 9
    c = por_doc(client)
    a = c[cnpj(1)]
    assert (a["tipo_cadastro"], a["escritorio_contabil"], a["regiao1"], a["regiao2"],
            a["situacao_contratual"]) == ("Cliente", "CONTABILIDADE DETECTA", "Zona Leste", "PENHA", "Contratado")
    assert a["regiao_cep"] == {"prefixo": "03634", "regiao1": "Zona Leste", "regiao2": "PENHA", "subdivisao": "Zn Leste 7",
                               "bairros_atendidos": "PENHA – Penha / Vila Esperança /Vila Ré / Cidade A. E. Carvalho",
                               "bairro_reduzido": "PENHA"}
    assert a["bairro"] == "Penha"                                    # o bairro do cadastro não é alterado
    assert "situacao_contabil" not in a and "segmento_nome" not in a       # campos removidos não aparecem na API
    # salvo nos campos do banco (não só calculado na tela)
    assert tuple(consulta("SELECT escritorio_contabil, regiao1, regiao2, perfil_auto->>'escritorio_contabil' "
                          "FROM clientes WHERE cnpj = %s", (cnpj(1),))[0].values()) == \
        ("CONTABILIDADE DETECTA", "Zona Leste", "PENHA", "CONTABILIDADE DETECTA")
    assert a["razao_social"].startswith("A M DO NASCIMENTO")        # o nome original não é alterado
    assert c[cnpj(2)]["tipo_cadastro"] == "Ex-cliente" and c[cnpj(2)]["razao_social"].startswith("(INATIVO)")
    assert c[cnpj(2)]["regiao2"] == "MOÓCA" and c[cnpj(2)]["situacao_contratual"] == "Contratado"
    assert c[cnpj(3)]["tipo_cadastro"] == "Revenda" and c[cnpj(3)]["escritorio_contabil"] is None
    m = c[cnpj(4)]
    assert m["escritorio_contabil"] is None and m["segmento"] == "MERCADO"   # ramo de atividade da planilha
    assert m["regiao1"] == "Guarulhos – SP" and m["regiao2"] == "GUARULHOS"   # nomes exatos de cada catálogo
    assert m["tipo_cadastro"] == "Cliente" and m["situacao_contratual"] == "Cliente sem contrato"
    assert c[cnpj(5)]["tipo_cadastro"] == "Contabilidade" and c[cnpj(5)]["escritorio_contabil"] is None
    assert c[cnpj(6)]["tipo_cadastro"] == "Cliente"
    assert (c[cnpj(6)]["regiao1"], c[cnpj(6)]["regiao2"]) == (None, None)       # sem CEP: nada inventado
    assert (c[cnpj(7)]["regiao1"], c[cnpj(7)]["regiao2"]) == ("Zona Leste", "ITAQUERA")
    assert c[cnpj(7)]["tipo_cadastro"] == "Cliente" and c[cnpj(7)]["situacao_contratual"] == "Cliente sem contrato"
    # CEP fora da tabela: sem região, mesmo com "(Zona Leste)" escrito no bairro
    assert (c[cnpj(9)]["regiao1"], c[cnpj(9)]["regiao2"], c[cnpj(9)]["regiao_cep"]) == (None, None, None)
    assert c[cnpj(9)]["escritorio_contabil"] is None
    duvidas = feito_k["perfil"]["duvidas"]
    assert [(d["documento"].replace(".", "").replace("/", "").replace("-", ""), d["campo"]) for d in duvidas] == [
        (cnpj(9), "Escritório de contabilidade")]


def test_filtros_combinados(client):
    importar(client)
    assert docs(lista(client, tipo_cadastro="Revenda", regiao2="ANÁLIA FRANCO")) == [cnpj(3)]
    assert docs(lista(client, regiao2="PENHA")) == sorted([cnpj(1), cnpj(5), cnpj(8)])
    assert docs(lista(client, regiao1="Zona Leste", regiao2="PENHA", contrato="sim")) == sorted([cnpj(1), cnpj(5)])
    assert docs(lista(client, regiao1="Guarulhos – SP")) == [cnpj(4)]
    assert docs(lista(client, regiao1="Zn Leste")) == []        # filtro pelo nome exato
    assert docs(lista(client, contrato="nao")) == sorted(cnpj(n) for n in (3, 4, 6, 7, 8, 9))
    assert docs(lista(client, tipo_cadastro="Ex-cliente", escritorio_contabil="contabilidade batista")) == \
        sorted([cnpj(2), cnpj(8)])
    assert docs(lista(client, segmento="ADEGA")) == [cnpj(1)]                 # Ramo de atividade
    assert docs(lista(client, segmento="mercado", regiao1="Zona Leste")) == []      # combinado com outro filtro
    assert docs(lista(client, pendente="regiao1")) == sorted([cnpj(6), cnpj(9)])   # sem CEP / CEP fora da tabela
    assert docs(lista(client, pendente="regiao2")) == sorted([cnpj(6), cnpj(9)])
    assert cnpj(9) in docs(lista(client, pendente="contabilidade"))
    meta = client.get("/api/meta").json["perfil"]
    assert "CONTABILIDADE BATISTA" in meta["opcoes"]["escritorio_contabil"]
    assert meta["opcoes"]["regiao1"] == meta["regioes1_cep"] and len(meta["regioes1_cep"]) == 46
    assert meta["opcoes"]["regiao2"] == meta["regioes_cep"] and len(meta["regioes_cep"]) == 58
    assert "Revenda" in meta["tipos"]


def test_filtros_de_regiao_1_e_2_usam_a_classificacao_do_cadastro(client, consulta):
    """Região 1 (Zona, 46 opções) e Região 2 (lista oficial, 58 opções): catálogos completos, iguais na ficha e nos
    filtros, filtragem pelo valor gravado, um campo nunca usa os valores do outro, combinação com os demais filtros."""
    from clientes import perfil
    cab = CAB_CLIENTES + ["Vendedor"]
    vendedores = {1: "Ana", 2: "Bruno", 3: "Ana", 4: "Ana", 5: "Bruno", 6: "Ana", 7: "Ana", 8: "Bruno", 9: ""}
    # 2 na Vila Buarque, 6 no Centro (Sé), 3 no Brás, 7 em Barueri (bairro fora da lista); os demais como em CEPS
    mudar = {2: {"CEP": "01200-000"}, 6: {"CEP": "01001-000"}, 3: {"CEP": "03000-000"}, 7: {"CEP": "06400-000"}}
    linhas = [l + [vendedores[i + 1]] for i, l in enumerate(linhas_clientes(mudar))]
    importar(client, linhas, cab, nome_cli="clientes-vendedor.xls", salvar_padrao=False)

    # 1) opções: os catálogos completos e separados; a ficha usa as mesmas listas (meta.opcoes)
    meta = client.get("/api/meta").json["perfil"]
    o1, o2 = meta["opcoes"]["regiao1"], meta["opcoes"]["regiao2"]
    assert len(o1) == 46 and set(o1) == set(perfil.REGIOES1_CEP) and o1 == meta["regioes1_cep"]
    assert len(o2) == 58 and set(o2) == set(perfil.REGIOES2_OFICIAIS) and o2 == meta["regioes_cep"]
    assert o1[:6] == ["Centro", "Zona Leste", "Zona Norte", "Zona Oeste", "Zona Sul", "Araraquara"]
    for nome in ("GUARULHOS", "GUAIANAZES", "SÃO MATEUS", "ITAQUERA", "BRÁS", "CANGAÍBA"):
        assert nome in o2
    assert not {"Centro 1", "Centro 2", "Zn Leste 1", "Zona Leste 1", "Guarulhos – SP"} & set(o2)
    assert "Barueri – SP" in o1 and "Guarulhos – SP" in o1 and not set(o1) & set(o2)

    # 2) cada opção traz só os clientes gravados com ela (valor salvo no cadastro, conferido no banco)
    def gravados(campo, valor):
        return sorted(r[0] for r in consulta(f"SELECT cnpj FROM clientes WHERE {campo} = %s", (valor,)))
    casos = (("regiao1", "Guarulhos – SP", [4]), ("regiao1", "Centro", [2, 6]), ("regiao1", "Zona Leste", [1, 3, 5, 8]),
             ("regiao1", "Barueri – SP", [7]), ("regiao2", "CENTRO", [6]), ("regiao2", "BRÁS", [3]),
             ("regiao2", "VILA BUARQUE", [2]), ("regiao2", "PENHA", [1, 5, 8]), ("regiao2", "GUARULHOS", [4]))
    for campo, valor, esperado in casos:
        assert docs(lista(client, **{campo: valor})) == gravados(campo, valor) == sorted(cnpj(n) for n in esperado), valor
    # 3) Região 1 não usa os valores da Região 2, e vice-versa; subdivisões antigas não trazem ninguém
    for valor in ("PENHA", "GUARULHOS", "Centro 1", "Zn Leste 7"):
        assert docs(lista(client, regiao1=valor)) == []
    for valor in ("Zona Leste", "Guarulhos – SP", "Centro 1", "Zn Leste 1"):
        assert docs(lista(client, regiao2=valor)) == []
    # CENTRO existe nas duas listas: na Região 2 traz só quem tem a Região 2 CENTRO gravada (não o 2, que é Centro
    # só na Região 1, com Região 2 VILA BUARQUE)
    assert docs(lista(client, regiao2="CENTRO")) == [cnpj(6)]
    assert docs(lista(client, regiao1="__vazio__")) == [cnpj(9)]
    assert docs(lista(client, regiao2="__vazio__")) == sorted([cnpj(7), cnpj(9)])   # Barueri: fora da lista

    # 4) combinadas entre si e com Ramo de atividade, vendedor e tipo de cliente (E: nenhum anula o outro)
    assert docs(lista(client, regiao1="Zona Leste", regiao2="PENHA")) == sorted([cnpj(1), cnpj(5), cnpj(8)])
    assert docs(lista(client, regiao1="Centro", regiao2="PENHA")) == []
    assert docs(lista(client, regiao1="Centro", regiao2="CENTRO")) == [cnpj(6)]
    assert docs(lista(client, regiao1="Zona Leste", vendedor="Bruno")) == sorted([cnpj(5), cnpj(8)])
    assert docs(lista(client, regiao1="Zona Leste", vendedor="Bruno", tipo_cadastro="Ex-cliente")) == [cnpj(8)]
    assert docs(lista(client, regiao1="Zona Leste", segmento="ADEGA")) == [cnpj(1)]
    assert docs(lista(client, regiao2="PENHA", segmento="ADEGA", vendedor="Bruno")) == []
    assert docs(lista(client, regiao2="GUARULHOS", segmento="MERCADO", vendedor="Ana", tipo_cadastro="Cliente")) == [cnpj(4)]
    assert docs(lista(client, regiao1="Centro", tipo_cadastro="Cliente", vendedor="Ana")) == [cnpj(6)]
    # 5) sem filtros: todos de volta
    assert len(lista(client)["clientes"]) == 9


def test_classificacao_antiga_pede_reclassificacao_e_corrige_pelo_cep(client, consulta):
    """Banco com a Região 2 gravada pela regra anterior (subdivisão Zn Leste 7, marca `regioes_cep`) ou por regras
    mais antigas (o bairro): nada disso vira opção, o aviso "Classificar agora" aparece e a reclassificação grava a
    Região 2 da lista oficial pelo CEP, sem mudar a Região 1."""
    importar(client)
    consulta("UPDATE clientes SET regiao2 = CASE WHEN cnpj = %s THEN bairro ELSE 'Zn Leste 7' END, "
             "perfil_auto = (perfil_auto - 'regioes_cep_v2') || '{\"regioes_cep\": \"03634\"}'::jsonb", (cnpj(2),))
    antes = {c["cnpj"]: c["regiao1"] for c in lista(client)["clientes"]}
    meta = client.get("/api/meta").json["perfil"]
    assert meta["nunca_classificados"] == 9
    assert "Zn Leste 7" not in meta["opcoes"]["regiao2"] and "Parque da Mooca" not in meta["opcoes"]["regiao2"]
    assert lista(client, regiao2="PENHA")["clientes"] == []           # ainda não gravado
    client.post("/api/perfil/reclassificar")
    meta = client.get("/api/meta").json["perfil"]
    assert meta["nunca_classificados"] == 0
    c = por_doc(client)
    assert (c[cnpj(1)]["regiao1"], c[cnpj(1)]["regiao2"]) == ("Zona Leste", "PENHA")
    assert c[cnpj(2)]["regiao2"] == "MOÓCA"
    assert docs(lista(client, regiao2="PENHA")) == sorted([cnpj(1), cnpj(5), cnpj(8)])
    assert lista(client, regiao2="Zn Leste 7")["clientes"] == []
    assert {x["cnpj"]: x["regiao1"] for x in lista(client)["clientes"]} == antes      # Região 1 inalterada
    # sem correspondência na tabela: a subdivisão antiga (fora do catálogo) sai
    assert (c[cnpj(9)]["regiao1"], c[cnpj(9)]["regiao2"]) == (None, None)
    assert (c[cnpj(6)]["regiao1"], c[cnpj(6)]["regiao2"]) == (None, None)


def test_sem_correspondencia_mantem_regiao_valida(client, consulta):
    """Cliente com CEP fora da tabela e região já gravada com um valor do catálogo: a correção só acontece com
    correspondência segura, então o valor fica (no nome exato da lista); valor fora do catálogo sai."""
    importar(client)
    consulta("UPDATE clientes SET regiao1 = 'Zona Leste', regiao2 = 'São Mateus', "
             "perfil_auto = '{\"regiao1\": \"Zona Leste\"}'::jsonb WHERE cnpj = %s", (cnpj(9),))
    consulta("UPDATE clientes SET regiao2 = 'Jardim da Conquista', perfil_auto = '{}'::jsonb WHERE cnpj = %s", (cnpj(6),))
    client.post("/api/perfil/reclassificar")
    c = por_doc(client)
    assert (c[cnpj(9)]["regiao1"], c[cnpj(9)]["regiao2"]) == ("Zona Leste", "SÃO MATEUS")
    assert c[cnpj(6)]["regiao2"] is None


def test_regiao_manual_fora_da_tabela_continua_no_filtro(client):
    importar(client)
    cid = por_doc(client)[cnpj(6)]["id"]
    atual = client.get(f"/api/clientes/{cid}").json
    corpo = {k: atual[k] for k in ("codigo", "razao_social", "nome_fantasia", "cnpj", "cidade", "bairro")}
    r = client.put(f"/api/clientes/{cid}", json={**corpo, "perfil": {"regiao1": "Rota Especial", "regiao2": "Rota 9"}})
    assert r.status_code == 200
    opcoes = client.get("/api/meta").json["perfil"]["opcoes"]
    assert opcoes["regiao1"][-1] == "Rota Especial" and len(opcoes["regiao1"]) == 47
    assert opcoes["regiao2"][-1] == "Rota 9" and len(opcoes["regiao2"]) == 59
    assert [c["id"] for c in lista(client, regiao1="Rota Especial")["clientes"]] == [cid]
    assert [c["id"] for c in lista(client, regiao2="Rota 9")["clientes"]] == [cid]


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
    importar(client, linhas_clientes({6: {"Razão Social": "(INATIVO) DIOGO DA SILVA ALMEIDA COSTA"}}))
    d = client.get(f"/api/clientes/{cid}").json
    assert (d["tipo_cadastro"], d["regiao1"]) == ("Ex-cliente", "Zona Leste")
    # CEP fora da tabela cadastrado: sem correspondência, a Região 1 manual não é sobrescrita
    importar(client, linhas_clientes({6: {"CEP": "97650-000"}}))
    assert client.get(f"/api/clientes/{cid}").json["regiao1"] == "Zona Leste"


def test_regioes_manuais_e_mudanca_de_cep(client, consulta):
    importar(client)
    cid = por_doc(client)[cnpj(1)]["id"]
    atual = client.get(f"/api/clientes/{cid}").json
    campos = ("codigo", "razao_social", "nome_fantasia", "cnpj", "cidade", "bairro", "cep")
    corpo = {k: atual[k] for k in campos}
    # edição manual (valor diferente da tabela) é preservada na reimportação com o mesmo CEP
    r = client.put(f"/api/clientes/{cid}", json={**corpo, "perfil": {"regiao2": "CANGAÍBA"}})
    assert r.status_code == 200 and r.json["regiao2"] == "CANGAÍBA" and "regiao2" in r.json["perfil_manual"]
    importar(client)
    assert client.get(f"/api/clientes/{cid}").json["regiao2"] == "CANGAÍBA"
    # o CEP do cliente mudou para outro prefixo da tabela: a nova classificação substitui
    r = client.put(f"/api/clientes/{cid}", json={**corpo, "cep": "01001-000"})
    assert r.status_code == 200 and (r.json["regiao1"], r.json["regiao2"]) == ("Centro", "CENTRO")
    assert "regiao2" not in r.json["perfil_manual"] and r.json["bairro"] == "Penha"     # o bairro não muda
    # novo cadastro manual: as duas regiões vêm do CEP
    novo = client.post("/api/clientes", json={"codigo": "N-1", "razao_social": "MERCADO NOVO LTDA",
                                              "cnpj": "11.222.333/0001-81", "cep": "06400-000", "bairro": "Centro",
                                              "cidade": "Barueri"})
    assert novo.status_code == 201, novo.json
    assert (novo.json["regiao1"], novo.json["regiao2"]) == ("Barueri – SP", None)      # BARUERI fora da lista


def test_consulta_de_cep_e_tabela(client):
    r = client.get("/api/regioes/cep", query_string={"cep": "03000-000"}).json
    assert r["encontrado"] and (r["regiao1"], r["regiao2"], r["prefixo"], r["bairro_reduzido"]) == \
        ("Zona Leste", "BRÁS", "03000", "BRÁS") and r["bairros_atendidos"].startswith("BRÁS – ")
    b = client.get("/api/regioes/cep", query_string={"cep": "06400-000"}).json
    assert b["encontrado"] and (b["regiao1"], b["regiao2"], b["bairro_reduzido"]) == ("Barueri – SP", None, "BARUERI")
    assert client.get("/api/regioes/cep", query_string={"cep": "97650000"}).json == {"cep_valido": True,
                                                                                     "encontrado": False}
    assert client.get("/api/regioes/cep", query_string={"cep": "123"}).json["cep_valido"] is False


def test_vendedor_da_planilha_e_em_lote(client):
    cab = CAB_CLIENTES + ["Vendedor"]
    linhas = [l + (["Marcos"] if i == 0 else [""]) for i, l in enumerate(linhas_clientes())]
    importar(client, linhas, cab, nome_cli="clientes-vendedor.xls", salvar_padrao=False)
    c = por_doc(client)
    assert c[cnpj(1)]["vendedor"] == "Marcos" and c[cnpj(2)]["vendedor"] is None

    sem_filtro = client.post("/api/clientes/vendedor-em-lote", json={"filtros": {}, "vendedor": "Ana"})
    assert sem_filtro.status_code == 400
    r = client.post("/api/clientes/vendedor-em-lote", json={"filtros": {"regiao2": "PENHA"}, "vendedor": "Ana"})
    assert r.status_code == 200 and r.json["alterados"] == 3
    assert {x["vendedor"] for x in lista(client, vendedor="Ana")["clientes"]} == {"Ana"}
    assert len(lista(client, vendedor="ana")["clientes"]) == 3


def test_tabela_de_regioes_em_configuracoes(client):
    importar(client)
    t = client.get("/api/configuracoes/regioes").json
    assert t["prefixos"] == 8479 and t["fonte"] == "base_cep_regioes_bairros_atendidos.csv"
    assert (t["regioes1"], t["regioes2"]) == (46, 58)
    regioes = {r["regiao2"]: r for r in t["regioes"] if r["regiao2"]}
    assert len(regioes) == 58 and sum(r["prefixos"] for r in t["regioes"]) == 8479
    assert regioes["PENHA"]["clientes"] == 3 and regioes["PENHA"]["regiao1"] == "Zona Leste"
    assert regioes["PENHA"]["clientes_regiao1"] == 6 and regioes["GUARULHOS"]["clientes"] == 1
    assert regioes["CENTRO"]["clientes"] == 0 and regioes["CENTRO"]["bairros_atendidos"]
    fora = [r for r in t["regioes"] if r["regiao2"] is None]
    assert "BARUERI" in {r["bairro_reduzido"] for r in fora} and all(r["clientes"] == 0 for r in fora)
    assert t["regioes"][0]["regiao1"] == "Centro"
    assert client.put("/api/configuracoes/regioes", json={"texto": "x"}).status_code == 405   # tabela é só leitura
    assert client.post("/api/perfil/reclassificar").json["processados"] == 9


def test_diagnostico_e_pendentes(client):
    importar(client)
    d = client.get("/api/perfil/diagnostico").json
    campos = {c["campo"]: (c["identificados"], c["pendentes"]) for c in d["campos"]}
    assert d["total"] == 9 and d["nunca_classificados"] == 0
    assert campos["tipo_cadastro"] == (9, 0)
    assert "segmento_nome" not in campos
    assert campos["regiao1"] == (7, 2) and campos["regiao2"] == (7, 2)       # 6 sem CEP; 9 com CEP fora da tabela
    assert d["regiao1_cep"]["sem_cep"] == 1 and d["regiao1_cep"]["fora_da_tabela"] == 1
    assert d["regiao1_cep"]["prefixos_fora"] == [{"prefixo": "97650", "cidade": "São Paulo", "clientes": 1}]
    assert campos["contabilidade"] == (4, 5)            # 3, 4, 6, 7 e 9 sem escritório; 5 é o próprio escritório
    assert d["situacao_contratual"] == {"Contratado": 3, "Cliente sem contrato": 6}
    assert d["tipos"]["Ex-cliente"] == 3 and "Lead" not in d["tipos"]
    csv = client.get("/api/perfil/pendentes.csv")
    texto = csv.data.decode("utf-8-sig")
    assert csv.status_code == 200 and "Pendente de identificação" in texto and "Região 2 (CEP)" in texto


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
    feito = importar(client)
    assert feito["clientes_novos"] == 0 and feito["clientes_atualizados"] == 0      # nada mudou no cadastro...
    assert feito["perfil"]["diagnostico"]["nunca_classificados"] == 0               # ...mas o perfil foi preenchido
    c = por_doc(client)[cnpj(1)]
    assert (c["escritorio_contabil"], c["regiao1"], c["regiao2"]) == ("CONTABILIDADE DETECTA", "Zona Leste", "PENHA")
    assert len(lista(client, segmento="ADEGA", regiao1="Zona Leste")["clientes"]) == 1


def test_carteira_so_conta_clientes_com_contrato(client, consulta):
    """Carteira = clientes com pelo menos um contrato (cada um conta uma vez); contratos contam um a um."""
    importar(client)
    antes = client.get("/api/perfil/diagnostico").json["carteira"]
    assert antes["clientes"] == 3 and antes["fora_da_carteira"] == 6
    assert antes["contratos"] == consulta("SELECT COUNT(*) FROM contratos")[0][0]
    assert antes["contratos_sem_cliente"] == 0 and antes["numeros_duplicados"] == 0
    # um cliente da carteira ganha um segundo contrato: continua um cliente, os contratos sobem 1
    cid = consulta("SELECT cliente_id FROM contratos ORDER BY id LIMIT 1")[0][0]
    consulta("INSERT INTO contratos (cliente_id, numero, criado_em, atualizado_em) VALUES (%s, 'EXTRA-2', 'x', 'x')", (cid,))
    depois = client.get("/api/perfil/diagnostico").json["carteira"]
    assert depois["clientes"] == 3 and depois["contratos"] == antes["contratos"] + 1
    assert depois["fora_da_carteira"] == 6
    # o filtro do indicador (contrato=sim) mostra exatamente os clientes da carteira
    assert lista(client, contrato="sim")["total"] == 3
