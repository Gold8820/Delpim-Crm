"""Perfil comercial: identificação automática pelos padrões de nome (exemplos reais fornecidos)."""
import re

import pytest

from clientes import perfil


def ident(razao, fantasia=None, **kw):
    return perfil.identificar(razao, fantasia, **kw)


def campo(razao, fantasia=None, nome="tipo_cadastro", **kw):
    return ident(razao, fantasia, **kw)[0][nome]


# --------------------------------------------------------------------------- tipo de cadastro

@pytest.mark.parametrize("razao,fantasia", [
    ("(INATIVO)ADEGA PRONTO SOCORRO LOJA 2 * CONTABILIDADE DETECTA", None),
    ("(INATIVO) HORTIFRUTI ALEXANDRINO LUCIANA MARCOS FREIRE * CONTABILIDADE BATISTA", None),
    ("CASAS DE CARNES VOVO DURVAL EIRELI * ACOUGUE DURVAL", "(INATIVO) ACOUGUE CENTER CARNES DURVAL * CONTABILIDADE X"),
])
def test_inativo_vira_ex_cliente_mesmo_com_contrato(razao, fantasia):
    assert campo(razao, fantasia, tem_contrato=True) == "Ex-cliente"


@pytest.mark.parametrize("razao", ["REVENDA ALESSANDRO * REVENDA CONTABILIDADE NAO UTILIZA", "REVENDA JORGE NAKANISHI -",
                                   "REVENDA JOSIVALDO DOS SANTOS * CONTABILIDADE NAO UTILIZA", "REVENDA LUCAS PIRES SANTOS"])
def test_revendas_explicitas(razao):
    valores, duvidas = ident(razao)
    assert valores["tipo_cadastro"] == "Revenda" and not duvidas


def test_revenda_entre_parenteses_nao_e_revenda():
    """“(REVENDA JORGE JAPONES)” indica por quem o cliente foi vendido, não que ele seja uma revenda."""
    v, _ = ident("TEREZINHA GONCALVES DE ASSIS * ACOUGUE DIEGO (REVENDA JORGE JAPONES)",
                 "ACOUGUE CENTER CARNES DIEGO * CONTABILIDADE REMANSO*", tem_contrato=True)
    assert v["tipo_cadastro"] == "Cliente" and v["escritorio_contabil"] == "CONTABILIDADE REMANSO"


def test_contabilidade_vinculada_nao_torna_o_cliente_contabilidade():
    v, _ = ident("ROUPA PHORTION MATRIZ * CONTABILIDADE AAS.ASSESSORIA CONTABIL", tem_contrato=True)
    assert v["tipo_cadastro"] == "Cliente" and v["escritorio_contabil"] == "CONTABILIDADE AAS.ASSESSORIA CONTABIL"


@pytest.mark.parametrize("razao,fantasia", [
    ("(CONTABILIDADE CCLS", "CONTABILIDADE CCLS"),
    ("(CONTABILIDADE ATIVA * CONTABILIDADE ATIVA DESDE 1976 LTDA", "CONTABILIDADE ATIVA"),
    ("ESCRITORIO OLIVEIRA SERVICOS EMPRESARIAIS LTDA * (CONTABILIDADE ESCRITORIO OLIVEIRA", "(CONTABILIDADE ESCRITORIO OLIVEIRA"),
    ("(NIERI SERVICOS ADMINISTRATIVOS LTDA", "NIERI CONTABILIDADE"),
])
def test_escritorio_contabil_como_categoria(razao, fantasia):
    v, d = ident(razao, fantasia, ramo="CONTABILIDADE")
    assert v["tipo_cadastro"] == "Contabilidade" and v["escritorio_contabil"] is None and not d


def test_contabilidade_no_inicio_mas_com_outro_negocio_nao_e_contabilidade():
    v, _ = ident("CONTABILIDADE ORGPENHA * MERCADO SILVA - ANT. MERCADO MARLI",
                 "CONTABILIDADE ORGPENHA * MERCADO SILVA - ANT. MERCADO MARLI")
    assert v["tipo_cadastro"] == "Cliente" and v["escritorio_contabil"] == "CONTABILIDADE ORGPENHA"


def test_fornecedor():
    assert campo("BANCO ITAU", "FORNECEDOR BANCO ITAU", tem_contrato=True) == "Fornecedor"
    assert campo("TROCAFONE S.A.", "(EXCLUIR) FORNECEDOR TROCAFONE S.A.") == "Fornecedor"


@pytest.mark.parametrize("razao,fantasia,contrato", [
    ("DIOGO DA SILVA ALMEIDA COSTA", None, False),                 # sem contrato e sem marcação: Cliente
    ("(SEM CONTRATO) 4U WINE LTDA * ADEGA VINHOS 4U WINE", "(SEM CONTRATO) ADEGA VINHOS 4U WINE", False),
    ("(SEM CONTRATO) MERCADO X LTDA * MERCADO X", None, True),     # o contrato é outro campo (situação contratual)
    ("MCI CONSULTORIA LTDA * DISTRIBUIDORA MCI TELECOM", "DISTRIBUIDORA MCI TELECOM * CONTABILIDADE ALVORADA", True),
    ("(LEAD) MERCADO NOVO * MERCADO NOVO", None, False),             # não existe mais a categoria Lead
])
def test_sem_marcacao_e_cliente(razao, fantasia, contrato):
    v, d = ident(razao, fantasia, tem_contrato=contrato, ramo="CONTABILIDADE")
    assert v["tipo_cadastro"] == "Cliente" and not [c for c, _ in d if c == "tipo_cadastro"]


def test_lead_nao_existe():
    assert "Lead" not in perfil.TIPOS and perfil.limpar_valor("tipo_cadastro", "Lead")[1]
    assert perfil.SITUACOES_CONTRATUAIS == ("Contratado", "Cliente sem contrato")


# --------------------------------------------------------------------------- contabilidade

@pytest.mark.parametrize("razao,fantasia,esperado", [
    ("A M DO NASCIMENTO ADEGA * ADEGA PRONTO SOCORRO LOJA 1", "ADEGA PRONTO SOCORRO LOJA 1 * CONTABILIDADE DETECTA",
     "CONTABILIDADE DETECTA"),
    ("(CPF )BICICLETARIA CICLO BIKE 2* CONTABILIDADE NOGUEIRA", None, "CONTABILIDADE NOGUEIRA"),
    ("(INATIVO) HORTIFRUTI GIANETTI (SERGIO) * CONTABILIDADE DIANA", None, "CONTABILIDADE DIANA"),
    ("CENTER CARNES GENESIS LTDA * ACOUGUE CENTER CARNES BOI NATIVO",
     "ACOUGUE CENTER CARNES BOI NATIVO * CONTABILIDADE ALVORADA", "CONTABILIDADE ALVORADA"),
    ("(INATIVO) HORTIFRUTI ALEXANDRINO LOJA 02 (THALES) * CONTABILIDADE BATISTA", None, "CONTABILIDADE BATISTA"),
    ("X * ACOUGUE DIEGO", "ACOUGUE CENTER CARNES DIEGO * CONTABILIDADE REMANSO*", "CONTABILIDADE REMANSO"),
    ("SUELI SANCHES LOPES *DEPOSITO CONSTRUCAO DHALAS", "DEPOSITO CONSTRUCAO DHALAS * ERIVALDO CONTADOR*", "ERIVALDO CONTADOR"),
    ("X * MERCADO DO BEM", "MERCADO DO BEM *CONTABILDIADE MEDEIROS", "CONTABILDIADE MEDEIROS"),
    ("X * PADARIA JARINAS", "PADARIA JARINAS * CONTADOR GENIVAL 99623-2471-", "CONTADOR GENIVAL"),
    ("X * MERCADO PRIMAVERA", "MERCADO PRIMAVERA - CONTABILIDADE OBJETIVO", "CONTABILIDADE OBJETIVO"),
    ("X * PIZZARIA BELLA ROMA", "PIZZARIA BELA ROMA *`CONTABILIDADE JMS", "CONTABILIDADE JMS"),
])
def test_extrai_escritorio(razao, fantasia, esperado):
    v, d = ident(razao, fantasia)
    assert v["escritorio_contabil"] == esperado and not d


@pytest.mark.parametrize("razao,fantasia", [
    ("(INATIVO) HORTI FRUTI DA FAMILIA * CONTABILIDADE SOLICITAR CONTATO", None),
    ("MERCADO MINI PRECO (NORDESTE LJ2) * CONTABILIDADE SOLICITAR CONTATO", None),
    ("REVENDA JOSIVALDO DOS SANTOS * CONTABILIDADE NAO UTILIZA", None),
    ("CONSUMIDOR CONTABILIDADE NAO UTILIZA", None),
    ("X * ADEGA 29", "(INATIVO) ADEGA 29 *SOLICITAR CONTADOR*"),
    ("X * HORTIFRUTI BOM SABOR", "(INATIVO) HORTIFRUTI BOM SABOR - NÃO TEM CONTABILIDADE"),
])
def test_nao_utiliza_e_solicitar_contato_nao_viram_nome_de_escritorio(razao, fantasia):
    v, d = ident(razao, fantasia)
    assert v["escritorio_contabil"] is None and not d


def test_campos_removidos_nao_existem_mais():
    """Atendimento contábil e Segmento (duas palavras do nome) foram removidos do perfil."""
    assert "situacao_contabil" not in perfil.CAMPOS and "segmento_nome" not in perfil.CAMPOS
    v, _ = ident("A M DO NASCIMENTO ADEGA * ADEGA PRONTO SOCORRO LOJA 1",
                 "ADEGA PRONTO SOCORRO LOJA 1 * CONTABILIDADE SOLICITAR CONTATO")
    assert set(v) == {"tipo_cadastro", "escritorio_contabil", "regiao1", "regiao2"}


def test_contabilidade_fora_do_padrao_vai_para_inconsistencias():
    v, d = ident("(INATIVO) ROUPA DB KIDS MODA INFANTIL CONTABILIDADE 11 97326-5156* ROUPA DB KIDS MODA INFANTIL")
    assert v["escritorio_contabil"] is None and d[0][0] == "escritorio_contabil"
    v, d = ident("X * MERCADO SMART SILVA", "MERCADO SMART SILVA * CONTABILIDADE")
    assert v["escritorio_contabil"] is None and "sem o nome" in d[0][1]


# --------------------------------------------------------------------------- regiões (tabela oficial por CEP)

@pytest.mark.parametrize("cep,bairro,r1,r2", [   # Região 1 = Zona; Região 2 = lista oficial (bairro reduzido)
    ("03726-000", "Cangaíba", "Zona Leste", "CANGAÍBA"),
    ("01001000", "Sé", "Centro", "CENTRO"),
    ("07171-010", "Cidade Jardim Cumbica", "Guarulhos – SP", "GUARULHOS"),
    ("06400-000", "Centro", "Barueri – SP", None),                 # BARUERI não está na lista de Região 2
    ("03000-000", "Brás", "Zona Leste", "BRÁS"),
    ("08200-100", "Itaquera", "Zona Leste", "ITAQUERA"),            # linha da tabela escrita como faixa (08200 a 08299)
    ("08299999", None, "Zona Leste", "ITAQUERA"),
    ("08490-510", None, "Zona Leste", "GUAIANAZES"),
    ("08380-000", None, "Zona Leste", "SÃO MATEUS"),
    ("02000-000", None, "Zona Norte", "SANTANA"),
    ("97650-000", "Centro", None, None),                          # fora da tabela: nada é inventado
    (None, "Penha", None, None),                                  # sem CEP: o bairro não vira região
    ("0372", "Penha", None, None),                                # CEP incompleto
])
def test_regioes_pela_tabela_de_cep(cep, bairro, r1, r2):
    v, d = ident("X * MERCADO X", cep=cep, bairro=bairro, cidade="São Paulo")
    assert (v["regiao1"], v["regiao2"]) == (r1, r2) and not d


# Lista oficial de Região 2 enviada pelo usuário (coluna REGIAO: 480 registros, 58 nomes únicos)
LISTA_REGIAO2 = {
    "ANÁLIA FRANCO", "ARARAQUARA", "ARUJÁ", "BOM RETIRO", "BRASILÂNDIA", "BRÁS", "CACHOEIRINHA", "CAMPO BELO",
    "CAMPO LIMPO", "CAMPO LIMPO PAULISTA", "CANGAÍBA", "CARAPICUÍBA", "CARRÃO E ARICANDUVA", "CASA VERDE", "CENTRO",
    "CIDADE ADEMAR", "CIDADE DUTRA E GRAJAÚ", "CONSOLAÇÃO", "DIADEMA", "ERMELINO MATARAZZO", "FERRAZ DE VASCONCELOS",
    "FRANCISCO MORATO", "FRANCO DA ROCHA", "GUAIANAZES", "GUARAPIRANGA", "GUARULHOS", "IPIRANGA", "ITAIM PAULISTA",
    "ITAQUAQUECETUBA", "ITAQUERA", "JAGUARÉ E LEOPOLDINA", "JARDINS", "JUNDIAI", "LAPA E PERDIZES", "LIBERDADE",
    "LIMÃO", "LOUVEIRA", "MAUÁ", "MOGI DAS CRUZES", "MOÓCA", "PENHA", "PERUS", "PINHEIROS", "SANTANA", "SANTO ANDRÉ",
    "SANTOS", "SAÚDE E VILA MARIANA (LESTE)", "SUZANO", "SÃO BERNARDO DO CAMPO", "SÃO CAETANO DO SUL", "SÃO LUCAS",
    "SÃO MATEUS", "SÃO MIGUEL PAULISTA", "TABOÃO DA SERRA", "TREMEMBÉ", "VILA BUARQUE", "VILA MARIA", "VILA MATILDE",
}


def test_catalogos_oficiais_de_regiao():
    """Região 1 = coluna Zona (46 valores); Região 2 = lista oficial (58 nomes, exatamente como na lista).
    Não se misturam e as subdivisões da tabela (Centro 1, Zn Leste 1...) não aparecem em nenhuma das duas."""
    assert len(perfil.REGIOES_CEP) == 81 and perfil.regioes_cep.TOTAL_PREFIXOS == 8479
    r1, r2 = perfil.regioes_ordenadas("regiao1"), perfil.regioes_ordenadas("regiao2")
    assert len(r1) == 46 and len(r2) == 58 and set(r2) == LISTA_REGIAO2 == set(perfil.REGIOES2_CEP)
    assert r1[:5] == ["Centro", "Zona Leste", "Zona Norte", "Zona Oeste", "Zona Sul"]
    assert r2[:5] == ["ANÁLIA FRANCO", "ARARAQUARA", "ARUJÁ", "BOM RETIRO", "BRÁS"] and r2[-1] == "VILA MATILDE"
    for nome in ("GUARULHOS", "GUAIANAZES", "SÃO MATEUS", "ITAQUERA", "BRÁS", "CANGAÍBA"):
        assert nome in r2
    for nome in ("Centro 1", "Centro 2", "Zn Leste 1", "Zona Leste 1", "Zona Leste", "Guarulhos – SP"):
        assert nome not in r2
    for nome in ("Guarulhos – SP", "Barueri – SP", "Osasco – SP", "Campinas", "Arujá – SP", "Louveira - SP"):
        assert nome in r1
    assert not any(re.match(r"(Centro|Zn) \d", r) for r in r1)  # subdivisões nunca na Região 1
    assert not set(r1) & set(r2)
    assert perfil.zona_da_subdivisao("Zn Leste 12") == "Zona Leste" and perfil.zona_da_subdivisao("Centro 6") == "Centro"
    assert perfil.zona_da_subdivisao("Zn Sul 8") == "Zona Sul" and perfil.zona_da_subdivisao("Santos") == "Santos"
    assert perfil.regiao2_oficial("são mateus") == "SÃO MATEUS" and perfil.regiao2_oficial("Centro 1") is None
    achado = perfil.regiao_por_cep("01001-000")
    assert achado == {"prefixo": "01001", "regiao1": "Centro", "regiao2": "CENTRO", "subdivisao": "Centro 1",
                      "bairros_atendidos": "CENTRO – Sé / Santa Efigênia /República / Centro",
                      "bairro_reduzido": "CENTRO"}
    assert perfil.regiao_por_cep("13293078")["regiao2"] == "LOUVEIRA"          # sem o " - SP" da tabela
    assert perfil.bairro_reduzido("CACHOEIRINHA –Vila Nova Cachoeirinha /Jardim Peri Peri") == "CACHOEIRINHA"
    resumo = perfil.resumo_tabela_cep()
    assert {r["regiao2"] for r in resumo if r["regiao2"]} == LISTA_REGIAO2      # todos os 58 têm CEPs na tabela
    assert sum(r["prefixos"] for r in resumo) == 8479
    guarulhos = [r for r in resumo if r["regiao2"] == "GUARULHOS"]
    assert len(guarulhos) == 1 and guarulhos[0]["prefixos"] == 400 and guarulhos[0]["regiao1"] == "Guarulhos – SP"
    fora = {r["bairro_reduzido"] for r in resumo if r["regiao2"] is None}
    assert "BARUERI" in fora and "OSASCO" in fora and not fora & LISTA_REGIAO2


def test_regioes_conferem_com_a_planilha_original():
    """Pares (Zona, subdivisão, REGIAO) da planilha de contratos: Região 1 = Zona; Região 2 = coluna REGIAO."""
    linhas = [("07171-010", "Guarulhos – SP", "GUARULHOS"), ("03726-000", "Zona Leste", "CANGAÍBA"),
              ("08490-510", "Zona Leste", "GUAIANAZES"), ("13293-078", "Louveira - SP", "LOUVEIRA"),
              ("03000-000", "Zona Leste", "BRÁS")]
    for cep, zona, regiao in linhas:
        achado = perfil.regiao_por_cep(cep)
        assert (achado["regiao1"], achado["regiao2"]) == (zona, regiao)
    pares = [("Guarulhos – SP", "Guarulhos – SP"), ("Zona Leste", "Zn Leste 11"), ("Zona Leste", "Zn Leste 10"),
             ("Mauá – SP", "Mauá – SP"), ("Centro", "Centro 4"), ("Zona Norte", "Zn Norte 6"),
             ("Zona Oeste", "Zn Oeste 7"), ("Zona Sul", "Zn Sul 8"), ("Louveira - SP", "Louveira - SP")]
    for zona, sub in pares:
        assert perfil.zona_da_subdivisao(sub) == zona


def test_planilha_de_contratos_confere_linha_a_linha():
    """Quando a planilha original está disponível nesta máquina: as 479 linhas conferem pelo CEP nas duas regiões."""
    from pathlib import Path
    caminho = Path(__file__).resolve().parents[2] / "Planilha sem título.xlsx"
    if not caminho.exists():
        pytest.skip("planilha original não disponível")
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
    linhas = [r for r in list(wb.worksheets[0].iter_rows(values_only=True))[1:] if r[6]]
    assert len(linhas) == 479 and {r[6] for r in linhas} == LISTA_REGIAO2
    for r in linhas:
        achado = perfil.regiao_por_cep(r[3])
        assert (achado["regiao1"], achado["regiao2"]) == (r[4], r[6]), r[3]


def test_tabela_gerada_confere_com_o_csv():
    """clientes/regioes_cep.py é exatamente o que o gerador produz a partir de dados/…csv."""
    import importlib.util
    from pathlib import Path
    raiz = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("gerar_regioes_cep", raiz / "scripts" / "gerar_regioes_cep.py")
    ger = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ger)
    tabela = ger.ler(ger.PADRAO)
    assert (raiz / "clientes" / "regioes_cep.py").read_text(encoding="utf-8") == ger.gerar(tabela)
    for prefixo, (regiao, bairros) in list(tabela.items())[::97]:
        achado = perfil.regiao_por_cep(f"{prefixo:05d}000")
        assert (achado["subdivisao"], achado["bairros_atendidos"]) == (regiao, bairros)
        assert achado["regiao1"] == perfil.zona_da_subdivisao(regiao)
        assert achado["regiao2"] == perfil.regiao2_oficial(perfil.bairro_reduzido(bairros))


def test_prefixo_cep():
    assert perfil.prefixo_cep("03726-000") == "03726" and perfil.prefixo_cep(" 03.726-000 ") == "03726"
    assert perfil.prefixo_cep("3726000") is None and perfil.prefixo_cep(None) is None


# --------------------------------------------------------------------------- edição manual

def test_manual_preservado_ate_a_planilha_mudar():
    auto = {"tipo_cadastro": "Cliente", "regiao1": None}
    atual = {"tipo_cadastro": "Revenda", "regiao1": "Zona Leste"}
    manuais = {"tipo_cadastro", "regiao1"}
    # mesma informação na planilha: o manual fica
    v, m = perfil.mesclar(atual, auto, manuais, {"tipo_cadastro": "Cliente", "regiao1": None})
    assert v["tipo_cadastro"] == "Revenda" and v["regiao1"] == "Zona Leste" and m == manuais
    # planilha sem informação (região vazia) não apaga o manual
    v, m = perfil.mesclar(atual, {**auto, "regiao1": "Zona Sul"}, manuais, {"tipo_cadastro": "Cliente", "regiao1": None})
    assert v["regiao1"] == "Zona Leste"
    # o nome passou a ter (INATIVO): informação nova e suficiente substitui
    v, m = perfil.mesclar(atual, auto, manuais, {"tipo_cadastro": "Ex-cliente", "regiao1": None})
    assert v["tipo_cadastro"] == "Ex-cliente" and m == {"regiao1"}
    # Região 1 manual: a troca da regra antiga (sem prefixo registrado) pela tabela de CEP não apaga o manual
    v, m = perfil.mesclar(atual, {**auto, "regiao1": "Zona Sul"}, manuais,
                          {"tipo_cadastro": "Cliente", "regiao1": "Zona Leste", perfil.CHAVE_CEP: "03726"})
    assert v["regiao1"] == "Zona Leste" and "regiao1" in m
    # mesmo CEP de antes: o manual fica
    antigo = {**auto, "regiao1": "Zona Leste", perfil.CHAVE_CEP: "03726"}
    v, m = perfil.mesclar(atual, antigo, manuais, {"tipo_cadastro": "Cliente", "regiao1": "Zona Leste", perfil.CHAVE_CEP: "03726"})
    assert v["regiao1"] == "Zona Leste" and "regiao1" in m
    # CEP novo sem correspondência: o manual fica
    v, m = perfil.mesclar(atual, antigo, manuais, {"tipo_cadastro": "Cliente", "regiao1": None, perfil.CHAVE_CEP: None})
    assert v["regiao1"] == "Zona Leste" and "regiao1" in m
    # CEP mudou para outro prefixo da tabela: informação nova e suficiente substitui
    v, m = perfil.mesclar(atual, antigo, manuais, {"tipo_cadastro": "Cliente", "regiao1": "Centro", perfil.CHAVE_CEP: "01001"})
    assert v["regiao1"] == "Centro" and "regiao1" not in m


def test_regiao_sem_correspondencia_preserva_valor_valido():
    """Cliente ainda não classificado pela regra atual e com CEP fora da tabela: mantém a região atual se ela for do
    catálogo oficial do campo (no nome exato do catálogo); valor fora do catálogo (o bairro gravado na Região 2 por
    regras antigas, ou "Centro 1" da regra anterior) é retirado."""
    C = perfil.CHAVE_CEP
    atual = {"tipo_cadastro": "Cliente", "regiao1": "Zona Leste", "regiao2": "Jardim Albertina"}
    novo = {"tipo_cadastro": "Cliente", "regiao1": None, "regiao2": None, C: None}
    v, _ = perfil.mesclar(atual, {"regiao1": "Zona Leste"}, set(), novo)
    assert (v["regiao1"], v["regiao2"]) == ("Zona Leste", None)
    v, _ = perfil.mesclar({**atual, "regiao2": "são mateus"}, {}, set(), novo)
    assert v["regiao2"] == "SÃO MATEUS"
    v, _ = perfil.mesclar({**atual, "regiao2": "Zn Leste 3"}, {"regioes_cep": "03726"}, set(), novo)
    assert v["regiao2"] is None                                                  # subdivisão não é Região 2
    v, _ = perfil.mesclar({**atual, "regiao1": "Zn Leste 3"}, {}, set(), novo)    # subdivisão não vale na Região 1
    assert v["regiao1"] is None
    # já classificado pela regra atual e o CEP saiu da tabela: fica vazio (não sobra região de um CEP antigo)
    v, _ = perfil.mesclar(atual, {"regiao1": "Zona Leste", C: "03726"}, set(), novo)
    assert v["regiao1"] is None
    # com correspondência: corrige; bairro da tabela fora da lista → Região 2 vazia (não fica a subdivisão antiga)
    v, _ = perfil.mesclar(atual, {}, set(), {**novo, "regiao1": "Centro", "regiao2": "CENTRO", C: "01001"})
    assert (v["regiao1"], v["regiao2"]) == ("Centro", "CENTRO")
    v, _ = perfil.mesclar({**atual, "regiao2": "Barueri – SP"}, {"regioes_cep": "06400"}, set(),
                          {**novo, "regiao1": "Barueri – SP", C: "06400"})
    assert (v["regiao1"], v["regiao2"]) == ("Barueri – SP", None)


def test_manual_preservado_contrato():
    atual = {"tipo_cadastro": "Revenda"}
    # contrato novo (tipo "Cliente", deduzido) nunca substitui um tipo manual
    v, _ = perfil.mesclar(atual, {"tipo_cadastro": None}, {"tipo_cadastro"}, {"tipo_cadastro": "Cliente"})
    assert v["tipo_cadastro"] == "Revenda"


def test_limpar_valor():
    assert perfil.limpar_valor("tipo_cadastro", "Revenda") == ("Revenda", None)
    assert perfil.limpar_valor("tipo_cadastro", "Qualquer")[1]
    assert perfil.limpar_valor("regiao1", "  Zona   Leste ") == ("Zona Leste", None)
    assert perfil.limpar_valor("regiao1", "") == (None, None)
