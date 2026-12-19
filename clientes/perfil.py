"""Perfil comercial do cliente: classificação automática a partir dos padrões de nome do cadastro.

Campos (colunas da tabela clientes):
  tipo_cadastro        Ex-cliente ((INATIVO)), Revenda, Fornecedor, Contabilidade (explícitos no nome) ou Cliente
  escritorio_contabil  escritório de contabilidade VINCULADO ao cliente (não é a categoria do cliente)
  regiao1              coluna Zona da planilha de regiões (Centro, Zona Leste, Zona Norte, Zona Oeste, Zona Sul ou o
                       município, ex. Guarulhos – SP): 46 valores, pelo CEP.
  regiao2              lista oficial de Região 2 (coluna REGIAO enviada pelo usuário: 58 nomes como GUARULHOS, SÃO
                       MATEUS, BRÁS, CANGAÍBA), exatamente como na lista. Vem do bairro reduzido da tabela de CEP
                       (início de "Bairros atendidos"); bairro que não está na lista → Região 2 vazia.
                       As duas vêm da tabela oficial por prefixo de 5 dígitos do CEP; sem correspondência ficam vazias
                       (nunca inventadas). As subdivisões da tabela (Centro 1, Zn Leste 3...) só servem para a Zona.
A situação contratual (Contratado / Cliente sem contrato) não é guardada: vem sempre dos contratos relacionados.
Expressões como "CONTABILIDADE NÃO UTILIZA" e "SOLICITAR CONTATO" são reconhecidas só para não virarem nome de
escritório. O ramo de atividade é o campo `segmento` do cadastro (coluna Ramo Atividade da planilha).
O vendedor responsável é o campo `vendedor` do cadastro (importado quando a planilha traz a coluna).

Padrão dos nomes nas planilhas reais: "RAZÃO SOCIAL * NOME FANTASIA * CONTABILIDADE", com prefixos entre
parênteses como (INATIVO) e (SEM CONTRATO). Quando a identificação é duvidosa, o campo fica vazio e o motivo vai
para o relatório de inconsistências.

Edição manual: o campo editado à mão entra em `perfil_manual` e não é sobrescrito em importações futuras, a não
ser que a informação da planilha que gerou o valor automático MUDE (por exemplo, o nome passou a ter (INATIVO)).
`perfil_auto` guarda o último valor automático de cada campo para essa comparação.
"""
from __future__ import annotations

import bisect
import json
import re
import unicodedata

from . import regioes_cep

TIPOS = ("Cliente", "Ex-cliente", "Revenda", "Fornecedor", "Contabilidade")
SITUACOES_CONTRATUAIS = ("Contratado", "Cliente sem contrato")
CAMPOS = ("tipo_cadastro", "escritorio_contabil", "regiao1", "regiao2")
ROTULOS = {
    "tipo_cadastro": "Tipo de cadastro",
    "escritorio_contabil": "Escritório de contabilidade",
    "regiao1": "Região 1",
    "regiao2": "Região 2",
}
MAX_LEN = 120
# "Cliente" é o valor padrão (nenhuma marcação no nome): não substitui uma classificação manual.
_TIPOS_FRACOS = {"Cliente"}


# --------------------------------------------------------------------------- texto

def norm(texto) -> str:
    """Maiúsculas, sem acentos e com espaços simples."""
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", s).strip()


def _chave(texto) -> str:
    return re.sub(r"[^A-Z0-9]", "", norm(texto))


_TAG = re.compile(r"^\(([^()]*)\)\s*")
# "CONTAB\w*" cobre os erros de digitação das planilhas reais (CONTABILDIADE, CONTABLIDADE, CONTABILIDAE...)
_CONTAB_INI = re.compile(r"^(CONTAB\w*|CONTADORA?|ESCRITORIO( DE)? CONTAB\w*|ORGANIZACAO CONTAB\w*|ASSESSORIA CONTAB\w*)\b")
_CONTAB_FIM = re.compile(r"\b(CONTADORA?|CONTAB\w*)$")    # "ERIVALDO CONTADOR", "AGEF CONTABILIDADE"
_CONTAB_PALAVRA = re.compile(r"\b(CONTAB\w*|CONTADORA?)\b")
_NAO_UTILIZA = re.compile(r"\b(CONTAB\w*|CONTADOR) NAO UTILIZA\b|\bNAO TEM CONTAB|\bSEM CONTAB")
_SOLICITAR = re.compile(r"\bSOLICITAR\b")
_PALAVRAS_CONTABEIS = {"CONTABILIDADE", "CONTABIL", "CONTADOR", "CONTADORA", "ESCRITORIO", "DE", "ORGANIZACAO",
                       "ASSESSORIA", "E", "N", "A", "NA"}
_TELEFONE = re.compile(r"\(?\b\d{2}\)?\s*\d{4,5}\s*-?\s*\d{4}\b-?|\b\d{4,5}-\d{4}\b-?")


def _sem_parenteses(seg: str) -> str:
    """Tira o conteúdo entre parênteses (informação auxiliar) e o '(' inicial sem fechamento."""
    s = seg.strip()
    if s.startswith("(") and s.count("(") > s.count(")"):
        s = s[1:]
    s = re.sub(r"\([^()]*\)", " ", s)
    s = re.sub(r"\([^)]*$", " ", s)          # "(REVENDA DIOGO" sem fechamento, no fim
    s = s.replace(")", " ")
    s = re.sub(r"^[^A-Z0-9]+", "", s)       # sujeira no início ("`CONTABILIDADE JMS")
    return re.sub(r"\s+", " ", s).strip(" -")


def _analisar(texto) -> dict:
    """Prefixos entre parênteses (tags) e partes separadas por asterisco, já limpas."""
    t = norm(texto)
    tags = []
    while (m := _TAG.match(t)):
        tags.append(m.group(1).strip())
        t = t[m.end():]
    partes = []
    for bruto in t.split("*"):
        for pedaco in re.split(r"\s-\s*(?=(?:CONTAB|CONTADOR|NAO TEM CONTAB))", bruto):   # "MERCADO X - CONTABILIDADE Y"
            limpo = _sem_parenteses(pedaco)
            if limpo:
                partes.append({"texto": limpo, "tipo": _tipo_parte(limpo)})
    return {"tags": tags, "partes": partes}


def _tipo_parte(s: str) -> str | None:
    if _NAO_UTILIZA.search(s):
        return "nao_utiliza"
    if _SOLICITAR.search(s):
        return "solicitar"
    sem_sufixo = re.sub(r"(\s+-?\s*(LTDA|ME|EPP|EIRELI|S/?S|S/?A)\.?)+$", "", s)
    if _CONTAB_INI.match(s) or _CONTAB_FIM.search(sem_sufixo):
        return "escritorio"
    return None


def _comeca(partes: list[dict], palavra: str) -> bool:
    return bool(partes) and re.match(rf"{palavra}\b", partes[0]["texto"]) is not None


def _nome_escritorio(texto: str) -> str | None:
    s = re.sub(r"\s+", " ", _TELEFONE.sub(" ", texto)).strip(" -.")
    resto = [w.replace(".", "") for w in re.findall(r"[A-Z0-9][A-Z0-9.]*", s)]   # "R.A", "W.B": iniciais
    resto = [w for w in resto if w not in _PALAVRAS_CONTABEIS and not w.isdigit()]
    return s[:MAX_LEN] if any(re.search(r"[A-Z].*[A-Z]", w) for w in resto) else None


# --------------------------------------------------------------------------- regiões

# Tabela oficial (dados/base_cep_regioes_bairros_atendidos.csv → clientes/regioes_cep.py): uma classificação
# regional por prefixo de 5 dígitos do CEP. Os nomes são usados exatamente como estão na tabela.
REGIOES_CEP = regioes_cep.REGIOES
_INICIOS = [f[0] for f in regioes_cep.FAIXAS]


# Região 1 = coluna Zona da planilha original. Na planilha, a Zona é sempre a subdivisão (terceira coluna) sem o
# número: "Zn Leste 7" → "Zona Leste", "Centro 3" → "Centro"; nos municípios as duas colunas trazem o mesmo nome.
# (Conferido nas 479 linhas da planilha de contratos com as duas colunas: nenhuma divergência.) Dá os 46 valores.
_ZONA_DA_SUBDIVISAO = {"CENTRO": "Centro", "ZN LESTE": "Zona Leste", "ZN NORTE": "Zona Norte",
                       "ZN OESTE": "Zona Oeste", "ZN SUL": "Zona Sul"}


def zona_da_subdivisao(subdivisao: str) -> str:
    """Região 1 (Zona) correspondente a uma subdivisão da tabela (Região 2)."""
    base = re.sub(r"\s*\d+$", "", subdivisao).strip()
    return _ZONA_DA_SUBDIVISAO.get(norm(base), subdivisao)


# Região 2 = lista oficial enviada pelo usuário (coluna REGIAO: 480 registros, 58 nomes únicos), nomes exatamente
# como estão na lista. É o bairro reduzido da tabela de CEP; as subdivisões (Centro 1, Zn Leste 3...) não entram.
REGIOES2_OFICIAIS = (
    'ANÁLIA FRANCO', 'ARARAQUARA', 'ARUJÁ', 'BOM RETIRO', 'BRASILÂNDIA', 'BRÁS', 'CACHOEIRINHA', 'CAMPO BELO',
    'CAMPO LIMPO', 'CAMPO LIMPO PAULISTA', 'CANGAÍBA', 'CARAPICUÍBA', 'CARRÃO E ARICANDUVA', 'CASA VERDE',
    'CENTRO', 'CIDADE ADEMAR', 'CIDADE DUTRA E GRAJAÚ', 'CONSOLAÇÃO', 'DIADEMA', 'ERMELINO MATARAZZO',
    'FERRAZ DE VASCONCELOS', 'FRANCISCO MORATO', 'FRANCO DA ROCHA', 'GUAIANAZES', 'GUARAPIRANGA', 'GUARULHOS',
    'IPIRANGA', 'ITAIM PAULISTA', 'ITAQUAQUECETUBA', 'ITAQUERA', 'JAGUARÉ E LEOPOLDINA', 'JARDINS', 'JUNDIAI',
    'LAPA E PERDIZES', 'LIBERDADE', 'LIMÃO', 'LOUVEIRA', 'MAUÁ', 'MOGI DAS CRUZES', 'MOÓCA', 'PENHA', 'PERUS',
    'PINHEIROS', 'SANTANA', 'SANTO ANDRÉ', 'SANTOS', 'SAÚDE E VILA MARIANA (LESTE)', 'SUZANO',
    'SÃO BERNARDO DO CAMPO', 'SÃO CAETANO DO SUL', 'SÃO LUCAS', 'SÃO MATEUS', 'SÃO MIGUEL PAULISTA',
    'TABOÃO DA SERRA', 'TREMEMBÉ', 'VILA BUARQUE', 'VILA MARIA', 'VILA MATILDE',
)
_REGIAO2_POR_CHAVE = {norm(r): r for r in REGIOES2_OFICIAIS}
REGIOES2_CEP = REGIOES2_OFICIAIS
REGIOES1_CEP = tuple(dict.fromkeys(zona_da_subdivisao(r) for r in REGIOES_CEP))


def regiao2_oficial(nome) -> str | None:
    """Nome da lista oficial de Região 2 que corresponde a `nome` (sem diferença de maiúsculas/acentos), ou None."""
    return _REGIAO2_POR_CHAVE.get(norm(nome or "")) if nome else None


def _ordem(nome):
    capital = 0 if re.match(r"(CENTRO|ZN|ZONA)\b", norm(nome)) else 1
    return [capital] + [(0, int(p), "") if p.isdigit() else (1, 0, norm(p)) for p in re.split(r"(\d+)", nome) if p]


def regioes_ordenadas(campo: str = "regiao2") -> list[str]:
    """Catálogo oficial do campo, na ordem das telas. Região 1: primeiro a capital (Centro, Zona Leste...), depois
    os municípios em ordem alfabética. Região 2: a lista oficial em ordem alfabética."""
    if campo == "regiao1":
        return sorted(REGIOES1_CEP, key=_ordem)
    return sorted(REGIOES2_OFICIAIS, key=norm)


def bairro_reduzido(bairros_atendidos: str) -> str:
    """Nome curto do bairro: o início de "Bairros atendidos" ("CENTRO – Sé / ..." → "CENTRO"), sem o " - SP"."""
    curto = re.split(r"\s*–", bairros_atendidos or "", maxsplit=1)[0]
    return re.sub(r"\s+-\s+SP$", "", curto).strip()


def prefixo_cep(cep) -> str | None:
    """Os 5 primeiros dígitos de um CEP válido (8 dígitos depois de tirar pontuação), ou None."""
    digitos = re.sub(r"\D", "", str(cep or ""))
    return digitos[:5] if len(digitos) == 8 else None


def regiao_por_cep(cep) -> dict | None:
    """{"prefixo", "regiao1", "regiao2", "subdivisao", "bairros_atendidos", "bairro_reduzido"} da tabela oficial, ou
    None sem CEP válido / sem correspondência. regiao2 é None quando o bairro reduzido não está na lista oficial."""
    prefixo = prefixo_cep(cep)
    if prefixo is None:
        return None
    n = int(prefixo)
    k = bisect.bisect_right(_INICIOS, n) - 1
    if k < 0:
        return None
    ini, fim, r, b = regioes_cep.FAIXAS[k]
    if not ini <= n <= fim:
        return None
    sub, bairros = regioes_cep.REGIOES[r], regioes_cep.BAIRROS[b]
    curto = bairro_reduzido(bairros)
    return {"prefixo": prefixo, "regiao1": zona_da_subdivisao(sub), "regiao2": regiao2_oficial(curto),
            "subdivisao": sub, "bairros_atendidos": bairros, "bairro_reduzido": curto}


def resumo_tabela_cep() -> list[dict]:
    """Linhas da tabela de CEP agrupadas por Região 1 e bairro reduzido, com a Região 2 da lista oficial (None quando
    o bairro não está na lista), a quantidade de prefixos e os bairros atendidos (para Configurações)."""
    grupos: dict[tuple, dict] = {}
    for ini, fim, r, b in regioes_cep.FAIXAS:
        bairros = regioes_cep.BAIRROS[b]
        r1, curto = zona_da_subdivisao(regioes_cep.REGIOES[r]), bairro_reduzido(bairros)
        item = grupos.setdefault((r1, curto), {"regiao1": r1, "regiao2": regiao2_oficial(curto),
                                               "bairro_reduzido": curto, "prefixos": 0, "bairros_atendidos": []})
        item["prefixos"] += fim - ini + 1
        if bairros not in item["bairros_atendidos"]:
            item["bairros_atendidos"].append(bairros)
    return sorted(grupos.values(), key=lambda x: (_ordem(x["regiao1"]), x["regiao2"] is None,
                                                  norm(x["regiao2"] or x["bairro_reduzido"])))


def identificar_regiao(cep) -> tuple[str | None, str | None, str | None]:
    """(região 1, região 2, prefixo do CEP usado), as duas da tabela oficial pelo CEP. Sem correspondência segura
    (sem CEP válido ou prefixo fora da tabela) as duas ficam vazias: nunca inventadas nem copiadas de outro campo."""
    achado = regiao_por_cep(cep)
    return (achado["regiao1"], achado["regiao2"], achado["prefixo"]) if achado else (None, None, None)


REGIOES = ("regiao1", "regiao2")
CHAVE_CEP = "regioes_cep_v2"   # prefixo do CEP usado na última classificação de Região 1 e 2 (em perfil_auto)
CHAVE_CEP_ANTERIOR = "regioes_cep"   # mesma informação, gravada pela regra anterior (Região 2 = subdivisão)


# --------------------------------------------------------------------------- identificação

def identificar(razao, fantasia, *, cep=None, bairro=None, cidade=None, ramo=None,
                tem_contrato=False) -> tuple[dict, list[tuple[str, str]]]:
    """Valores automáticos dos campos do perfil e as dúvidas encontradas [(campo, motivo)]."""
    raz, fan = _analisar(razao), _analisar(fantasia)
    duvidas: list[tuple[str, str]] = []
    tags = raz["tags"] + fan["tags"]
    # partes da referência do nome fantasia: o campo Nome Fantasia, se preenchido; senão a Razão Social
    fonte = fan if fan["partes"] else raz

    inativo = any(re.match(r"INATIV[OA]\b", t) for t in tags)
    fornecedor = _comeca(fan["partes"], "FORNECEDOR") or _comeca(raz["partes"], "FORNECEDOR")
    revenda = _comeca(fonte["partes"], "REVENDA") or _comeca(raz["partes"], "REVENDA") or (
        len(raz["partes"]) > 1 and raz["partes"][1]["tipo"] is None and _comeca(raz["partes"][1:], "REVENDA"))
    # a própria empresa é um escritório contábil: todas as partes do nome fantasia são de contabilidade
    contabilidade = bool(fonte["partes"]) and all(p["tipo"] == "escritorio" for p in fonte["partes"])

    # --- tipo de cadastro: (INATIVO) → Ex-cliente; REVENDA/FORNECEDOR/escritório contábil explícitos; senão Cliente.
    #     (a situação contratual é outro campo: vem dos contratos relacionados, não do nome)
    if inativo:
        tipo = "Ex-cliente"
    elif fornecedor:
        tipo = "Fornecedor"
    elif revenda:
        tipo = "Revenda"
    elif contabilidade:
        tipo = "Contabilidade"
    else:
        tipo = "Cliente"

    # --- escritório de contabilidade (não para o próprio escritório contábil). "NÃO UTILIZA" / "SOLICITAR CONTATO"
    #     são partes de situação: nunca viram nome de escritório.
    escritorio = None
    if tipo != "Contabilidade" and not contabilidade:
        def escritorios(analise):
            nomes, sem_nome = {}, False
            for p in analise["partes"]:
                if p["tipo"] == "escritorio":
                    nome = _nome_escritorio(p["texto"])
                    if nome:
                        nomes.setdefault(_chave(nome), nome)
                    else:
                        sem_nome = True
            return nomes, sem_nome

        de_fan, vazio_fan = escritorios(fan)
        de_raz, vazio_raz = escritorios(raz)
        candidatos = de_fan or de_raz
        if len(candidatos) > 1:
            duvidas.append(("escritorio_contabil", "mais de um escritório no nome (" + ", ".join(candidatos.values()) + ")."))
        elif de_fan and de_raz and set(de_fan) != set(de_raz):
            duvidas.append(("escritorio_contabil", f"a razão social indica “{next(iter(de_raz.values()))}” e o nome "
                                                   f"fantasia indica “{next(iter(de_fan.values()))}”."))
        elif candidatos:
            escritorio = next(iter(candidatos.values()))
        elif vazio_fan or vazio_raz:
            duvidas.append(("escritorio_contabil", "contabilidade citada sem o nome do escritório."))
        if escritorio is None and not candidatos and not (vazio_fan or vazio_raz):
            soltas = [p["texto"] for p in fan["partes"] + raz["partes"]
                      if p["tipo"] is None and _CONTAB_PALAVRA.search(p["texto"])]
            if soltas:
                duvidas.append(("escritorio_contabil", f"menção a contabilidade fora do padrão (“{soltas[0]}”)."))

    regiao1, regiao2, _ = identificar_regiao(cep)

    valores = {"tipo_cadastro": tipo, "escritorio_contabil": escritorio, "regiao1": regiao1, "regiao2": regiao2}
    return valores, duvidas


# --------------------------------------------------------------------------- banco

def _json(value, padrao):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return padrao
    return value if isinstance(value, type(padrao)) else padrao


def _do_catalogo(campo: str, valor) -> str | None:
    """O valor no nome exato do catálogo oficial do campo (sem diferença de maiúsculas/acentos), ou None."""
    if not valor:
        return None
    if campo == "regiao2":
        return regiao2_oficial(valor)
    return next((r for r in REGIOES1_CEP if norm(r) == norm(valor)), None)


def mesclar(atual: dict, auto_antigo: dict, manuais: set, novo_auto: dict) -> tuple[dict, set]:
    """Valor final de cada campo, respeitando as edições manuais. Retorna (valores, manuais).

    Região 1 / Região 2 editadas à mão só são substituídas quando o CEP do cliente muda para outro prefixo que tem
    correspondência na tabela (`regioes_cep` em perfil_auto guarda o prefixo usado). A troca de regra não apaga um
    valor manual. Cliente ainda não classificado pela regra atual e sem correspondência na tabela mantém o valor
    atual quando ele é do catálogo oficial do campo, no nome exato do catálogo (correção só com correspondência
    segura); valor fora do catálogo (ex.: "Centro 1" da regra anterior na Região 2) sai."""
    valores, manuais = {}, set(manuais)
    legado = CHAVE_CEP not in auto_antigo
    sem_cep = novo_auto.get(CHAVE_CEP) is None
    for campo in CAMPOS:
        novo = novo_auto.get(campo)
        if campo in REGIOES and campo not in manuais and novo is None and legado and sem_cep:
            valores[campo] = _do_catalogo(campo, atual.get(campo))
            continue
        if campo in manuais:
            if campo in REGIOES:
                cep_antigo = auto_antigo.get(CHAVE_CEP, auto_antigo.get(CHAVE_CEP_ANTERIOR))
                mudou = novo is not None and cep_antigo is not None and novo_auto.get(CHAVE_CEP) != cep_antigo
            else:
                mudou = novo is not None and novo != auto_antigo.get(campo)
            if mudou and not (campo == "tipo_cadastro" and novo in _TIPOS_FRACOS):
                valores[campo] = novo
                manuais.discard(campo)
            else:
                valores[campo] = atual.get(campo)
        else:
            valores[campo] = novo
    return valores, manuais


def reclassificar(db, ids: list[int] | None = None) -> dict:
    """Recalcula o perfil dos clientes (todos, ou só `ids`) e grava o que mudou. Não faz commit.

    Retorna {"alterados", "por_tipo", "duvidas": [{codigo, documento, nome, campo, motivo}]}.
    """
    from .repository import now
    from .validation import display_name, format_cnpj

    filtro, params = ("WHERE c.id = ANY(%s::bigint[])", ([int(i) for i in ids],)) if ids is not None else ("", ())
    rows = db.execute(
        "SELECT c.id, c.codigo, c.cnpj, c.razao_social, c.nome_fantasia, c.cep, c.bairro, c.cidade, c.segmento, "
        f"{', '.join('c.' + k for k in CAMPOS)}, c.perfil_auto, c.perfil_manual, "
        "EXISTS (SELECT 1 FROM contratos ct WHERE ct.cliente_id = c.id) AS tem_contrato "
        f"FROM clientes c {filtro} ORDER BY c.id", params).fetchall()
    mudancas, duvidas, por_tipo = [], [], {}
    for r in rows:
        novo_auto, dv = identificar(r["razao_social"], r["nome_fantasia"], cep=r["cep"], bairro=r["bairro"],
                                    cidade=r["cidade"], ramo=r["segmento"], tem_contrato=bool(r["tem_contrato"]))
        novo_auto[CHAVE_CEP] = prefixo_cep(r["cep"]) if novo_auto["regiao1"] else None
        auto_antigo = _json(r["perfil_auto"], {})
        manuais = set(_json(r["perfil_manual"], []))
        atual = {k: r[k] for k in CAMPOS}
        valores, manuais_novos = mesclar(atual, auto_antigo, manuais, novo_auto)
        if valores != atual or novo_auto != auto_antigo or manuais_novos != manuais:
            mudancas.append({"id": r["id"], **valores, "perfil_auto": novo_auto,
                             "perfil_manual": sorted(manuais_novos)})
        tipo = valores["tipo_cadastro"] or "Sem classificação"
        por_tipo[tipo] = por_tipo.get(tipo, 0) + 1
        nome = display_name(dict(r))
        for campo, motivo in dv:
            if campo in manuais_novos:
                continue   # já definido à mão: não é pendência
            duvidas.append({"codigo": r["codigo"], "documento": format_cnpj(r["cnpj"]) or "", "nome": nome,
                            "campo": ROTULOS[campo], "motivo": motivo})
    if mudancas:
        cols = ", ".join(f"{k} text" for k in CAMPOS)
        sets = ", ".join(f"{k} = v.{k}" for k in CAMPOS)
        db.execute(f"UPDATE clientes c SET {sets}, perfil_auto = v.perfil_auto, perfil_manual = v.perfil_manual "
                   f"FROM jsonb_to_recordset(%s::jsonb) AS v(id bigint, {cols}, perfil_auto jsonb, perfil_manual jsonb) "
                   "WHERE c.id = v.id", (json.dumps(mudancas, ensure_ascii=False),))
    return {"alterados": len(mudancas), "por_tipo": por_tipo, "duvidas": duvidas, "processados": len(rows),
            "em": now(), "diagnostico": diagnostico(db) if ids is None else None}


# --------------------------------------------------------------------------- diagnóstico

# Classificação gravada ausente ou anterior à regra atual (Região 1 = Zona e Região 2 = lista oficial de 58 nomes,
# pela tabela de CEP): precisa reclassificar.
DESATUALIZADO = f"(c.perfil_auto = '{{}}'::jsonb OR NOT (c.perfil_auto ? '{CHAVE_CEP}'))"

# "Pendente de identificação": campo que a classificação automática não conseguiu preencher.
PENDENCIAS = {
    "tipo_cadastro": "c.tipo_cadastro IS NULL",
    "contabilidade": "c.escritorio_contabil IS NULL "
                     "AND c.tipo_cadastro IS DISTINCT FROM 'Contabilidade'",   # o próprio escritório não fica pendente
    "regiao1": "c.regiao1 IS NULL",
    "regiao2": "c.regiao2 IS NULL",
}
ROTULOS_PENDENCIA = {"tipo_cadastro": "Tipo de cliente", "contabilidade": "Contabilidade",
                     "regiao1": "Região 1 (CEP)", "regiao2": "Região 2 (CEP)"}


def diagnostico(db) -> dict:
    """Quantos clientes tiveram cada campo identificado (e quantos estão pendentes)."""
    pend = ", ".join(f"COUNT(*) FILTER (WHERE {cond}) AS p_{k}" for k, cond in PENDENCIAS.items())
    r = db.execute(
        "SELECT COUNT(*) AS total, "
        f"COUNT(*) FILTER (WHERE {DESATUALIZADO}) AS nunca_classificados, "
        "COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM contratos ct WHERE ct.cliente_id = c.id)) AS contratados, "
        "COUNT(*) FILTER (WHERE c.escritorio_contabil IS NOT NULL) AS com_escritorio, "
        "COUNT(*) FILTER (WHERE " + " OR ".join(f"({c})" for c in PENDENCIAS.values()) + ") AS com_pendencia, "
        f"{pend} FROM clientes c").fetchone()
    total = r["total"]
    # Carteira = clientes com pelo menos um contrato vinculado (cada cliente uma vez, com 1 ou vários contratos);
    # contratos contados um a um. Contrato sem cliente não deveria existir (cliente_id é obrigatório): conferido mesmo assim.
    k = db.execute(
        "SELECT (SELECT COUNT(*) FROM contratos) AS contratos, "
        "(SELECT COUNT(*) FROM contratos ct WHERE NOT EXISTS (SELECT 1 FROM clientes c WHERE c.id = ct.cliente_id)) AS orfaos, "
        "(SELECT COUNT(*) FROM (SELECT 1 FROM contratos GROUP BY lower(trim(numero)) HAVING COUNT(*) > 1) d) AS duplicados"
    ).fetchone()
    tipos = {(t or "Pendente de identificação"): q for t, q in db.execute(
        "SELECT tipo_cadastro, COUNT(*) FROM clientes GROUP BY 1 ORDER BY 2 DESC").fetchall()}
    identificados = {k: total - r[f"p_{k}"] for k in PENDENCIAS}
    return {
        "total": total,
        "nunca_classificados": r["nunca_classificados"],
        "com_pendencia": r["com_pendencia"],
        "campos": [{"campo": k, "rotulo": ROTULOS_PENDENCIA[k], "identificados": identificados[k],
                    "pendentes": r[f"p_{k}"]} for k in PENDENCIAS],
        "contabilidade": {"escritorio": r["com_escritorio"]},
        "situacao_contratual": {"Contratado": r["contratados"], "Cliente sem contrato": total - r["contratados"]},
        "carteira": {"clientes": r["contratados"], "contratos": k["contratos"], "fora_da_carteira": total - r["contratados"],
                     "contratos_sem_cliente": k["orfaos"], "numeros_duplicados": k["duplicados"]},
        "tipos": tipos,
        "regiao1_cep": _diagnostico_cep(db),
    }


def _diagnostico_cep(db) -> dict:
    """Por que a Região 1 ficou vazia: sem CEP válido ou CEP fora da tabela oficial (prefixos mais frequentes)."""
    sem_cep, fora = 0, {}
    for r in db.execute("SELECT cep, cidade FROM clientes WHERE regiao1 IS NULL").fetchall():
        prefixo = prefixo_cep(r["cep"])
        if prefixo is None:
            sem_cep += 1
        elif regiao_por_cep(r["cep"]) is None:
            item = fora.setdefault(prefixo, {"prefixo": prefixo, "cidade": r["cidade"], "clientes": 0})
            item["clientes"] += 1
    ordenados = sorted(fora.values(), key=lambda x: (-x["clientes"], x["prefixo"]))
    return {"sem_cep": sem_cep, "fora_da_tabela": sum(x["clientes"] for x in ordenados),
            "prefixos_fora": ordenados[:15], "regioes_na_tabela": len(REGIOES_CEP),
            "regioes1_na_tabela": len(REGIOES1_CEP),
            "prefixos_na_tabela": regioes_cep.TOTAL_PREFIXOS}


def pendentes(db) -> list[dict]:
    """Clientes com algum campo pendente de identificação (para o CSV)."""
    from .validation import display_name, format_cnpj
    cols = ", ".join(f"({cond}) AS p_{k}" for k, cond in PENDENCIAS.items())
    rows = db.execute(
        f"SELECT c.codigo, c.cnpj, c.razao_social, c.nome_fantasia, c.cep, c.bairro, c.cidade, {cols} FROM clientes c "
        "WHERE " + " OR ".join(f"({c})" for c in PENDENCIAS.values()) + " ORDER BY c.codigo").fetchall()
    return [{"codigo": r["codigo"], "documento": format_cnpj(r["cnpj"]) or "", "nome": display_name(dict(r)),
             "razao_social": r["razao_social"] or "", "nome_fantasia": r["nome_fantasia"] or "",
             "cep": r["cep"] or "", "bairro": r["bairro"] or "", "cidade": r["cidade"] or "",
             "pendentes": ", ".join(ROTULOS_PENDENCIA[k] for k in PENDENCIAS if r[f"p_{k}"])} for r in rows]


def limpar_valor(campo: str, valor) -> tuple[str | None, str | None]:
    """Valida um valor digitado (edição manual). Retorna (valor, erro)."""
    texto = re.sub(r"\s+", " ", str(valor or "")).strip() or None
    if texto is None:
        return None, None
    if campo == "tipo_cadastro" and texto not in TIPOS:
        return None, "Tipo de cadastro inválido."
    if len(texto) > MAX_LEN:
        return None, f"Use até {MAX_LEN} caracteres."
    return texto, None


def salvar_manual(db, client_id: int, edicoes: dict) -> dict:
    """Grava os campos do perfil editados à mão (só os enviados). Não faz commit. Retorna erros por campo."""
    erros, limpos = {}, {}
    for campo, valor in edicoes.items():
        if campo not in CAMPOS:
            continue
        limpos[campo], erro = limpar_valor(campo, valor)
        if erro:
            erros[campo] = erro
    if erros or not limpos:
        return erros
    row = db.execute("SELECT perfil_auto, perfil_manual FROM clientes WHERE id = %s", (client_id,)).fetchone()
    auto = _json(row["perfil_auto"], {})
    manuais = set(_json(row["perfil_manual"], []))
    for campo, valor in limpos.items():
        if valor == auto.get(campo):
            manuais.discard(campo)      # igual ao automático: volta a ser automático
        else:
            manuais.add(campo)
    sets = ", ".join(f"{k} = %({k})s" for k in limpos)
    db.execute(f"UPDATE clientes SET {sets}, perfil_manual = %(manual)s::jsonb WHERE id = %(id)s",
               {**limpos, "manual": json.dumps(sorted(manuais)), "id": client_id})
    return {}
