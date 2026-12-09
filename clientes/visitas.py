"""Agenda de visitas: cadastro, status, histórico e agendamento automático pela curva do cliente.

Regras (rodada 20):
- Visita pertence a um cliente e tem vendedor responsável (o mesmo texto do campo vendedor do cadastro; o sistema
  não tem tabela de vendedores). Status: agendada, realizada, cancelada, não realizada.
- Ao marcar como REALIZADA: grava a data da realização e atualiza `clientes.ultima_visita_realizada`. Nenhum outro
  status mexe nesse campo. Visita realizada não é apagada nem substituída: só as observações podem ser editadas.
  Nenhuma visita é apagada pelo sistema (cancelar é um status) — o histórico fica preservado.
- Curva atual do cliente = classificação no mês de referência mais recente do sistema (a mesma da lista de clientes).
- Agendamento automático: só depois de configurar o intervalo (meses) da curva e quantas visitas iniciais são
  manuais. Nada é inventado: sem configuração, nada é gerado. A próxima visita = última visita realizada + intervalo
  da curva atual. Só é criada se o cliente não tiver nenhuma visita agendada (manual ou automática); uma visita
  automática pendente é recalculada se a curva ou o intervalo mudar (o histórico não muda). Visita automática que o
  usuário altera (data, hora, vendedor) passa a ser manual e nunca mais é mexida pelo sistema.
- No banco, um índice único impede duas visitas automáticas pendentes para o mesmo cliente.
Nenhuma função faz commit: quem chama controla a transação.
"""
from __future__ import annotations

import calendar
import json
import re
from datetime import date, timedelta

from .classification import LABELS
from .repository import _json_obj, latest_month, now

STATUS = {"agendada": "Agendada", "realizada": "Realizada", "cancelada": "Cancelada",
          "nao_realizada": "Não realizada"}
ORIGENS = {"manual": "Manual", "automatica": "Automática"}
CHAVE_CONFIG = "agenda_visitas"
CONFIG_PADRAO = {
    "intervalo_meses": {c: None for c in LABELS},   # meses entre visitas por curva (vazio = sem automação)
    "visitas_iniciais_manuais": None,             # visitas realizadas à mão antes de ativar a automação
    "dias_proximas": 7,                           # "visitas próximas" = agendadas nos próximos N dias
    "meses_sem_visita": None,                     # alerta "sem visita há muito tempo" (vazio = desligado)
}
LIMITES = {"intervalo": (1, 60), "iniciais": (0, 50), "dias": (1, 90), "meses_sem": (1, 120)}
DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HORA_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAX_OBS = 4000
MAX_VENDEDOR = 100
LIMITE_ALERTAS = 200


class VisitaErro(Exception):
    def __init__(self, mensagem: str, campos: dict | None = None, status: int = 400):
        super().__init__(mensagem)
        self.campos = campos or {}
        self.status = status


def hoje() -> date:
    """Data de hoje (função separada para os testes poderem fixar o dia)."""
    return date.today()


def somar_meses(d: date, meses: int) -> date:
    m = d.month - 1 + meses
    ano, mes = d.year + m // 12, m % 12 + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def _data(texto) -> date | None:
    if not isinstance(texto, str) or not DATA_RE.match(texto):
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


# --------------------------------------------------------------------------- configuração

def _inteiro(valor, faixa, rotulo, obrigatorio=False):
    if valor in (None, ""):
        if obrigatorio:
            raise VisitaErro(f"Informe {rotulo}.")
        return None
    texto = str(valor).strip()
    if isinstance(valor, bool) or not (isinstance(valor, int) or texto.isdigit()):
        raise VisitaErro(f"{rotulo[0].upper() + rotulo[1:]}: use um número inteiro.")
    n = int(texto)
    if not faixa[0] <= n <= faixa[1]:
        raise VisitaErro(f"{rotulo[0].upper() + rotulo[1:]}: use um valor entre {faixa[0]} e {faixa[1]}.")
    return n


def load_config(db) -> dict:
    row = db.execute("SELECT valor FROM configuracoes_sistema WHERE chave = %s", (CHAVE_CONFIG,)).fetchone()
    salvo = _json_obj(row["valor"]) if row else {}
    intervalos = salvo.get("intervalo_meses") if isinstance(salvo.get("intervalo_meses"), dict) else {}
    cfg = {"intervalo_meses": {c: intervalos.get(c) for c in LABELS}}
    for k in ("visitas_iniciais_manuais", "dias_proximas", "meses_sem_visita"):
        cfg[k] = salvo.get(k, CONFIG_PADRAO[k])
    cfg["automatico_ativo"] = cfg["visitas_iniciais_manuais"] is not None and any(cfg["intervalo_meses"].values())
    return cfg


def save_config(db, body: dict) -> dict:
    if not isinstance(body, dict):
        raise VisitaErro("Dados inválidos.")
    intervalos = body.get("intervalo_meses") if isinstance(body.get("intervalo_meses"), dict) else {}
    erros, limpo = {}, {"intervalo_meses": {}}
    for c in LABELS:
        try:
            limpo["intervalo_meses"][c] = _inteiro(intervalos.get(c), LIMITES["intervalo"], f"o intervalo da curva {c}")
        except VisitaErro as exc:
            erros[f"intervalo.{c}"] = str(exc)
    for campo, faixa, rotulo, obrig in (("visitas_iniciais_manuais", LIMITES["iniciais"], "a quantidade de visitas iniciais manuais", False),
                                        ("dias_proximas", LIMITES["dias"], "os dias de visitas próximas", True),
                                        ("meses_sem_visita", LIMITES["meses_sem"], "os meses sem visita", False)):
        try:
            limpo[campo] = _inteiro(body.get(campo), faixa, rotulo, obrig)
        except VisitaErro as exc:
            erros[campo] = str(exc)
    if erros:
        raise VisitaErro("Corrija os campos destacados.", erros)
    db.execute("INSERT INTO configuracoes_sistema (chave, valor, atualizado_em) VALUES (%s, %s::jsonb, %s) "
               "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor, atualizado_em = excluded.atualizado_em",
               (CHAVE_CONFIG, json.dumps(limpo), now()))
    return load_config(db)


# --------------------------------------------------------------------------- consultas

def curvas_atuais(db, cliente_ids=None) -> dict[int, str]:
    """Curva atual de cada cliente: classificação no mês de referência mais recente do sistema."""
    mes = latest_month(db)
    if not mes:
        return {}
    sql = "SELECT cliente_id, classificacao FROM pagamentos_mensais WHERE mes_referencia = %s"
    params: list = [mes]
    if cliente_ids is not None:
        if not cliente_ids:
            return {}
        sql += " AND cliente_id = ANY(%s)"
        params.append(list(cliente_ids))
    return {r[0]: r[1] for r in db.execute(sql, params).fetchall()}


_SELECT = ("SELECT v.*, c.codigo, coalesce(c.nome_fantasia, c.razao_social) AS cliente_nome, "
           "c.razao_social AS cliente_razao, c.ultima_visita_realizada FROM visitas v JOIN clientes c ON c.id = v.cliente_id ")


def _serialize(r, curvas: dict, ref: date) -> dict:
    d = {k: r[k] for k in ("id", "cliente_id", "data", "hora", "vendedor", "observacoes", "status", "origem",
                           "realizada_em", "curva", "codigo", "cliente_nome", "criado_em", "atualizado_em")}
    d["status_rotulo"] = STATUS.get(r["status"], r["status"])
    d["origem_rotulo"] = ORIGENS.get(r["origem"], r["origem"])
    d["curva_atual"] = curvas.get(r["cliente_id"])
    d["atrasada"] = r["status"] == "agendada" and r["data"] < ref.isoformat()
    d["editavel"] = r["status"] != "realizada"
    return d


def get(db, visita_id: int):
    return db.execute(_SELECT + "WHERE v.id = %s", (visita_id,)).fetchone()


def listar(db, de=None, ate=None, status="", vendedor="", cliente_id=None, limite=2000) -> list[dict]:
    where, params = ["1=1"], []
    if _data(de):
        where.append("v.data >= %s"); params.append(de)
    if _data(ate):
        where.append("v.data <= %s"); params.append(ate)
    if status in STATUS:
        where.append("v.status = %s"); params.append(status)
    elif status == "atrasada":
        where.append("v.status = 'agendada' AND v.data < %s"); params.append(hoje().isoformat())
    if vendedor:
        where.append("lower(coalesce(v.vendedor, '')) = lower(%s)"); params.append(str(vendedor)[:MAX_VENDEDOR])
    if cliente_id:
        where.append("v.cliente_id = %s"); params.append(int(cliente_id))
    rows = db.execute(_SELECT + "WHERE " + " AND ".join(where)
                      + " ORDER BY v.data, v.hora NULLS FIRST, v.id LIMIT %s", params + [limite]).fetchall()
    curvas = curvas_atuais(db, {r["cliente_id"] for r in rows})
    ref = hoje()
    return [_serialize(r, curvas, ref) for r in rows]


def resumo_cliente(db, cliente_id: int) -> dict:
    """Dados de visita mostrados no cadastro do cliente (tudo calculado a partir da agenda)."""
    cfg = load_config(db)
    c = db.execute("SELECT ultima_visita_realizada FROM clientes WHERE id = %s", (cliente_id,)).fetchone()
    curva = curvas_atuais(db, [cliente_id]).get(cliente_id)
    ref = hoje()
    historico = [_serialize(r, {cliente_id: curva}, ref) for r in db.execute(
        _SELECT + "WHERE v.cliente_id = %s ORDER BY v.data DESC, v.hora DESC NULLS LAST, v.id DESC", (cliente_id,))]
    proxima = next((v for v in sorted(historico, key=lambda v: (v["data"], v["hora"] or ""))
                    if v["status"] == "agendada"), None)
    realizadas = sum(1 for v in historico if v["status"] == "realizada")
    intervalo = cfg["intervalo_meses"].get(curva) if curva else None
    iniciais = cfg["visitas_iniciais_manuais"]
    ultima = c["ultima_visita_realizada"] if c else None
    prevista = somar_meses(date.fromisoformat(ultima), intervalo).isoformat() if ultima and intervalo else None
    return {"ultima_visita_realizada": ultima, "proxima_visita": proxima, "curva_atual": curva,
            "frequencia_meses": intervalo, "visitas_realizadas": realizadas,
            "visitas_iniciais_manuais": iniciais,
            "automatico_ativo": bool(intervalo and iniciais is not None and realizadas >= iniciais and ultima),
            "proxima_prevista": prevista,
            "fora_do_intervalo": bool(prevista and prevista < ref.isoformat()),
            "historico": historico}


# --------------------------------------------------------------------------- escrita

def _limpar(body: dict, parcial: bool) -> tuple[dict, dict]:
    erros, v = {}, {}
    if not parcial or "data" in body:
        d = _data(body.get("data"))
        if d is None:
            erros["data"] = "Informe uma data válida."
        else:
            v["data"] = d.isoformat()
    if not parcial or "hora" in body:
        hora = str(body.get("hora") or "").strip()
        if hora and not HORA_RE.match(hora):
            erros["hora"] = "Use o horário no formato HH:MM."
        v["hora"] = hora or None
    if not parcial or "vendedor" in body:
        vend = re.sub(r"\s+", " ", str(body.get("vendedor") or "")).strip()
        if len(vend) > MAX_VENDEDOR:
            erros["vendedor"] = f"Use até {MAX_VENDEDOR} caracteres."
        v["vendedor"] = vend or None
    if not parcial or "observacoes" in body:
        obs = str(body.get("observacoes") or "").strip()
        if len(obs) > MAX_OBS:
            erros["observacoes"] = f"Use até {MAX_OBS} caracteres."
        v["observacoes"] = obs or None
    if not parcial or "status" in body:
        st = body.get("status") or "agendada"
        if st not in STATUS:
            erros["status"] = "Status inválido."
        v["status"] = st
    if "realizada_em" in body and body.get("realizada_em"):
        d = _data(body.get("realizada_em"))
        if d is None:
            erros["realizada_em"] = "Informe uma data de realização válida."
        elif d > hoje():
            erros["realizada_em"] = "A data da realização não pode ser futura."
        else:
            v["realizada_em"] = d.isoformat()
    return v, erros


def _data_realizacao(valores: dict, data_visita: str) -> str:
    """Data registrada automaticamente ao concluir: a data da visita (se já passou) ou hoje."""
    if valores.get("realizada_em"):
        return valores["realizada_em"]
    return min(data_visita, hoje().isoformat())


def _atualizar_ultima(db, cliente_id: int) -> None:
    db.execute("UPDATE clientes SET ultima_visita_realizada = (SELECT MAX(realizada_em) FROM visitas "
               "WHERE cliente_id = %s AND status = 'realizada') WHERE id = %s", (cliente_id, cliente_id))


def criar(db, body: dict) -> int:
    if not isinstance(body, dict):
        raise VisitaErro("Dados inválidos.")
    v, erros = _limpar(body, parcial=False)
    try:
        cliente_id = int(body.get("cliente_id"))
    except (TypeError, ValueError):
        cliente_id = None
    cliente = db.execute("SELECT id, vendedor FROM clientes WHERE id = %s", (cliente_id,)).fetchone() if cliente_id else None
    if cliente is None:
        erros["cliente_id"] = "Selecione um cliente cadastrado."
    if v.get("status") == "realizada" and v.get("data") and v["data"] > hoje().isoformat():
        erros["status"] = "Uma visita com data futura não pode estar realizada."
    if erros:
        raise VisitaErro("Corrija os campos destacados.", erros)
    realizada_em = _data_realizacao(v, v["data"]) if v["status"] == "realizada" else None
    stamp = now()
    novo = db.execute(
        "INSERT INTO visitas (cliente_id, data, hora, vendedor, observacoes, status, origem, realizada_em, "
        "criado_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, 'manual', %s, %s, %s) RETURNING id",
        (cliente_id, v["data"], v["hora"], v["vendedor"], v["observacoes"], v["status"], realizada_em,
         stamp, stamp)).fetchone()[0]
    if realizada_em:
        _atualizar_ultima(db, cliente_id)
    sincronizar(db, [cliente_id])
    return novo


def atualizar(db, visita_id: int, body: dict) -> None:
    if not isinstance(body, dict):
        raise VisitaErro("Dados inválidos.")
    atual = get(db, visita_id)
    if atual is None:
        raise VisitaErro("Visita não encontrada.", status=404)
    if "cliente_id" in body and body["cliente_id"] not in (None, "") and int(body["cliente_id"]) != atual["cliente_id"]:
        raise VisitaErro("O cliente de uma visita não pode ser trocado. Cancele esta e agende outra.")
    v, erros = _limpar(body, parcial=True)
    if atual["status"] == "realizada":
        # visita concluída: o histórico é preservado; só as observações podem ser completadas
        mudou = {k for k in v if k != "observacoes" and v[k] != atual[k]}
        if mudou:
            raise VisitaErro("Esta visita já foi realizada e não pode ser alterada nem substituída "
                             "(somente as observações).", status=409)
    if erros:
        raise VisitaErro("Corrija os campos destacados.", erros)
    novo = {k: v.get(k, atual[k]) for k in ("data", "hora", "vendedor", "observacoes", "status")}
    # concluir antes da data agendada é permitido (a visita foi feita antes): a data da realização nunca é futura
    concluiu = atual["status"] != "realizada" and novo["status"] == "realizada"
    realizada_em = _data_realizacao(v, novo["data"]) if concluiu else atual["realizada_em"]
    origem = atual["origem"]
    if origem == "automatica" and any(novo[k] != atual[k] for k in ("data", "hora", "vendedor")):
        origem = "manual"   # o usuário assumiu esta visita: o agendamento automático não a altera mais
    db.execute("UPDATE visitas SET data = %s, hora = %s, vendedor = %s, observacoes = %s, status = %s, origem = %s, "
               "realizada_em = %s, atualizado_em = %s WHERE id = %s",
               (novo["data"], novo["hora"], novo["vendedor"], novo["observacoes"], novo["status"], origem,
                realizada_em, now(), visita_id))
    if concluiu:
        _atualizar_ultima(db, atual["cliente_id"])
    sincronizar(db, [atual["cliente_id"]])


def sincronizar(db, cliente_ids=None) -> dict:
    """Gera ou recalcula a próxima visita automática dos clientes (todos, ou os informados).

    Cria só quando o cliente não tem nenhuma visita agendada; recalcula a automática pendente quando a data
    prevista mudou (outra curva, outro intervalo ou nova visita realizada). Nunca mexe em visita manual nem em
    visitas já concluídas, canceladas ou não realizadas."""
    out = {"criadas": 0, "recalculadas": 0}
    cfg = load_config(db)
    iniciais = cfg["visitas_iniciais_manuais"]
    if iniciais is None or not any(cfg["intervalo_meses"].values()):
        return out
    sql = ("SELECT c.id, c.vendedor, c.ultima_visita_realizada, "
           "(SELECT COUNT(*) FROM visitas v WHERE v.cliente_id = c.id AND v.status = 'realizada') AS realizadas "
           "FROM clientes c WHERE c.ultima_visita_realizada IS NOT NULL")
    params: list = []
    if cliente_ids is not None:
        ids = [int(i) for i in cliente_ids if i]
        if not ids:
            return out
        sql += " AND c.id = ANY(%s)"
        params.append(ids)
    clientes = db.execute(sql, params).fetchall()
    if not clientes:
        return out
    ids = [c["id"] for c in clientes]
    curvas = curvas_atuais(db, ids)
    pendentes: dict[int, list] = {}
    for r in db.execute("SELECT id, cliente_id, origem, data, previsto, curva FROM visitas "
                        "WHERE status = 'agendada' AND cliente_id = ANY(%s)", (ids,)).fetchall():
        pendentes.setdefault(r["cliente_id"], []).append(r)
    ref, stamp = hoje(), now()
    for c in clientes:
        curva = curvas.get(c["id"])
        intervalo = cfg["intervalo_meses"].get(curva) if curva else None
        if not intervalo or c["realizadas"] < iniciais:
            continue
        previsto = somar_meses(date.fromisoformat(c["ultima_visita_realizada"]), intervalo).isoformat()
        data = max(previsto, ref.isoformat())
        pend = pendentes.get(c["id"], [])
        if any(p["origem"] == "manual" for p in pend):
            continue                      # já há visita agendada pelo usuário: não cria nem altera nada
        auto = [p for p in pend if p["origem"] == "automatica"]
        if auto:
            p = auto[0]
            if p["previsto"] != previsto:  # curva/intervalo/última visita mudou: segue a nova frequência
                db.execute("UPDATE visitas SET data = %s, previsto = %s, curva = %s, atualizado_em = %s "
                           "WHERE id = %s AND status = 'agendada' AND origem = 'automatica'",
                           (data, previsto, curva, stamp, p["id"]))
                out["recalculadas"] += 1
            continue
        criada = db.execute(
            "INSERT INTO visitas (cliente_id, data, hora, vendedor, observacoes, status, origem, previsto, curva, "
            "criado_em, atualizado_em) VALUES (%s, %s, NULL, %s, NULL, 'agendada', 'automatica', %s, %s, %s, %s) "
            "ON CONFLICT DO NOTHING RETURNING id",
            (c["id"], data, c["vendedor"], previsto, curva, stamp, stamp)).fetchone()
        out["criadas"] += 1 if criada else 0
    return out


# --------------------------------------------------------------------------- alertas

def alertas(db) -> dict:
    cfg = load_config(db)
    ref = hoje()
    hoje_s = ref.isoformat()
    ate = (ref + timedelta(days=int(cfg["dias_proximas"] or 7))).isoformat()

    def lista(where, params):
        rows = db.execute(_SELECT + "WHERE " + where + " ORDER BY v.data, v.hora NULLS FIRST LIMIT %s",
                          params + [LIMITE_ALERTAS]).fetchall()
        curvas = curvas_atuais(db, {r["cliente_id"] for r in rows})
        return [_serialize(r, curvas, ref) for r in rows]

    proximas = lista("v.status = 'agendada' AND v.data >= %s AND v.data <= %s", [hoje_s, ate])
    atrasadas = lista("v.status = 'agendada' AND v.data < %s", [hoje_s])
    curvas = curvas_atuais(db)
    sem_visita = []
    if cfg["meses_sem_visita"]:
        limite = somar_meses(ref, -int(cfg["meses_sem_visita"])).isoformat()
        sem_visita = [_cliente(r, curvas) for r in db.execute(
            "SELECT id, codigo, coalesce(nome_fantasia, razao_social) AS nome, vendedor, ultima_visita_realizada "
            "FROM clientes WHERE ultima_visita_realizada < %s ORDER BY ultima_visita_realizada LIMIT %s",
            (limite, LIMITE_ALERTAS)).fetchall()]
    fora = []
    alvo = {c: cfg["intervalo_meses"][c] for c in ("A+", "A") if cfg["intervalo_meses"].get(c)}
    if alvo:
        ids = [i for i, cl in curvas.items() if cl in alvo]
        if ids:
            for r in db.execute("SELECT id, codigo, coalesce(nome_fantasia, razao_social) AS nome, vendedor, "
                                "ultima_visita_realizada FROM clientes WHERE id = ANY(%s)", (ids,)).fetchall():
                ultima = r["ultima_visita_realizada"]
                prevista = somar_meses(date.fromisoformat(ultima), alvo[curvas[r["id"]]]).isoformat() if ultima else None
                if prevista is None or prevista < hoje_s:
                    fora.append({**_cliente(r, curvas), "prevista": prevista,
                                 "intervalo_meses": alvo[curvas[r["id"]]]})
        fora.sort(key=lambda x: (x["curva_atual"] != "A+", x["prevista"] or "", x["nome"] or ""))
    return {"hoje": hoje_s, "dias_proximas": cfg["dias_proximas"], "meses_sem_visita": cfg["meses_sem_visita"],
            "proximas": proximas, "atrasadas": atrasadas,
            "sem_visita": sem_visita, "fora_intervalo": fora[:LIMITE_ALERTAS], "total_fora_intervalo": len(fora),
            "intervalos_configurados": bool(alvo)}


def _cliente(r, curvas) -> dict:
    return {"cliente_id": r["id"], "codigo": r["codigo"], "nome": r["nome"], "vendedor": r["vendedor"],
            "ultima_visita_realizada": r["ultima_visita_realizada"], "curva_atual": curvas.get(r["id"])}
