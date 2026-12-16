"""Quadro (Kanban) de tarefas: colunas personalizáveis, movimentação e histórico de mudanças de etapa.

Cada coluna tem um *tipo* que diz o que ela significa para as regras do sistema, e o tipo define o status gravado
na tarefa (o mesmo status de sempre, usado pela agenda, alertas, relatórios e geração automática):

    aberta        -> agendada       (Pendente, Em andamento, Em tratamento...)
    concluida     -> realizada      (atualiza a última visita, se for visita presencial)
    cancelada     -> cancelada
    nao_realizada -> nao_realizada  (opcional: sem coluna desse tipo, essas tarefas aparecem na 1ª coluna cancelada)

A tarefa guarda a coluna em `visitas.etapa`. Sem etapa (tarefa nova, gerada automaticamente ou concluída pela
lista) ela fica na coluna de *entrada* do tipo correspondente. Pelo quadro qualquer tarefa vai para qualquer coluna:
reabrir uma realizada tira a data da realização e recalcula a última visita do cliente (a mudança fica no histórico).
Concluir vale o momento real do clique (também antes da data agendada); só visita presencial atualiza a última visita.
As colunas ficam em configuracoes_sistema (chave quadro_tarefas); o histórico, em visitas_historico.
"""
from __future__ import annotations

import json
import re
import unicodedata

from . import visitas
from .repository import now

CHAVE = "quadro_tarefas"
TIPOS = {"aberta": "Em aberto", "concluida": "Concluída", "cancelada": "Cancelada", "nao_realizada": "Não realizada"}
STATUS_DO_TIPO = {"aberta": "agendada", "concluida": "realizada", "cancelada": "cancelada",
                  "nao_realizada": "nao_realizada"}
OBRIGATORIOS = ("aberta", "concluida", "cancelada")
CORES = ("cinza", "azul", "verde", "amarelo", "laranja", "vermelho", "roxo")
MAX_COLUNAS = 20
MAX_NOME = 40
POR_COLUNA = 30

PADRAO = [
    {"id": "pendente", "nome": "Pendente", "tipo": "aberta", "cor": "cinza", "entrada": True},
    {"id": "em_andamento", "nome": "Em andamento", "tipo": "aberta", "cor": "azul", "entrada": False},
    {"id": "em_tratamento", "nome": "Em tratamento", "tipo": "aberta", "cor": "amarelo", "entrada": False},
    {"id": "realizada", "nome": "Realizada", "tipo": "concluida", "cor": "verde", "entrada": True},
    {"id": "nao_realizada", "nome": "Não realizada", "tipo": "nao_realizada", "cor": "laranja", "entrada": True},
    {"id": "cancelada", "nome": "Cancelada", "tipo": "cancelada", "cor": "cinza", "entrada": True},
]


class QuadroErro(visitas.VisitaErro):
    pass


# --------------------------------------------------------------------------- configuração

def load(db) -> dict:
    from .db import lembrar
    return lembrar(db, "config_quadro", "configuracoes_sistema", lambda: _load(db))


def _load(db) -> dict:
    row = db.execute("SELECT valor FROM configuracoes_sistema WHERE chave = %s", (CHAVE,)).fetchone()
    valor = row[0] if row else None
    if isinstance(valor, str):
        valor = json.loads(valor)
    colunas = (valor or {}).get("colunas") or [dict(c) for c in PADRAO]
    return {"colunas": colunas}


def _status_aceitos(cfg: dict, tipo: str) -> list[str]:
    """Status que aparecem nas colunas de um tipo (sem coluna 'não realizada', elas vão para as canceladas)."""
    st = [STATUS_DO_TIPO[tipo]]
    if tipo == "cancelada" and not any(c["tipo"] == "nao_realizada" for c in cfg["colunas"]):
        st.append("nao_realizada")
    return st


def _tipo_do_status(cfg: dict, status: str) -> str:
    for tipo in TIPOS:
        if status in _status_aceitos(cfg, tipo) and any(c["tipo"] == tipo for c in cfg["colunas"]):
            return tipo
    return "aberta"


def _entrada(cfg: dict, tipo: str) -> dict | None:
    do_tipo = [c for c in cfg["colunas"] if c["tipo"] == tipo]
    return next((c for c in do_tipo if c.get("entrada")), do_tipo[0] if do_tipo else None)


def coluna(cfg: dict, coluna_id) -> dict | None:
    return next((c for c in cfg["colunas"] if c["id"] == coluna_id), None)


def coluna_efetiva(cfg: dict, status: str, etapa) -> dict | None:
    """Coluna em que a tarefa aparece: a etapa gravada, se combina com o status; senão, a entrada do tipo."""
    tipo = _tipo_do_status(cfg, status)
    c = coluna(cfg, etapa)
    if c and c["tipo"] == tipo:
        return c
    return _entrada(cfg, tipo)


def _condicao(cfg: dict, c: dict) -> tuple[str, list]:
    """SQL (alias v) que seleciona as tarefas de uma coluna, igual a coluna_efetiva()."""
    ids_tipo = [x["id"] for x in cfg["colunas"] if x["tipo"] == c["tipo"]]
    eh_entrada = _entrada(cfg, c["tipo"])["id"] == c["id"]
    sql = "(v.status = ANY(%s) AND (v.etapa = %s"
    params: list = [_status_aceitos(cfg, c["tipo"]), c["id"]]
    if eh_entrada:
        sql += " OR v.etapa IS NULL OR NOT (v.etapa = ANY(%s))"
        params.append(ids_tipo)
    return sql + "))", params


def _slug(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:30] or "coluna"


def contagem(db, cfg: dict) -> dict[str, int]:
    out = {}
    for c in cfg["colunas"]:
        sql, params = _condicao(cfg, c)
        out[c["id"]] = db.execute(f"SELECT COUNT(*) FROM visitas v WHERE {sql}", params).fetchone()[0]
    return out


def payload(db) -> dict:
    cfg = load(db)
    n = contagem(db, cfg)
    return {"colunas": [{**c, "total": n[c["id"]]} for c in cfg["colunas"]], "tipos": TIPOS, "cores": list(CORES),
            "obrigatorios": list(OBRIGATORIOS)}


def normalizar_colunas(itens, antigos: dict, tipos: dict, obrigatorios, *, entrada=True, erro=QuadroErro) -> list[dict]:
    """Valida e normaliza as colunas de um quadro (Tarefas e Negócios usam a mesma regra): nome obrigatório e único,
    tipo válido e imutável depois de salvo (mudaria o significado de tudo o que já está na coluna), id estável,
    cor da paleta discreta e pelo menos uma coluna de cada tipo obrigatório. Com `entrada`, exatamente uma coluna de
    entrada por tipo."""
    if not isinstance(itens, list):
        raise erro("Dados inválidos.")
    if not 1 <= len(itens) <= MAX_COLUNAS:
        raise erro(f"Use de 1 a {MAX_COLUNAS} colunas.")
    erros, novas, nomes, usados = {}, [], set(), set()
    for i, it in enumerate(itens):
        if not isinstance(it, dict):
            raise erro("Dados inválidos.")
        nome = re.sub(r"\s+", " ", str(it.get("nome") or "")).strip()
        tipo = it.get("tipo")
        if not nome:
            erros[f"coluna.{i}"] = "Informe o nome da coluna."
        elif len(nome) > MAX_NOME:
            erros[f"coluna.{i}"] = f"Use até {MAX_NOME} caracteres."
        elif nome.lower() in nomes:
            erros[f"coluna.{i}"] = "Já existe uma coluna com este nome."
        nomes.add(nome.lower())
        if tipo not in tipos:
            erros[f"coluna.{i}"] = "Escolha o que a coluna representa."
        cid = it.get("id") if it.get("id") in antigos else None
        if cid and antigos[cid]["tipo"] != tipo:
            erros[f"coluna.{i}"] = (f"A coluna “{antigos[cid]['nome']}” já é do tipo {tipos[antigos[cid]['tipo']]}. "
                                    "Para outro tipo, crie uma coluna nova.")
        if not cid:
            base = _slug(nome)
            cid, k = base, 2
            while cid in usados or cid in antigos:
                cid, k = f"{base}_{k}", k + 1
        usados.add(cid)
        novas.append({"id": cid, "nome": nome, "tipo": tipo,
                      "cor": it.get("cor") if it.get("cor") in CORES else "cinza", "entrada": bool(it.get("entrada"))})
    faltando = [tipos[t] for t in obrigatorios if not any(c["tipo"] == t for c in novas)]
    if faltando:
        erros["colunas"] = "O quadro precisa de pelo menos uma coluna de cada tipo: " + ", ".join(faltando) + "."
    if erros:
        raise erro("Corrija as colunas destacadas.", erros)
    for tipo in tipos:
        do_tipo = [c for c in novas if c["tipo"] == tipo]
        escolhida = next((c for c in do_tipo if c["entrada"]), do_tipo[0] if do_tipo else None) if entrada else None
        for c in do_tipo:
            c["entrada"] = c is escolhida
    return novas


def salvar(db, body, usuario=None) -> dict:
    """Grava as colunas (nome, tipo, cor, entrada, ordem). Coluna excluída com tarefas exige um destino do mesmo tipo
    em `destinos` ({coluna_excluida: coluna_destino}); as tarefas são movidas e a movimentação vai para o histórico."""
    if not isinstance(body, dict):
        raise QuadroErro("Dados inválidos.")
    antigo = load(db)
    antigos = {c["id"]: c for c in antigo["colunas"]}
    novas = normalizar_colunas(body.get("colunas"), antigos, TIPOS, OBRIGATORIOS)
    novo = {"colunas": novas}
    ids_novos = {c["id"] for c in novas}

    # colunas excluídas: as tarefas delas precisam de destino (mesmo tipo: o status das tarefas não muda)
    destinos = body.get("destinos") if isinstance(body.get("destinos"), dict) else {}
    n_antigo = contagem(db, antigo)
    pendentes = []
    for rid, c in antigos.items():
        if rid in ids_novos or not n_antigo.get(rid):
            continue
        dest = coluna(novo, destinos.get(rid))
        if not dest or dest["tipo"] != c["tipo"]:
            pendentes.append({"id": rid, "nome": c["nome"], "total": n_antigo[rid],
                              "opcoes": [{"id": x["id"], "nome": x["nome"]} for x in novas if x["tipo"] == c["tipo"]]})
    if pendentes:
        raise QuadroErro("Escolha para onde vão as tarefas das colunas excluídas.", {"destinos": pendentes},
                         status=409)
    stamp = now()
    for rid, c in antigos.items():
        if rid in ids_novos or not n_antigo.get(rid):
            continue
        dest = coluna(novo, destinos[rid])
        sql, params = _condicao(antigo, c)
        db.execute("INSERT INTO visitas_historico (visita_id, etapa_anterior, etapa_nova, status_anterior, status_novo, "
                   f"usuario, alterado_em) SELECT v.id, %s, %s, v.status, v.status, %s, %s FROM visitas v WHERE {sql}",
                   [c["nome"], dest["nome"], usuario, stamp] + params)
        db.execute(f"UPDATE visitas v SET etapa = %s, atualizado_em = %s WHERE {sql}", [dest["id"], stamp] + params)
    # tarefas com etapa gravada que ficaram sem coluna (não deveria haver) caem na entrada do tipo automaticamente
    db.execute("INSERT INTO configuracoes_sistema (chave, valor, atualizado_em) VALUES (%s, %s::jsonb, %s) "
               "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor, atualizado_em = EXCLUDED.atualizado_em",
               (CHAVE, json.dumps(novo, ensure_ascii=False), stamp))
    return payload(db)


# --------------------------------------------------------------------------- movimentação

def _registrar(db, cfg, visita_id, status_ant, etapa_ant, status_novo, etapa_nova, usuario):
    c_ant = coluna_efetiva(cfg, status_ant, etapa_ant)
    c_novo = coluna_efetiva(cfg, status_novo, etapa_nova)
    if status_ant == status_novo and (c_ant or {}).get("id") == (c_novo or {}).get("id"):
        return
    db.execute("INSERT INTO visitas_historico (visita_id, etapa_anterior, etapa_nova, status_anterior, status_novo, "
               "usuario, alterado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
               (visita_id, (c_ant or {}).get("nome"), (c_novo or {}).get("nome"), status_ant, status_novo, usuario,
                now()))


def _status_para(cfg, col: dict, status_atual: str) -> str:
    aceitos = _status_aceitos(cfg, col["tipo"])
    return status_atual if status_atual in aceitos else STATUS_DO_TIPO[col["tipo"]]


def atualizar(db, visita_id: int, body, usuario=None):
    """Edição da tarefa (diálogo, lista ou quadro). Com `etapa`, o status vem do tipo da coluna."""
    if not isinstance(body, dict):
        raise QuadroErro("Dados inválidos.")
    cfg = load(db)
    antes = visitas.get(db, visita_id)
    if antes is None:
        raise QuadroErro("Tarefa não encontrada.", status=404)
    body = dict(body)
    etapa = body.pop("etapa", None)
    col = None
    if etapa:
        col = coluna(cfg, etapa)
        if col is None:
            raise QuadroErro("Esta coluna não existe mais. Atualize a tela.", {"etapa": "Coluna inexistente."},
                             status=409)
        body["status"] = _status_para(cfg, col, antes["status"])
        # concluir antes da data agendada é permitido: vale o momento real da finalização (visitas.atualizar)
    visitas.atualizar(db, visita_id, body, reabrir=col is not None, atual=antes, usuario=usuario)
    depois = visitas.get(db, visita_id)
    if col is not None:
        nova_etapa = col["id"]
    else:
        nova_etapa = antes["etapa"] if depois["status"] == antes["status"] else None
    mudou_etapa = nova_etapa != antes["etapa"]
    # tarefa automática movida pelo usuário: o sistema não a remarca nem a retira mais (como qualquer ajuste)
    ajustada = bool(depois["ajustada"]) or (mudou_etapa and col is not None and depois["origem"] == "automatica")
    if mudou_etapa or ajustada != bool(depois["ajustada"]):
        stamp = now()
        db.execute("UPDATE visitas SET etapa = %s, ajustada = %s, atualizado_em = %s WHERE id = %s",
                   (nova_etapa, ajustada, stamp, visita_id))
        depois = dict(depois, etapa=nova_etapa, ajustada=ajustada, atualizado_em=stamp)   # o que ficou gravado
    _registrar(db, cfg, visita_id, antes["status"], antes["etapa"], depois["status"], nova_etapa, usuario)
    return depois


def criar(db, body, usuario=None) -> int:
    if not isinstance(body, dict):
        raise QuadroErro("Dados inválidos.")
    cfg = load(db)
    body = dict(body)
    etapa = body.pop("etapa", None)
    col = coluna(cfg, etapa) if etapa else None
    if etapa and col is None:
        raise QuadroErro("Esta coluna não existe mais. Atualize a tela.", {"etapa": "Coluna inexistente."})
    if col:
        body["status"] = STATUS_DO_TIPO[col["tipo"]] if col["tipo"] != "cancelada" else "cancelada"
    novo = visitas.criar(db, body, usuario=usuario)
    if col:
        db.execute("UPDATE visitas SET etapa = %s WHERE id = %s", (col["id"], novo))
    return novo


def historico(db, visita_id: int) -> list[dict]:
    rows = db.execute("SELECT etapa_anterior, etapa_nova, status_anterior, status_novo, usuario, alterado_em "
                      "FROM visitas_historico WHERE visita_id = %s ORDER BY alterado_em DESC, id DESC",
                      (visita_id,)).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- quadro

def quadro(db, *, situacao="todas", coluna_id=None, offset=0, limite=POR_COLUNA, **filtros) -> dict:
    """Colunas com as primeiras tarefas de cada uma (e o total), com os filtros da lista de tarefas.
    `coluna_id` + `offset`: próxima página de uma coluna (botão "carregar mais")."""
    cfg = load(db)
    # todas as colunas aparecem sempre (fluxo completo numa tela só); `situacao` fica só por compatibilidade
    tipos_vis = {"pendentes": {"aberta"}, "finalizadas": {"concluida"}}.get(situacao, set(TIPOS))
    cols = [c for c in cfg["colunas"] if c["tipo"] in tipos_vis and (not coluna_id or c["id"] == coluna_id)]
    where, params = visitas._filtro_lista(**{k: filtros.get(k) for k in ("de", "ate", "vendedor", "tipo", "status")})
    caso, caso_params = [], []
    for c in cols:
        sql, p = _condicao(cfg, c)
        caso.append(f"WHEN {sql} THEN %s")
        caso_params += p + [c["id"]]
    resultado = {c["id"]: {"total": 0, "rows": []} for c in cols}
    if cols:
        offset = max(0, int(offset or 0))
        rows = db.execute(
            "SELECT * FROM (SELECT x.*, row_number() OVER (PARTITION BY x.coluna ORDER BY "
            "  CASE WHEN x.status = 'agendada' THEN x.data END ASC, x.data DESC, x.id) AS pos, "
            "  COUNT(*) OVER (PARTITION BY x.coluna) AS total_coluna "
            f"FROM (SELECT v.*, CASE {' '.join(caso)} END AS coluna FROM ({visitas._SELECT} WHERE {where}) v) x) y "
            "WHERE y.coluna IS NOT NULL AND y.pos > %s AND y.pos <= %s ORDER BY y.coluna, y.pos",
            caso_params + params + [offset, offset + max(1, min(int(limite), 100))]).fetchall()
        for r in rows:
            resultado[r["coluna"]]["total"] = r["total_coluna"]
            resultado[r["coluna"]]["rows"].append(r)
    todas = [r for c in cols for r in resultado[c["id"]]["rows"]]
    ser = {v["id"]: v for v in visitas._serializar(db, todas, cfg)} if todas else {}
    return {"hoje": visitas.hoje().isoformat(), "situacao": situacao,
            "colunas": [{**c, "total": resultado[c["id"]]["total"],
                         "visitas": [ser[r["id"]] for r in resultado[c["id"]]["rows"]]} for c in cols]}
