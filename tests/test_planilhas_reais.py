"""Validação com as planilhas REAIS (fora do repositório), no banco de TESTE.

Procura ../clientes.xls e ../contratos.xls ao lado da pasta do projeto (ou PLANILHAS_REAIS=<pasta>).
Sem os arquivos, os testes são pulados. Os dados reais nunca entram no repositório: são lidos pelo
mesmo código do navegador (static/planilhas.js, no Node), importados num schema temporário do banco de
teste (apagado ao final) e só contagens são exibidas.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PASTA = Path(os.environ.get("PLANILHAS_REAIS", ROOT.parent))
CLIENTES, CONTRATOS = PASTA / "clientes.xls", PASTA / "contratos.xls"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not (CLIENTES.is_file() and CONTRATOS.is_file() and NODE),
                                reason="planilhas reais (ou Node) não disponíveis nesta máquina")

RUNNER = r"""
const P = require(process.argv[1]); const fs = require("fs");
(async () => {
  const bytes = new Uint8Array(fs.readFileSync(process.argv[2]));
  const lido = await P.ler({ name: process.argv[3], size: bytes.length, bytes });
  process.stdout.write(JSON.stringify(lido));
})().catch((e) => { process.stderr.write(String(e)); process.exit(1); });
"""


def ler(caminho: Path) -> dict:
    res = subprocess.run([NODE, "-e", RUNNER, str(ROOT / "static" / "planilhas.js"), str(caminho), caminho.name],
                         capture_output=True, timeout=120)
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")
    return json.loads(res.stdout.decode("utf-8"))


def enviar(client, lido, papel, lote=1500):
    linhas = lido["abas"][0]
    token, res = None, None
    for i in range(0, len(linhas), lote):
        corpo = {"aba": 0, "linhas": linhas[i:i + lote], "final": i + lote >= len(linhas)}
        if token:
            corpo["token"] = token
        else:
            corpo.update(arquivo=lido["arquivo"], planilhas=lido["planilhas"])
        if corpo["final"]:
            corpo["papel"] = papel
        res = client.post("/api/importacao/lote", json=corpo)
        assert res.status_code == 200, res.json
        token = res.json["token"]
    return res.json


def importar(client, cli, con):
    """As duas planilhas juntas, como a tela: envio, prévia (validação) e confirmação."""
    up_c, up_k = enviar(client, cli, "clientes"), enviar(client, con, "contratos")
    lado = lambda up: {"token": up["token"], "planilha": up["planilha"], "mapeamento": up["mapeamento"]}
    corpo = {"clientes": lado(up_c), "contratos": lado(up_k), "chave": up_k["chave"], "mes_padrao": "2026-11",
             "arquivo_clientes": cli["arquivo"], "arquivo_contratos": con["arquivo"]}
    previa = client.post("/api/importacao/previa", json=corpo).json
    feito = client.post("/api/importacao/confirmar", json=corpo)
    assert feito.status_code == 200, feito.json
    return up_c, up_k, previa, feito.json


def test_planilhas_reais_identificadas_automaticamente(client):
    """Os dois arquivos reais, selecionados juntos (em qualquer ordem), são identificados pelos cabeçalhos."""
    lidos = [ler(CONTRATOS), ler(CLIENTES)]
    corpo = {"arquivos": [{"nome": l["arquivo"], "linhas": l["abas"][0][:200]} for l in lidos]}
    res = client.post("/api/importacao/identificar", json=corpo).json["arquivos"]
    assert {a["nome"]: a["papel"] for a in res} == {CONTRATOS.name: "contratos", CLIENTES.name: "clientes"}


def test_planilhas_reais_importadas_juntas(client, consulta):
    cli, con = ler(CLIENTES), ler(CONTRATOS)
    up_c, up_k, prev, feito = importar(client, cli, con)
    prev_c = prev_k = prev
    feito_c = feito_k = feito
    assert up_c["colunas_desconhecidas"] == [] and up_k["colunas_desconhecidas"] == []

    rc, rk = prev_c["resumo"], prev_k["resumo"]
    # validação: todos os contratos encontram o cliente; nada bloqueia
    assert rk["bloqueios"] == [] and rk["pode_confirmar"] is True and rk["contratos_sem_cliente"] == 0
    # clientes sem CPF/CNPJ (escritórios de contabilidade): cadastrados pelo nome, sem rejeição
    assert rc["clientes_sem_documento"] > 0 and not any(
        "Informe o código ou o CNPJ" in " ".join(l["erros"]) for l in prev_c["linhas"])
    tipos = {}
    for i in prev["inconsistencias"]:
        tipos[(i["planilha"], i["tipo"])] = tipos.get((i["planilha"], i["tipo"]), 0) + 1
    print("\nCLIENTES  processados=%d novos=%d atualizados=%d sem_alteracao=%d erros=%d" % (
        rc["clientes_lidos"], feito_c["clientes_novos"], feito_c["clientes_atualizados"],
        feito_c["clientes_sem_alteracao"], rc["linhas_rejeitadas"]))
    print("CONTRATOS processados=%d novos=%d atualizados=%d sem_alteracao=%d relacionados=%d nao_relacionados=%d "
          "rejeitados=%d" % (rk["contratos_lidos"], feito_k["contratos_novos"], feito_k["contratos_atualizados"],
                             feito_k["contratos_sem_alteracao"], rk["contratos_relacionados"],
                             rk["contratos_sem_cliente"], rk["contratos_rejeitados"]))
    print("inconsistências por tipo:", tipos)
    pessoas = consulta("SELECT dados_extras->>'pessoa', COUNT(*) FROM clientes GROUP BY 1 ORDER BY 1")
    print("clientes por tipo de pessoa:", [tuple(p) for p in pessoas])

    assert rc["clientes_lidos"] == len(cli["abas"][0]) - 1 or rc["clientes_lidos"] > 1000
    assert rk["contratos_lidos"] == 514
    assert feito_k["contratos_novos"] + rk["contratos_rejeitados"] == 514
    # relacionamento só por documento: nada relacionado por nome
    assert rk["contratos_relacionados"] == feito_k["contratos_novos"]

    # perfil comercial identificado a partir dos nomes reais e dos contratos relacionados
    perfil = feito_k["perfil"]
    print("perfil por tipo:", perfil["por_tipo"], "| dúvidas:", len(perfil["duvidas"]))
    linhas = [tuple(r) for r in consulta(
        "SELECT razao_social, tipo_cadastro, escritorio_contabil FROM clientes")]

    def ex(prefixo):   # (tipo, escritório) do cliente cujo nome começa assim
        achados = [r[1:] for r in linhas if (r[0] or "").startswith(prefixo)]
        assert len(achados) == 1, (prefixo, len(achados))
        return achados[0]

    assert ex("REVENDA ALESSANDRO")[0] == "Revenda"
    assert ex("ROUPA PHORTION MATRIZ")[1] == "CONTABILIDADE AAS.ASSESSORIA CONTABIL"
    assert ex("MERCADO MINI PRECO")[1] is None      # "SOLICITAR CONTATO" não vira nome de escritório
    assert ex("(INATIVO) HORTIFRUTI ALEXANDRINO LUCIANA")[:2] == ("Ex-cliente", "CONTABILIDADE BATISTA")
    assert perfil["por_tipo"].get("Revenda", 0) >= 4 and len(perfil["duvidas"]) < 30
    assert "Lead" not in perfil["por_tipo"]
    d = perfil["diagnostico"]
    print("DIAGNÓSTICO:", {c["rotulo"]: (c["identificados"], c["pendentes"]) for c in d["campos"]},
          d["situacao_contratual"], d["contabilidade"])
    assert d["nunca_classificados"] == 0 and d["situacao_contratual"]["Contratado"] > 400

    # Região 1 (Zona) e Região 2 (subdivisão) = tabela oficial de CEP, para todos os clientes reais
    from clientes import perfil as regras
    print("REGIÕES PELO CEP:", d["regiao1_cep"])
    com_regiao = 0
    for cep, r1, r2 in consulta("SELECT cep, regiao1, regiao2 FROM clientes"):
        achado = regras.regiao_por_cep(cep)
        assert (r1, r2) == ((achado["regiao1"], achado["regiao2"]) if achado else (None, None)), (cep, r1, r2)
        com_regiao += r1 is not None
    distintos1 = {r for (r,) in consulta("SELECT DISTINCT regiao1 FROM clientes WHERE regiao1 IS NOT NULL")}
    distintos2 = {r for (r,) in consulta("SELECT DISTINCT regiao2 FROM clientes WHERE regiao2 IS NOT NULL")}
    assert com_regiao > 1000 and distintos1 <= set(regras.REGIOES1_CEP) and distintos2 <= set(regras.REGIOES2_CEP)
    print("REGIÃO 1 distintas:", len(distintos1), "REGIÃO 2 distintas:", len(distintos2))

    # reimportação idêntica: nada novo, nada duplicado
    antes = [consulta(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("clientes", "contratos", "contrato_valores")]
    _, _, _, again_c = importar(client, cli, con)
    again_k = again_c
    depois = [consulta(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ("clientes", "contratos", "contrato_valores")]
    assert depois == antes
    assert again_c["clientes_novos"] == 0 and again_k["contratos_novos"] == 0
    assert again_c["clientes_atualizados"] == 0 and again_k["contratos_atualizados"] == 0
