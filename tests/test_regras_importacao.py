"""Rodada 19 — regras da importação de clientes e contratos.

- As duas planilhas são obrigatórias (arquivos diferentes); não se importa só clientes nem só contratos.
- Os contratos são relacionados aos clientes pelo CPF/CNPJ normalizado; contrato sem cliente é erro de validação.
- Bloqueiam a confirmação: contrato sem cliente, documento inválido, vínculo incorreto e conflito de clientes.
- Gravação tudo ou nada; relatório final com clientes/contratos novos e atualizados e erros.
- Cliente sem CPF/CNPJ e sem código: cadastrado pelo nome (código interno SD-), sem duplicar.
"""
import pytest

from apoio_importacao import corpo_duas, enviar_arquivo, xlsx
from clientes.importer import codigo_sem_documento

CNPJ_A, CNPJ_B, CNPJ_C = "11222333000181", "11444777000161", "45997418000153"
CNPJ_FORA = "98765432000198"   # válido, mas de nenhum cliente
H_CLI = ["Código", "Razão Social", "CNPJ", "Cidade", "UF"]
H_CON = ["Documento Cliente", "Nº Contrato", "Produto", "Valor Mensal"]


def clientes(*extra):
    return xlsx([H_CLI, [1, "Alfa LTDA", "11.222.333/0001-81", "Curitiba", "PR"],
                 [2, "Beta ME", CNPJ_B, "Recife", "PE"], *extra])


def contratos(*linhas):
    return xlsx([H_CON, *(linhas or ([CNPJ_A, "C-1", "Plano A", 600], ["11.444.777/0001-61", "C-2", "Plano B", 150]))])


def enviar_duas(client, cli_bytes, con_bytes):
    cli = enviar_arquivo(client, cli_bytes, "clientes.xlsx", "clientes")
    con = enviar_arquivo(client, con_bytes, "contratos.xlsx", "contratos")
    return cli, con, corpo_duas(cli, con, chave=con.get("chave") or "cnpj")


def contagem(consulta):
    return {t: consulta(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("clientes", "contratos", "contrato_valores")}


def tipos_bloqueio(resp):
    return {b["tipo"] for b in resp.json["bloqueios"]}


# ----------------------------------------------------------------------------- dois arquivos obrigatórios

def test_confirmacao_exige_as_duas_planilhas(client, consulta):
    cli, con, corpo = enviar_duas(client, clientes(), contratos())
    so_clientes = {k: v for k, v in corpo.items() if k != "contratos"}
    so_contratos = {k: v for k, v in corpo.items() if k != "clientes"}
    for parcial in (so_clientes, so_contratos):
        res = client.post("/api/importacao/confirmar", json=parcial)
        assert res.status_code == 400 and "dois arquivos" in res.json["erro"]
    # formato antigo de uma planilha só também é recusado
    res = client.post("/api/importacao/confirmar", json={"token": cli["token"], "planilha": cli["planilha"],
                                                        "mapeamento": cli["mapeamento"], "mes_padrao": "2026-11"})
    assert res.status_code == 400
    # a prévia de uma planilha só continua disponível, com o bloqueio indicado
    prev = client.post("/api/importacao/previa", json=so_clientes)
    assert prev.status_code == 200 and prev.json["resumo"]["pode_confirmar"] is False
    assert "falta_contratos" in {b["tipo"] for b in prev.json["resumo"]["bloqueios"]}
    assert contagem(consulta) == {"clientes": 0, "contratos": 0, "contrato_valores": 0}


def test_mesmo_arquivo_nos_dois_campos_e_recusado(client, consulta):
    cli, _, corpo = enviar_duas(client, clientes(), contratos())
    corpo["contratos"] = dict(corpo["clientes"])
    res = client.post("/api/importacao/confirmar", json=corpo)
    assert res.status_code == 400 and "arquivos diferentes" in res.json["erro"]
    assert contagem(consulta)["clientes"] == 0


def test_duas_planilhas_validas_gravam_e_relatam(client, consulta):
    _, _, corpo = enviar_duas(client, clientes(), contratos())
    prev = client.post("/api/importacao/previa", json=corpo)
    r = prev.json["resumo"]
    assert r["pode_confirmar"] is True and r["bloqueios"] == []
    assert (r["contratos_lidos"], r["contratos_relacionados"], r["contratos_sem_cliente"]) == (2, 2, 0)
    feito = client.post("/api/importacao/confirmar", json=corpo)
    assert feito.status_code == 200, feito.json
    f = feito.json
    assert (f["clientes_novos"], f["clientes_atualizados"], f["contratos_novos"], f["contratos_atualizados"]) == (2, 0, 2, 0)
    assert f["linhas_rejeitadas"] == 0
    assert contagem(consulta) == {"clientes": 2, "contratos": 2, "contrato_valores": 2}
    # reimportação com um valor alterado: atualiza, sem duplicar
    _, _, corpo2 = enviar_duas(client, clientes(), contratos([CNPJ_A, "C-1", "Plano A", 700],
                                                            [CNPJ_B, "C-2", "Plano B", 150]))
    f2 = client.post("/api/importacao/confirmar", json=corpo2).json
    assert (f2["clientes_novos"], f2["contratos_novos"], f2["contratos_atualizados"]) == (0, 0, 1)
    assert contagem(consulta) == {"clientes": 2, "contratos": 2, "contrato_valores": 2}


# ----------------------------------------------------------------------------- bloqueios

def _bloqueado(client, consulta, cli_bytes, con_bytes, tipo):
    antes = contagem(consulta)
    _, _, corpo = enviar_duas(client, cli_bytes, con_bytes)
    prev = client.post("/api/importacao/previa", json=corpo)
    assert prev.status_code == 200 and prev.json["resumo"]["pode_confirmar"] is False
    assert tipo in {b["tipo"] for b in prev.json["resumo"]["bloqueios"]}
    res = client.post("/api/importacao/confirmar", json=corpo)
    assert res.status_code == 400 and tipo in tipos_bloqueio(res) and "Nada foi gravado" in res.json["erro"]
    assert contagem(consulta) == antes
    return prev.json


def test_contrato_sem_cliente_bloqueia_tudo(client, consulta):
    prev = _bloqueado(client, consulta, clientes(),
                      contratos([CNPJ_A, "C-1", "Plano A", 600], [CNPJ_FORA, "C-9", "Plano X", 10]),
                      "contratos_sem_cliente")
    msg = [b for b in prev["resumo"]["bloqueios"] if b["tipo"] == "contratos_sem_cliente"][0]
    assert msg["quantidade"] == 1 and "sem o cliente correspondente" in msg["mensagem"]
    sem = [i for i in prev["inconsistencias"] if i["tipo"] == "sem_cliente"]
    assert len(sem) == 1 and sem[0]["identificacao"] == "C-9"


def test_contrato_nao_relaciona_pelo_nome(client, consulta):
    # mesmo nome do cliente, mas CPF/CNPJ de ninguém: não pode ser vinculado pelo nome
    _bloqueado(client, consulta, clientes(),
               xlsx([["Documento Cliente", "Cliente", "Nº Contrato"], [CNPJ_FORA, "Alfa LTDA", "C-1"]]),
               "contratos_sem_cliente")


def test_documento_invalido_no_contrato_bloqueia(client, consulta):
    _bloqueado(client, consulta, clientes(), contratos([CNPJ_A, "C-1", "Plano A", 600], ["123", "C-2", "Plano", 10]),
               "contratos_invalido")


def test_contrato_de_outro_cliente_bloqueia(client, consulta):
    _, _, corpo = enviar_duas(client, clientes(), contratos())
    assert client.post("/api/importacao/confirmar", json=corpo).status_code == 200
    # o contrato C-1 já é do cliente Alfa: vir com o CNPJ do Beta é vínculo incorreto
    _bloqueado(client, consulta, clientes(), contratos([CNPJ_B, "C-1", "Plano A", 600], [CNPJ_B, "C-2", "Plano B", 150]),
               "contratos_conflito")


def test_conflito_de_identificacao_do_cliente_bloqueia(client, consulta):
    _, _, corpo = enviar_duas(client, clientes(), contratos())
    assert client.post("/api/importacao/confirmar", json=corpo).status_code == 200
    # código 1 (Alfa) com o CNPJ do Beta
    _bloqueado(client, consulta, xlsx([H_CLI, [1, "Alfa LTDA", CNPJ_B, "Curitiba", "PR"]]), contratos(),
               "clientes_conflito")


def test_falha_na_gravacao_nao_deixa_nada_parcial(client, consulta, monkeypatch):
    from clientes import importer
    _, _, corpo = enviar_duas(client, clientes(), contratos())

    def falha(*a, **k):
        raise RuntimeError("falha simulada")
    monkeypatch.setattr(importer, "gravar_pagamentos", falha)
    assert client.post("/api/importacao/confirmar", json=corpo).status_code == 500
    assert contagem(consulta) == {"clientes": 0, "contratos": 0, "contrato_valores": 0}


# ----------------------------------------------------------------------------- cliente sem CPF/CNPJ

def test_cliente_sem_documento_e_cadastrado_pelo_nome_sem_duplicar(client, consulta):
    cli = clientes([None, "Escritório Contábil Ômega", None, "Natal", "RN"])
    _, _, corpo = enviar_duas(client, cli, contratos())
    prev = client.post("/api/importacao/previa", json=corpo).json
    assert prev["resumo"]["clientes_sem_documento"] == 1 and prev["resumo"]["pode_confirmar"] is True
    aviso = [i for i in prev["inconsistencias"] if i["tipo"] == "sem_documento"]
    assert len(aviso) == 1 and aviso[0]["identificacao"].startswith("SD-")
    feito = client.post("/api/importacao/confirmar", json=corpo).json
    assert feito["clientes_novos"] == 3
    codigo = codigo_sem_documento("ESCRITORIO CONTABIL OMEGA")   # mesmo nome, sem acentos/maiúsculas
    assert consulta("SELECT razao_social FROM clientes WHERE codigo = %s", (codigo,))[0][0] == "Escritório Contábil Ômega"
    # reimportação: reconhece pelo nome e não cria outro cadastro
    _, _, corpo2 = enviar_duas(client, clientes([None, "Escritorio contabil omega", None, "Mossoró", "RN"]), contratos())
    f2 = client.post("/api/importacao/confirmar", json=corpo2).json
    assert f2["clientes_novos"] == 0 and f2["clientes_atualizados"] == 1
    assert contagem(consulta)["clientes"] == 3
    assert consulta("SELECT cidade FROM clientes WHERE codigo = %s", (codigo,))[0][0] == "Mossoró"


def test_sem_documento_com_mesmo_nome_de_cliente_com_documento_nao_cria_outro(client, consulta):
    cli = clientes([None, "Beta ME", None, "Recife", "PE"])     # Beta ME já está na planilha com CNPJ
    _, _, corpo = enviar_duas(client, cli, contratos())
    prev = client.post("/api/importacao/previa", json=corpo).json
    linha = [l for l in prev["linhas"] if l["linha"] == 4][0]
    assert linha["status"] == "sem_alteracao" and "mesmo nome" in " ".join(linha["avisos"])
    feito = client.post("/api/importacao/confirmar", json=corpo).json
    assert feito["clientes_novos"] == 2 and contagem(consulta)["clientes"] == 2


@pytest.mark.parametrize("nome", ["Ômega Ltda", "OMEGA LTDA", "  omega   ltda "])
def test_codigo_sem_documento_estavel(nome):
    assert codigo_sem_documento(nome) == codigo_sem_documento("Omega Ltda")
    assert codigo_sem_documento(nome).startswith("SD-") and len(codigo_sem_documento(nome)) == 11
