"""Apoio aos testes de importação.

Desde a Rodada 19 a importação só é confirmada com as DUAS planilhas (clientes e contratos), em arquivos
diferentes, e sem nenhum bloqueio (contrato sem cliente, documento inválido, vínculo incorreto). Os testes que
exercitam regras do cadastro de clientes usam `contratos_para` para montar uma planilha de contratos mínima
(um contrato por cliente aceito, sem coluna de valor) e confirmar as duas juntas, como a tela faz.

Sem coluna de valor na planilha de contratos, os valores do mês e a classificação dos clientes não mudam; com
planilha de contratos, o valor da planilha de clientes é ignorado (o valor vem sempre dos contratos).
"""
import io

from openpyxl import Workbook


def xlsx(rows, sheet="Planilha1") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def enviar_arquivo(client, conteudo: bytes, nome: str, papel: str | None = None) -> dict:
    data = {"arquivo": (io.BytesIO(conteudo), nome)}
    if papel:
        data["papel"] = papel
    res = client.post("/api/importacao/arquivo", data=data, content_type="multipart/form-data")
    assert res.status_code == 200, res.json
    return res.json


def contratos_para(linhas: list[dict], chave: str = "codigo", prefixo: str = "T") -> bytes:
    """Planilha de contratos com um contrato por cliente aceito na prévia (linhas da prévia dos clientes)."""
    rotulo = "Código do Cliente" if chave == "codigo" else "Documento Cliente"
    rows, vistos = [], set()
    for l in linhas:
        if l.get("status") == "rejeitado":
            continue
        k = l.get("codigo") if chave == "codigo" else l.get("cnpj")
        if not k or str(k).lower() in vistos:
            continue
        vistos.add(str(k).lower())
        rows.append([k, f"{prefixo}-{len(rows) + 1}"])
    return xlsx([[rotulo, "Número do Contrato"], *rows])


def corpo_duas(cli: dict, con: dict, chave: str, mes="2026-11", substituir=False, cli_map=None, con_map=None,
               arquivo_clientes="clientes.xlsx", arquivo_contratos="contratos.xlsx") -> dict:
    """Corpo de prévia/confirmação com as duas planilhas (`cli`/`con` = respostas do envio do arquivo)."""
    m = lambda info, outro: outro or info.get("mapeamento") or info.get("mapeamento_sugerido")
    return {"chave": chave, "mes_padrao": mes, "substituir_vazios": substituir,
            "arquivo_clientes": arquivo_clientes, "arquivo_contratos": arquivo_contratos,
            "clientes": {"token": cli["token"], "planilha": cli["planilha"], "mapeamento": m(cli, cli_map)},
            "contratos": {"token": con["token"], "planilha": con["planilha"], "mapeamento": m(con, con_map)}}


def confirmar_com_contratos(client, corpo_clientes: dict, linhas_previa: list[dict], esperado=200):
    """Confirma a planilha de clientes de `corpo_clientes` (formato de uma planilha ou {"clientes": ...}) junto com
    uma planilha de contratos mínima gerada a partir das linhas da prévia. Retorna a resposta da confirmação."""
    lado = corpo_clientes.get("clientes") or {k: corpo_clientes.get(k) for k in ("token", "planilha", "mapeamento")}
    chave = "codigo" if (lado.get("mapeamento") or {}).get("codigo") is not None else "cnpj"
    con = enviar_arquivo(client, contratos_para(linhas_previa, chave), "contratos.xlsx", "contratos")
    corpo = {"chave": chave, "mes_padrao": corpo_clientes.get("mes_padrao"),
             "substituir_vazios": bool(corpo_clientes.get("substituir_vazios")),
             "arquivo_clientes": corpo_clientes.get("arquivo_clientes") or corpo_clientes.get("arquivo"),
             "arquivo_contratos": "contratos.xlsx",
             "clientes": lado,
             "contratos": {"token": con["token"], "planilha": con["planilha"], "mapeamento": con["mapeamento"]}}
    res = client.post("/api/importacao/confirmar", json=corpo)
    if esperado is not None:
        assert res.status_code == esperado, res.json
    return res
