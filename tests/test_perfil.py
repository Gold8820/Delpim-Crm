"""Perfil comercial: identificação automática pelos padrões de nome (exemplos reais fornecidos)."""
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

@pytest.mark.parametrize("cep,bairro,r1,r2", [   # Região 1 = REGIAO_DA_PLANILHA pelo CEP; Região 2 = o campo Bairro
    ("03726-000", "Cangaíba", "Zn Leste 8", "Cangaíba"),
    ("01001000", "Sé", "Centro 1", "Sé"),
    ("07171-010", "Cidade Jardim Cumbica", "Guarulhos – SP", "Cidade Jardim Cumbica"),   # município: nome exato
    ("08200-100", "Itaquera", "Zn Leste 12", "Itaquera"),       # linha da tabela escrita como faixa (08200 a 08299)
    ("08299999", None, "Zn Leste 12", None),
    ("97650-000", "Centro", None, "Centro"),                      # fora da tabela: Região 1 não é inventada
    (None, "Penha", None, "Penha"),                               # sem CEP: nada de zona genérica pelo bairro
    ("0372", "Penha", None, "Penha"),                             # CEP incompleto
    ("03634-000", "Penha (Zona Leste)", perfil.regiao_por_cep("03634000")["regiao"], "Penha (Zona Leste)"),
])
def test_regiao1_pela_tabela_de_cep(cep, bairro, r1, r2):
    v, d = ident("X * MERCADO X", cep=cep, bairro=bairro, cidade="São Paulo")
    assert (v["regiao1"], v["regiao2"]) == (r1, r2) and not d


def test_tabela_de_cep_oficial():
    """81 classificações, nomes exatamente como na tabela (não viram nomes genéricos de Zona)."""
    assert len(perfil.REGIOES_CEP) == 81 and perfil.regioes_cep.TOTAL_PREFIXOS == 8479
    for nome in ("Centro 1", "Centro 6", "Zn Leste 1", "Zn Leste 12", "Zn Norte 6", "Zn Oeste 8", "Zn Sul 8",
                 "Guarulhos – SP", "Osasco – SP", "Campinas", "Arujá – SP", "Barueri – SP", "Santo André – SP",
                 "Louveira - SP"):
        assert nome in perfil.REGIOES_CEP
    assert not any(r.startswith("Zona ") for r in perfil.REGIOES_CEP)
    achado = perfil.regiao_por_cep("01001-000")
    assert achado == {"prefixo": "01001", "regiao": "Centro 1",
                      "bairros_atendidos": "CENTRO – Sé / Santa Efigênia /República / Centro"}
    resumo = {r["regiao"]: r for r in perfil.resumo_tabela_cep()}
    assert len(resumo) == 81 and resumo["Guarulhos – SP"]["prefixos"] == 400
    assert sum(r["prefixos"] for r in resumo.values()) == 8479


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
        assert perfil.regiao_por_cep(f"{prefixo:05d}000") == {"prefixo": f"{prefixo:05d}", "regiao": regiao,
                                                              "bairros_atendidos": bairros}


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
                          {"tipo_cadastro": "Cliente", "regiao1": "Zn Leste 8", "regiao1_cep": "03726"})
    assert v["regiao1"] == "Zona Leste" and "regiao1" in m
    # mesmo CEP de antes: o manual fica
    antigo = {**auto, "regiao1": "Zn Leste 8", "regiao1_cep": "03726"}
    v, m = perfil.mesclar(atual, antigo, manuais, {"tipo_cadastro": "Cliente", "regiao1": "Zn Leste 8", "regiao1_cep": "03726"})
    assert v["regiao1"] == "Zona Leste" and "regiao1" in m
    # CEP novo sem correspondência: o manual fica
    v, m = perfil.mesclar(atual, antigo, manuais, {"tipo_cadastro": "Cliente", "regiao1": None, "regiao1_cep": None})
    assert v["regiao1"] == "Zona Leste" and "regiao1" in m
    # CEP mudou para outro prefixo da tabela: informação nova e suficiente substitui
    v, m = perfil.mesclar(atual, antigo, manuais, {"tipo_cadastro": "Cliente", "regiao1": "Centro 1", "regiao1_cep": "01001"})
    assert v["regiao1"] == "Centro 1" and "regiao1" not in m
    # contrato novo (tipo "Cliente", deduzido) nunca substitui um tipo manual
    v, _ = perfil.mesclar(atual, {"tipo_cadastro": None}, {"tipo_cadastro"}, {"tipo_cadastro": "Cliente"})
    assert v["tipo_cadastro"] == "Revenda"


def test_limpar_valor():
    assert perfil.limpar_valor("tipo_cadastro", "Revenda") == ("Revenda", None)
    assert perfil.limpar_valor("tipo_cadastro", "Qualquer")[1]
    assert perfil.limpar_valor("regiao1", "  Zona   Leste ") == ("Zona Leste", None)
    assert perfil.limpar_valor("regiao1", "") == (None, None)
