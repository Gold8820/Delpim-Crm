"""Negócios: funil de oportunidades comerciais (Kanban com etapas personalizáveis).

Um negócio é uma OPORTUNIDADE comercial: não é tarefa nem contrato. Nada aqui cria, altera ou converte tarefas ou
contratos, e cadastrar uma tarefa nunca cria um negócio. O vínculo com o cliente é opcional (`cliente_id`); sem
cliente cadastrado (prospecção), o nome da empresa fica em `empresa`.

Cada etapa tem um *tipo* que diz o que ela significa para os indicadores:

    aberta  -> em negociação (entra em "valor em negociação")
    ganho   -> negócio ganho
    perdido -> negócio perdido

O negócio guarda a etapa em `negocios.etapa`; entrar numa etapa de ganho/perdido grava `fechado_em` (momento real,
horário de Brasília) e voltar para uma etapa em aberto apaga. Toda mudança de etapa vai para `negocios_historico`
(data e usuário). As etapas ficam em configuracoes_sistema (chave funil_negocios), como as colunas das tarefas.
"""
from __future__ import annotations

import json
import re
from datetime import date

from . import quadro, visitas
from .validation import norm_search, parse_money

CHAVE = "funil_negocios"
TIPOS = {"aberta": "Em andamento", "ganho": "Ganho", "perdido": "Perdido"}
OBRIGATORIOS = ("aberta", "ganho", "perdido")
LIMITE_QUADRO = 1000          # negócios por tela (com os filtros); o total real é sempre informado

PADRAO = [
    {"id": "novo", "nome": "Nova oportunidade", "tipo": "aberta", "cor": "cinza", "entrada": False},
    {"id": "primeiro_contato", "nome": "Primeiro contato", "tipo": "aberta", "cor": "azul", "entrada": False},
    {"id": "em_negociacao", "nome": "Em negociação", "tipo": "aberta", "cor": "amarelo", "entrada": False},
    {"id": "proposta_enviada", "nome": "Proposta enviada", "tipo": "aberta", "cor": "roxo", "entrada": False},
    {"id": "ganho", "nome": "Ganho", "tipo": "ganho", "cor": "verde", "entrada": False},
    {"id": "perdido", "nome": "Perdido", "tipo": "perdido", "cor": "vermelho", "entrada": False},
]

LIMITES = {"titulo": 120, "empresa": 150, "contato": 120, "vendedor": 100, "observacoes": 2000}


class NegocioErro(visitas.VisitaErro):
    pass


# --------------------------------------------------------------------------- etapas

def load(db) -> dict:
    from .db import lembrar
    return lembrar(db, "config_funil", "configuracoes_sistema", lambda: _load(db))


def _load(db) -> dict:
    row = db.execute("SELECT valor FROM configuracoes_sistema WHERE chave = %s", (CHAVE,)).fetchone()
    valor = row[0] if row else None
    if isinstance(valor, str):
        valor = json.loads(valor)
    return {"colunas": (valor or {}).get("colunas") or [dict(c) for c in PADRAO]}


def _etapa(cfg: dict, etapa_id) -> dict | None:
    return next((c for c in cfg["colunas"] if c["id"] == etapa_id), None)


def _primeira_aberta(cfg: dict) -> dict:
    return next(c for c in cfg["colunas"] if c["tipo"] == "aberta")


def etapa_efetiva(cfg: dict, etapa_id) -> dict:
    """Etapa em que o negócio aparece: a gravada; se ela não existir mais (não deveria), a primeira em aberto."""
    return _etapa(cfg, etapa_id) or _primeira_aberta(cfg)


def contagem(db, cfg: dict) -> dict[str, int]:
    rows = db.execute("SELECT etapa, COUNT(*) FROM negocios GROUP BY etapa").fetchall()
    out = {c["id"]: 0 for c in cfg["colunas"]}
    for etapa, n in rows:
        out[etapa_efetiva(cfg, etapa)["id"]] += n
    return out


def payload(db) -> dict:
    cfg = load(db)
    n = contagem(db, cfg)
    return {"colunas": [{**c, "total": n[c["id"]]} for c in cfg["colunas"]], "tipos": TIPOS,
            "cores": list(quadro.CORES), "obrigatorios": list(OBRIGATORIOS)}


def salvar_etapas(db, body, usuario=None) -> dict:
    """Grava as etapas (nome, tipo, cor, ordem). Etapa excluída com negócios exige um destino do mesmo tipo em
    `destinos` ({etapa_excluida: etapa_destino}); os negócios são movidos e a mudança vai para o histórico."""
    if not isinstance(body, dict):
        raise NegocioErro("Dados inválidos.")
    antigo = load(db)
    antigos = {c["id"]: c for c in antigo["colunas"]}
    novas = quadro.normalizar_colunas(body.get("colunas"), antigos, TIPOS, OBRIGATORIOS, entrada=False,
                                      erro=NegocioErro)
    novo = {"colunas": novas}
    ids_novos = {c["id"] for c in novas}
    destinos = body.get("destinos") if isinstance(body.get("destinos"), dict) else {}
    n_antigo = contagem(db, antigo)
    pendentes = []
    for rid, c in antigos.items():
        if rid in ids_novos or not n_antigo.get(rid):
            continue
        dest = _etapa(novo, destinos.get(rid))
        if not dest or dest["tipo"] != c["tipo"]:
            pendentes.append({"id": rid, "nome": c["nome"], "total": n_antigo[rid],
                              "opcoes": [{"id": x["id"], "nome": x["nome"]} for x in novas if x["tipo"] == c["tipo"]]})
    if pendentes:
        raise NegocioErro("Escolha para onde vão as oportunidades das etapas excluídas.", {"destinos": pendentes},
                          status=409)
    stamp = visitas.agora().isoformat(timespec="seconds")
    for rid, c in antigos.items():
        if rid in ids_novos or not n_antigo.get(rid):
            continue
        dest = _etapa(novo, destinos[rid])
        db.execute("INSERT INTO negocios_historico (negocio_id, etapa_anterior, etapa_nova, usuario, alterado_em) "
                   "SELECT id, %s, %s, %s, %s FROM negocios WHERE etapa = %s",
                   (c["nome"], dest["nome"], usuario, stamp, rid))
        db.execute("UPDATE negocios SET etapa = %s, atualizado_em = %s WHERE etapa = %s", (dest["id"], stamp, rid))
    db.execute("INSERT INTO configuracoes_sistema (chave, valor, atualizado_em) VALUES (%s, %s::jsonb, %s) "
               "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor, atualizado_em = EXCLUDED.atualizado_em",
               (CHAVE, json.dumps(novo, ensure_ascii=False), stamp))
    return payload(db)


# --------------------------------------------------------------------------- leitura

_SELECT = ("SELECT n.*, c.codigo, coalesce(c.nome_fantasia, c.razao_social) AS cliente_nome "
           "FROM negocios n LEFT JOIN clientes c ON c.id = n.cliente_id ")


def _serializar(cfg: dict, r, hoje: str) -> dict:
    d = {k: r[k] for k in ("id", "titulo", "cliente_id", "codigo", "cliente_nome", "empresa", "contato",
                           "valor_centavos", "vendedor", "previsao_fechamento", "observacoes", "fechado_em",
                           "criado_em", "criado_por", "atualizado_em", "ordem")}
    e = etapa_efetiva(cfg, r["etapa"])
    d.update(etapa=e["id"], etapa_nome=e["nome"], etapa_cor=e["cor"], etapa_tipo=e["tipo"])
    d["nome_empresa"] = r["cliente_nome"] or r["empresa"] or ""
    d["atrasado"] = bool(e["tipo"] == "aberta" and r["previsao_fechamento"] and r["previsao_fechamento"] < hoje)
    return d


def get(db, negocio_id: int):
    return db.execute(_SELECT + "WHERE n.id = %s", (negocio_id,)).fetchone()


def obter(db, negocio_id: int) -> dict | None:
    r = get(db, negocio_id)
    return _serializar(load(db), r, visitas.hoje().isoformat()) if r else None


def _data_iso(valor) -> str | None:
    try:
        return date.fromisoformat(str(valor)[:10]).isoformat() if valor else None
    except ValueError:
        return None


def _filtro(vendedor="", q="", cliente_id=None, de=None, ate=None, etapa="", vencidos=False,
            cfg=None) -> tuple[str, list]:
    """Filtros do funil. Período (`de`/`ate`) é sobre a PREVISÃO de fechamento; `vencidos`: em aberto com a previsão
    já passada; `etapa`: só os negócios daquela etapa (as outras colunas continuam na tela, vazias)."""
    where, params = ["1=1"], []
    if _data_iso(de):
        where.append("n.previsao_fechamento >= %s"); params.append(_data_iso(de))
    if _data_iso(ate):
        where.append("n.previsao_fechamento <= %s"); params.append(_data_iso(ate))
    if etapa:
        where.append("n.etapa = %s"); params.append(str(etapa)[:60])
    if vencidos and cfg:
        abertas = [c["id"] for c in cfg["colunas"] if c["tipo"] == "aberta"]
        where.append("n.etapa = ANY(%s) AND n.previsao_fechamento < %s"); params += [abertas, visitas.hoje().isoformat()]
    if vendedor:
        where.append("lower(coalesce(n.vendedor, '')) = lower(%s)"); params.append(str(vendedor)[:LIMITES["vendedor"]])
    if cliente_id:
        where.append("n.cliente_id = %s"); params.append(int(cliente_id))
    for token in norm_search(str(q or "")[:100]).split()[:8]:
        like = "%" + token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sa = visitas.sem_acento_sql
        where.append(f"(coalesce(c.busca, '') LIKE %s OR {sa('n.titulo')} LIKE %s OR {sa('n.empresa')} LIKE %s "
                     f"OR {sa('n.contato')} LIKE %s OR {sa('n.vendedor')} LIKE %s)")
        params += [like] * 5
    return " AND ".join(where), params


def quadro_negocios(db, vendedor="", q="", cliente_id=None, de=None, ate=None, etapa="", vencidos=False) -> dict:
    """Etapas com os negócios de cada uma e os indicadores (quantidade, valor em negociação, ganhos e perdidos),
    tudo com os mesmos filtros. Uma consulta para os negócios e uma para os totais. Dentro da etapa, os cartões
    seguem a ordem em que o usuário os deixou (`ordem`)."""
    cfg = load(db)
    hoje = visitas.hoje().isoformat()
    where, params = _filtro(vendedor, q, cliente_id, de, ate, etapa, vencidos, cfg)
    rows = db.execute(_SELECT + "WHERE " + where + " ORDER BY n.ordem, n.id DESC LIMIT %s",
                      params + [LIMITE_QUADRO]).fetchall()
    tot = db.execute("SELECT n.etapa, COUNT(*) AS n, COALESCE(SUM(n.valor_centavos), 0)::bigint AS valor FROM negocios n "
                     "LEFT JOIN clientes c ON c.id = n.cliente_id WHERE " + where + " GROUP BY n.etapa",
                     params).fetchall()
    colunas = {c["id"]: {**c, "total": 0, "valor_centavos": 0, "negocios": []} for c in cfg["colunas"]}
    for r in tot:
        col = colunas[etapa_efetiva(cfg, r["etapa"])["id"]]
        col["total"] += r["n"]; col["valor_centavos"] += r["valor"]
    for r in rows:
        d = _serializar(cfg, r, hoje)
        colunas[d["etapa"]]["negocios"].append(d)
    ind = {"total": 0, "abertos": 0, "valor_aberto": 0, "ganhos": 0, "valor_ganho": 0, "perdidos": 0,
           "valor_perdido": 0}
    for c in colunas.values():
        ind["total"] += c["total"]
        chave = {"aberta": ("abertos", "valor_aberto"), "ganho": ("ganhos", "valor_ganho"),
                 "perdido": ("perdidos", "valor_perdido")}[c["tipo"]]
        ind[chave[0]] += c["total"]; ind[chave[1]] += c["valor_centavos"]
    return {"hoje": hoje, "indicadores": ind, "limite": LIMITE_QUADRO, "mostrados": len(rows),
            "colunas": list(colunas.values())}


def historico(db, negocio_id: int) -> list[dict]:
    rows = db.execute("SELECT etapa_anterior, etapa_nova, usuario, alterado_em FROM negocios_historico "
                      "WHERE negocio_id = %s ORDER BY alterado_em DESC, id DESC", (negocio_id,)).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- gravação

def _texto(body: dict, campo: str, erros: dict) -> str | None:
    v = body.get(campo)
    if v is None:
        return None
    v = re.sub(r"[ \t]+", " ", str(v)).strip() if campo != "observacoes" else str(v).strip()
    if len(v) > LIMITES[campo]:
        erros[campo] = f"Use até {LIMITES[campo]} caracteres."
    return v or None


def _validar(db, cfg: dict, body: dict, atual: dict | None) -> dict:
    """Valores finais do negócio (o que não veio no corpo fica como está)."""
    if not isinstance(body, dict):
        raise NegocioErro("Dados inválidos.")
    erros: dict = {}
    base = dict(atual) if atual else {}
    v = {}
    for campo in ("titulo", "empresa", "contato", "vendedor", "observacoes"):
        v[campo] = _texto(body, campo, erros) if campo in body else base.get(campo)
    if "cliente_id" in body:
        cid = body.get("cliente_id")
        if cid in (None, "", 0, "0"):
            v["cliente_id"] = None
        else:
            try:
                cid = int(cid)
            except (TypeError, ValueError):
                cid = None
            c = db.execute("SELECT coalesce(nome_fantasia, razao_social) FROM clientes WHERE id = %s",
                           (cid,)).fetchone() if cid else None
            if c is None:
                erros["cliente_id"] = "Cliente não encontrado."
            else:
                v["empresa"] = c[0]          # guarda o nome: se o cliente for excluído, o negócio continua legível
            v["cliente_id"] = cid
    else:
        v["cliente_id"] = base.get("cliente_id")
    if "valor" in body:
        centavos, err = parse_money(body.get("valor"))
        if err:
            erros["valor"] = err
        v["valor_centavos"] = centavos
    else:
        v["valor_centavos"] = base.get("valor_centavos")
    if "previsao_fechamento" in body:
        p = body.get("previsao_fechamento") or None
        if p:
            try:
                p = date.fromisoformat(str(p)).isoformat()
            except ValueError:
                erros["previsao_fechamento"] = "Data inválida."
        v["previsao_fechamento"] = p
    else:
        v["previsao_fechamento"] = base.get("previsao_fechamento")
    if "etapa" in body:
        e = _etapa(cfg, body.get("etapa"))
        if e is None:
            raise NegocioErro("Esta etapa não existe mais. Atualize a tela.", {"etapa": "Etapa inexistente."},
                              status=409)
        v["etapa"] = e["id"]
    else:
        v["etapa"] = etapa_efetiva(cfg, base.get("etapa"))["id"] if atual else _primeira_aberta(cfg)["id"]
    if not v["titulo"]:
        erros["titulo"] = "Informe o nome da oportunidade."
    if not v["cliente_id"] and not v["empresa"] and "cliente_id" not in erros:
        erros["empresa"] = "Escolha um cliente cadastrado ou informe o nome da empresa."
    if erros:
        raise NegocioErro("Corrija os campos destacados.", erros)
    return v


def _fechamento(cfg: dict, etapa_antes, etapa_depois, fechado_em, stamp: str):
    """Entrar em ganho/perdido grava o momento real; voltar para uma etapa em aberto apaga."""
    tipo_depois = etapa_efetiva(cfg, etapa_depois)["tipo"]
    if tipo_depois == "aberta":
        return None
    if etapa_antes is None or etapa_efetiva(cfg, etapa_antes)["tipo"] != tipo_depois or not fechado_em:
        return stamp
    return fechado_em


def _registrar(db, cfg, negocio_id, etapa_antes, etapa_depois, usuario, stamp):
    if etapa_antes is not None and etapa_efetiva(cfg, etapa_antes)["id"] == etapa_depois:
        return
    db.execute("INSERT INTO negocios_historico (negocio_id, etapa_anterior, etapa_nova, usuario, alterado_em) "
               "VALUES (%s, %s, %s, %s, %s)",
               (negocio_id, etapa_efetiva(cfg, etapa_antes)["nome"] if etapa_antes is not None else None,
                etapa_efetiva(cfg, etapa_depois)["nome"], usuario, stamp))


# negócio que chega a uma etapa (cadastro ou troca de etapa pelo diálogo) entra no topo dela
_TOPO = "(SELECT COALESCE(MIN(ordem), 0) - 1 FROM negocios WHERE etapa = %s)"


def criar(db, body, usuario=None) -> int:
    cfg = load(db)
    v = _validar(db, cfg, body, None)
    stamp = visitas.agora().isoformat(timespec="seconds")
    v["fechado_em"] = _fechamento(cfg, None, v["etapa"], None, stamp)
    novo = db.execute(
        "INSERT INTO negocios (titulo, cliente_id, empresa, contato, valor_centavos, vendedor, etapa, "
        "previsao_fechamento, observacoes, fechado_em, ordem, criado_por, criado_em, atualizado_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, " + _TOPO + ", %s, %s, %s) RETURNING id",
        (v["titulo"], v["cliente_id"], v["empresa"], v["contato"], v["valor_centavos"], v["vendedor"], v["etapa"],
         v["previsao_fechamento"], v["observacoes"], v["fechado_em"], v["etapa"], usuario, stamp,
         stamp)).fetchone()[0]
    _registrar(db, cfg, novo, None, v["etapa"], usuario, stamp)
    return novo


def atualizar(db, negocio_id: int, body, usuario=None) -> dict:
    """Edição (diálogo) ou movimentação (quadro: só `etapa`). Devolve o negócio gravado."""
    cfg = load(db)
    atual = get(db, negocio_id)
    if atual is None:
        raise NegocioErro("Oportunidade não encontrada.", status=404)
    v = _validar(db, cfg, body, atual)
    stamp = visitas.agora().isoformat(timespec="seconds")
    v["fechado_em"] = _fechamento(cfg, atual["etapa"], v["etapa"], atual["fechado_em"], stamp)
    mudou = etapa_efetiva(cfg, atual["etapa"])["id"] != v["etapa"]
    db.execute(
        "UPDATE negocios SET titulo = %s, cliente_id = %s, empresa = %s, contato = %s, valor_centavos = %s, "
        "vendedor = %s, etapa = %s, previsao_fechamento = %s, observacoes = %s, fechado_em = %s, atualizado_em = %s, "
        "ordem = " + (_TOPO if mudou else "ordem") + " WHERE id = %s",
        (v["titulo"], v["cliente_id"], v["empresa"], v["contato"], v["valor_centavos"], v["vendedor"], v["etapa"],
         v["previsao_fechamento"], v["observacoes"], v["fechado_em"], stamp, *([v["etapa"]] if mudou else []),
         negocio_id))
    _registrar(db, cfg, negocio_id, atual["etapa"], v["etapa"], usuario, stamp)
    return obter(db, negocio_id)


def mover(db, negocio_id: int, etapa, antes_de=None, usuario=None) -> dict:
    """Quadro: leva o cartão para `etapa`, logo acima do cartão `antes_de` (ou no fim da etapa, sem ele). Serve
    também para reordenar dentro da mesma etapa. Mudança de etapa vai para o histórico; só reordenar, não.
    A etapa inteira é renumerada (0, 1, 2...) numa consulta: a ordem nunca fica ambígua."""
    d = atualizar(db, negocio_id, {"etapa": etapa}, usuario)
    ids = [r[0] for r in db.execute("SELECT id FROM negocios WHERE etapa = %s AND id <> %s ORDER BY ordem, id DESC",
                                    (d["etapa"], negocio_id)).fetchall()]
    try:
        alvo = int(antes_de) if antes_de not in (None, "") else None
    except (TypeError, ValueError):
        alvo = None
    pos = ids.index(alvo) if alvo in ids else len(ids)
    ids.insert(pos, negocio_id)
    db.execute("UPDATE negocios n SET ordem = x.ordem FROM jsonb_to_recordset(%s::jsonb) AS x(id bigint, ordem float8) "
               "WHERE n.id = x.id AND n.ordem IS DISTINCT FROM x.ordem",
               (json.dumps([{"id": i, "ordem": k} for k, i in enumerate(ids)]),))
    d["ordem"] = float(pos)
    return d


def excluir(db, negocio_id: int) -> None:
    """Apaga só o negócio (e o histórico dele, em cascata). Cliente, tarefas e contratos não são tocados."""
    if db.execute("DELETE FROM negocios WHERE id = %s RETURNING id", (negocio_id,)).fetchone() is None:
        raise NegocioErro("Oportunidade não encontrada.", status=404)
