"""Agenda de visitas e tarefas: cadastro, status, histórico e geração automática pela tabela de meses.

Regras (rodadas 20 e 21):
- Cada tarefa pertence a um cliente, tem vendedor responsável (o mesmo texto do campo vendedor do cadastro; o sistema
  não tem tabela de vendedores) e um TIPO: visita presencial (●), contato por WhatsApp (◆) ou ação HOMIO (✉).
  O significado da ação HOMIO não é presumido: rótulo e descrição de cada tipo são configuráveis.
  Status: agendada, realizada, cancelada, não realizada.
- Ao concluir uma VISITA PRESENCIAL: grava a data da realização e atualiza `clientes.ultima_visita_realizada`.
  WhatsApp e HOMIO concluídos ficam no histórico, mas não mudam a última visita. Tarefa realizada não é alterada
  nem substituída (só as observações) e nenhuma tarefa lançada pelo usuário é apagada (cancelar é um status).
- Curva atual = classificação no mês de referência mais recente do sistema (a mesma da lista de clientes).
  Região = Região 1 do cadastro (Zona, pela tabela de CEP).
- Geração automática: regras REGIÃO × CURVA × TIPO × MESES (sem intervalos genéricos). A Zona Leste vem com a tabela
  oficial enviada pelo usuário; as demais regiões ficam sem regra até serem configuradas. Para cada mês da regra,
  dentro do horizonte (padrão 12 meses a partir do mês atual), uma tarefa no N-ésimo dia útil (seg–sex; padrão 1º;
  no mês em curso, se esse dia já passou, a tarefa nasce para hoje).
- Sem duplicidade: no máximo uma tarefa automática por cliente × tipo × mês (índice único no banco); não gera se o
  cliente já tem tarefa lançada pelo usuário do mesmo tipo naquele mês (e retira a automática ainda não tocada).
  Tarefa automática cancelada ou não realizada também não é gerada de novo. Tarefa automática editada pelo usuário
  (data, horário, vendedor, tipo) fica marcada como ajustada e o sistema não a altera mais.
- Mudança de curva/região/regra: as tarefas automáticas futuras ainda não tocadas (agendadas, não ajustadas) que não
  valem mais são retiradas e as da nova regra são geradas. Concluídas, canceladas, não realizadas, ajustadas e
  as de meses passados ficam como estão (histórico preservado).
Nenhuma função faz commit: quem chama controla a transação.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone

from .classification import LABELS
from .repository import _json_obj, latest_month, now

STATUS = {"agendada": "Agendada", "realizada": "Realizada", "cancelada": "Cancelada",
          "nao_realizada": "Não realizada"}
ORIGENS = {"manual": "Manual", "automatica": "Automática"}
SIMBOLOS = {"presencial": "●", "whatsapp": "◆", "homio": "✉"}
TIPOS_PADRAO = {
    "presencial": {"rotulo": "Visita presencial", "descricao": None},
    "whatsapp": {"rotulo": "Contato por WhatsApp", "descricao": None},
    "homio": {"rotulo": "Ação HOMIO", "descricao": None},     # significado não presumido (configurável)
}
TIPO_VISITA = "presencial"     # só a visita presencial atualiza a última visita realizada
# Tabela oficial de frequência da Zona Leste (enviada pelo usuário). Só os meses marcados; nenhum mês preenchido.
REGRAS_OFICIAIS = [
    {"regiao1": "Zona Leste", "curva": "A+", "tipo": "presencial", "meses": list(range(1, 13))},
    {"regiao1": "Zona Leste", "curva": "A", "tipo": "presencial", "meses": [1, 3, 5, 7, 9, 11]},
    {"regiao1": "Zona Leste", "curva": "B", "tipo": "presencial", "meses": [1, 4, 7, 10]},
    {"regiao1": "Zona Leste", "curva": "B", "tipo": "whatsapp", "meses": [2, 3, 5, 6, 8, 9, 11]},
    {"regiao1": "Zona Leste", "curva": "C", "tipo": "homio", "meses": [1, 3, 5, 7, 9, 11]},
]
CHAVE_CONFIG = "agenda_visitas"
PADROES = {"dia_util": 1, "horizonte_meses": 12, "dias_proximas": 7, "meses_sem_visita": None}
LIMITES = {"dia_util": (1, 20), "horizonte_meses": (1, 24), "dias_proximas": (1, 90), "meses_sem_visita": (1, 120)}
MESES_ABREV = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DATA_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HORA_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAX_OBS = 4000
MAX_VENDEDOR = 100
MAX_REGRAS = 300
LIMITE_ALERTAS = 200


class VisitaErro(Exception):
    def __init__(self, mensagem: str, campos: dict | None = None, status: int = 400):
        super().__init__(mensagem)
        self.campos = campos or {}
        self.status = status


FUSO_BRASILIA = timezone(timedelta(hours=-3))      # sem horário de verão desde 2019


def agora() -> datetime:
    """Momento atual no horário de Brasília. O Worker roda em UTC: date.today() lá vira o dia seguinte às 21h."""
    return datetime.now(FUSO_BRASILIA)


def hoje() -> date:
    """Data de hoje no horário de Brasília (função separada para os testes poderem fixar o dia)."""
    return agora().date()


def momento_finalizacao() -> tuple[str, str]:
    """(finalizada_em, data da realização): o instante real do clique, gerado no servidor.

    A data vem de hoje() para continuar coerente com os testes que fixam o dia."""
    t = agora()
    d = hoje()
    if t.date() != d:                                  # dia fixado (testes): mantém o horário, troca a data
        t = t.replace(year=d.year, month=d.month, day=d.day)
    return t.isoformat(timespec="seconds"), d.isoformat()


def somar_meses(d: date, meses: int) -> date:
    m = d.month - 1 + meses
    return date(d.year + m // 12, m % 12 + 1, 1)


# feriados nacionais de data fixa (Lei 662/1949 e alterações; 20/11 pela Lei 14.759/2023) + Sexta-feira Santa.
# Feriados estaduais/municipais e pontos facultativos não entram (cada tarefa pode ser remarcada no calendário).
FERIADOS_FIXOS = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25)}


def _pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher, calendário gregoriano)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l) // 433
    mes = (h + l - 7 * m + 90) // 25
    return date(ano, mes, (h + l - 7 * m + 33 * mes + 19) % 32)


def eh_dia_util(d: date) -> bool:
    return d.weekday() < 5 and (d.month, d.day) not in FERIADOS_FIXOS and d != _pascoa(d.year) - timedelta(days=2)


def dia_util(ano: int, mes: int, n: int) -> date:
    """N-ésimo dia útil do mês (segunda a sexta, fora os feriados nacionais)."""
    d, contados, ultimo = date(ano, mes, 1), 0, None
    while d.month == mes:
        if eh_dia_util(d):
            contados, ultimo = contados + 1, d
            if contados == n:
                return d
        d += timedelta(days=1)
    return ultimo             # mês com menos dias úteis que N: último dia útil


def _data(texto) -> date | None:
    if not isinstance(texto, str) or not DATA_RE.match(texto):
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def _chave_regiao(texto) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip().lower()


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
    from .db import lembrar
    return lembrar(db, "config_visitas", "configuracoes_sistema", lambda: _load_config(db))


def _load_config(db) -> dict:
    row = db.execute("SELECT valor FROM configuracoes_sistema WHERE chave = %s", (CHAVE_CONFIG,)).fetchone()
    salvo = _json_obj(row["valor"]) if row else {}
    tipos_salvos = salvo.get("tipos") if isinstance(salvo.get("tipos"), dict) else {}
    tipos = {}
    for k, padrao in TIPOS_PADRAO.items():
        t = tipos_salvos.get(k) if isinstance(tipos_salvos.get(k), dict) else {}
        tipos[k] = {"rotulo": t.get("rotulo") or padrao["rotulo"], "descricao": t.get("descricao"),
                    "simbolo": SIMBOLOS[k]}
    regras = salvo.get("regras") if isinstance(salvo.get("regras"), list) else None
    cfg = {"tipos": tipos,
           "regras": [dict(r) for r in (REGRAS_OFICIAIS if regras is None else regras)],
           "regras_oficiais": regras is None}
    for k, padrao in PADROES.items():
        cfg[k] = salvo.get(k, padrao)
    return cfg


def save_config(db, body: dict) -> dict:
    if not isinstance(body, dict):
        raise VisitaErro("Dados inválidos.")
    erros, limpo = {}, {"tipos": {}, "regras": []}
    tipos = body.get("tipos") if isinstance(body.get("tipos"), dict) else {}
    for k in TIPOS_PADRAO:
        t = tipos.get(k) if isinstance(tipos.get(k), dict) else {}
        rotulo = re.sub(r"\s+", " ", str(t.get("rotulo") or "")).strip() or TIPOS_PADRAO[k]["rotulo"]
        descricao = str(t.get("descricao") or "").strip() or None
        if len(rotulo) > 60:
            erros[f"tipo.{k}.rotulo"] = "Use até 60 caracteres."
        if descricao and len(descricao) > 500:
            erros[f"tipo.{k}.descricao"] = "Use até 500 caracteres."
        limpo["tipos"][k] = {"rotulo": rotulo, "descricao": descricao}
    regras = body.get("regras")
    if not isinstance(regras, list) or len(regras) > MAX_REGRAS:
        erros["regras"] = "Lista de regras inválida."
        regras = []
    vistas = set()
    for i, r in enumerate(regras):
        if not isinstance(r, dict):
            erros[f"regra.{i}"] = "Regra inválida."
            continue
        regiao = re.sub(r"\s+", " ", str(r.get("regiao1") or "")).strip()
        curva, tipo = r.get("curva"), r.get("tipo")
        meses = r.get("meses") if isinstance(r.get("meses"), list) else []
        try:
            meses = sorted({int(m) for m in meses})
        except (TypeError, ValueError):
            meses = [0]
        if not regiao or len(regiao) > 100:
            erros[f"regra.{i}"] = "Informe a região (até 100 caracteres)."
        elif curva not in LABELS:
            erros[f"regra.{i}"] = "Curva inválida (A+, A, B ou C)."
        elif tipo not in TIPOS_PADRAO:
            erros[f"regra.{i}"] = "Tipo de tarefa inválido."
        elif not meses or any(m < 1 or m > 12 for m in meses):
            erros[f"regra.{i}"] = "Marque pelo menos um mês (1 a 12)."
        elif (_chave_regiao(regiao), curva, tipo) in vistas:
            erros[f"regra.{i}"] = "Regra repetida para a mesma região, curva e tipo."
        else:
            vistas.add((_chave_regiao(regiao), curva, tipo))
            limpo["regras"].append({"regiao1": regiao, "curva": curva, "tipo": tipo, "meses": meses})
    for campo, rotulo, obrig in (("dia_util", "o dia útil do mês", True), ("horizonte_meses", "o horizonte em meses", True),
                                 ("dias_proximas", "os dias de visitas próximas", True),
                                 ("meses_sem_visita", "os meses sem visita", False)):
        try:
            limpo[campo] = _inteiro(body.get(campo), LIMITES[campo], rotulo, obrig)
        except VisitaErro as exc:
            erros[campo] = str(exc)
    if erros:
        raise VisitaErro("Corrija os campos destacados.", erros)
    db.execute("INSERT INTO configuracoes_sistema (chave, valor, atualizado_em) VALUES (%s, %s::jsonb, %s) "
               "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor, atualizado_em = excluded.atualizado_em",
               (CHAVE_CONFIG, json.dumps(limpo, ensure_ascii=False), now()))
    return load_config(db)


def _indice_regras(cfg) -> dict:
    """(região normalizada, curva) -> [(tipo, meses)]"""
    idx: dict = {}
    for r in cfg["regras"]:
        idx.setdefault((_chave_regiao(r["regiao1"]), r["curva"]), []).append((r["tipo"], r["meses"]))
    return idx


def regras_do_cliente(cfg, regiao1, curva) -> list[dict]:
    if not regiao1 or not curva:
        return []
    return [{"tipo": t, "rotulo": cfg["tipos"][t]["rotulo"], "simbolo": SIMBOLOS[t], "meses": m,
             "meses_rotulo": ", ".join(MESES_ABREV[x - 1] for x in m) if len(m) < 12 else "todos os meses"}
            for t, m in _indice_regras(cfg).get((_chave_regiao(regiao1), curva), [])]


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
        params.append(sorted(set(cliente_ids)))
    if cliente_ids is not None and len(params[1]) <= 50:   # salvar/listar poucos clientes: a mesma pergunta se repete
        from .db import lembrar
        return lembrar(db, ("curvas", mes, tuple(params[1])), "pagamentos_mensais",
                       lambda: {r[0]: r[1] for r in db.execute(sql, params).fetchall()})
    return {r[0]: r[1] for r in db.execute(sql, params).fetchall()}


_SELECT = ("SELECT v.*, c.codigo, coalesce(c.nome_fantasia, c.razao_social) AS cliente_nome, c.regiao1, "
           "c.ultima_visita_realizada, c.endereco, c.numero, c.bairro, c.cidade, c.estado, c.cep, c.latitude, "
           "c.longitude, ng.titulo AS negocio_titulo FROM visitas v JOIN clientes c ON c.id = v.cliente_id "
           "LEFT JOIN negocios ng ON ng.id = v.negocio_id ")


def _serialize(r, curvas: dict, ref: date, tipos: dict) -> dict:
    d = {k: r[k] for k in ("id", "cliente_id", "data", "hora", "vendedor", "observacoes", "status", "origem",
                           "realizada_em", "curva", "tipo", "competencia", "ajustada", "codigo", "cliente_nome",
                           "regiao1", "criado_em", "atualizado_em")}
    d["finalizada_em"], d["finalizada_por"] = r.get("finalizada_em"), r.get("finalizada_por")
    d["negocio_id"], d["negocio_titulo"] = r.get("negocio_id"), r.get("negocio_titulo")
    d["criado_por"] = r.get("criado_por")
    d["criado_br"] = _criado_br(r["criado_em"])
    # excluir: só tarefa manual ainda pendente (realizadas, canceladas e não realizadas são histórico; a automática
    # voltaria na próxima geração — para tirá-la da agenda, a etapa Cancelada)
    d["pode_excluir"] = r["status"] == "agendada" and r["origem"] == "manual"
    d["status_rotulo"] = STATUS.get(r["status"], r["status"])
    d["origem_rotulo"] = ORIGENS.get(r["origem"], r["origem"])
    d["tipo_rotulo"] = tipos.get(r["tipo"], {}).get("rotulo", r["tipo"])
    d["simbolo"] = SIMBOLOS.get(r["tipo"], "")
    d["curva_atual"] = curvas.get(r["cliente_id"])
    d["atrasada"] = r["status"] == "agendada" and r["data"] < ref.isoformat()
    d["editavel"] = r["status"] != "realizada"
    if "endereco" in r:          # endereço do cliente para a rota do dia e o link do Waze
        from .google_agenda import endereco
        d["endereco"] = endereco(r)
    return d


def _criado_br(valor) -> str | None:
    """criado_em (gravado por repository.now(), no horário do servidor — UTC no Worker) em Brasília, AAAA-MM-DDTHH:MM."""
    try:
        d = datetime.fromisoformat(str(valor))
    except (TypeError, ValueError):
        return None
    return d.astimezone(FUSO_BRASILIA).strftime("%Y-%m-%dT%H:%M")


def _serializar(db, rows, cfg_quadro=None) -> list[dict]:
    from . import quadro                      # coluna do quadro (Kanban) em que cada tarefa aparece
    curvas = curvas_atuais(db, {r["cliente_id"] for r in rows})
    tipos = load_config(db)["tipos"]
    cfg_quadro = cfg_quadro or (quadro.load(db) if rows else None)
    ref = hoje()
    from .google_agenda import configurado, estados_visitas   # situação no Google Agenda (contas ligadas)
    # sem a integração configurada (segredos do Worker) não existe conta ligada: nenhuma consulta a mais
    google = estados_visitas(db, [r["id"] for r in rows]) if rows and configurado() else {}
    out = []
    for r in rows:
        d = _serialize(r, curvas, ref, tipos)
        d["google"] = google.get(r["id"])
        col = quadro.coluna_efetiva(cfg_quadro, r["status"], r.get("etapa"))
        d.update(etapa_id=col["id"] if col else None, etapa_nome=col["nome"] if col else None,
                 etapa_cor=col["cor"] if col else None)
        out.append(d)
    return out


def serializar_uma(db, row) -> dict:
    return _serializar(db, [row])[0]


def get(db, visita_id: int):
    return db.execute(_SELECT + "WHERE v.id = %s", (visita_id,)).fetchone()


def sem_acento_sql(expr: str) -> str:
    """Expressão SQL em minúsculas e sem acentos (comparável a validation.norm_search), sem depender de extensão."""
    return (f"translate(lower(coalesce({expr}, '')), 'áàâãäéèêëíìîïóòôõöúùûüçñ', "
            "'aaaaaeeeeiiiiooooouuuucn')")


CAMPOS_DATA = {"data": "v.data", "criado": "left(v.criado_em, 10)", "realizada": "v.realizada_em"}


def _filtro_lista(de=None, ate=None, status="", vendedor="", cliente_id=None, tipo="", q="", etapa="",
                  db=None, negocio_id=None, campo="data") -> tuple[str, list]:
    """Condições da lista de tarefas (alias v = visitas, c = clientes). `etapa`: a coluna/etapa da tarefa (Pendente,
    Em andamento, Realizada...), pela mesma regra do quadro; `q`: cliente (código, nome, CNPJ), responsável ou
    observações — cada palavra precisa aparecer em algum deles."""
    where, params = ["1=1"], []
    col = CAMPOS_DATA.get(campo, "v.data")      # período por: data agendada, data de criação ou de realização
    if _data(de):
        where.append(f"{col} >= %s"); params.append(de)
    if _data(ate):
        where.append(f"{col} <= %s"); params.append(ate)
    if status in STATUS:
        where.append("v.status = %s"); params.append(status)
    elif status == "atrasada":
        where.append("v.status = 'agendada' AND v.data < %s"); params.append(hoje().isoformat())
    if tipo in TIPOS_PADRAO:
        where.append("v.tipo = %s"); params.append(tipo)
    if vendedor:
        where.append("lower(coalesce(v.vendedor, '')) = lower(%s)"); params.append(str(vendedor)[:MAX_VENDEDOR])
    if cliente_id:
        where.append("v.cliente_id = %s"); params.append(int(cliente_id))
    if negocio_id:
        where.append("v.negocio_id = %s"); params.append(int(negocio_id))
    if etapa and db is not None:
        from . import quadro
        cfg = quadro.load(db)
        col = quadro.coluna(cfg, etapa)
        if col is None:
            where.append("1=0")                  # etapa que não existe mais: nenhuma tarefa
        else:
            sql, p = quadro._condicao(cfg, col)
            where.append(sql); params += p
    from .validation import norm_search
    for token in norm_search(str(q or "")[:100]).split()[:8]:
        like = "%" + token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(f"(c.busca LIKE %s OR {sem_acento_sql('v.vendedor')} LIKE %s "
                     f"OR {sem_acento_sql('v.observacoes')} LIKE %s)")
        params += [like, like, like]
    return " AND ".join(where), params


# Ordenação da lista de tarefas (a chave vem da tela; qualquer outra vale "data"). O id no fim deixa a ordem estável
# entre as páginas.
ORDENS = {
    # mais urgentes primeiro: pendentes pelo prazo (atrasadas no topo); depois as encerradas, das mais recentes
    "urgentes": "(v.status <> 'agendada'), CASE WHEN v.status = 'agendada' THEN v.data END, "
                "CASE WHEN v.status = 'agendada' THEN v.hora END NULLS FIRST, v.data DESC, v.hora DESC NULLS LAST, v.id",
    "data": "v.data, v.hora NULLS FIRST, v.id",
    "data_desc": "v.data DESC, v.hora DESC NULLS LAST, v.id DESC",
    "cliente": "lower(coalesce(c.nome_fantasia, c.razao_social)), v.data, v.id",
    "responsavel": "lower(v.vendedor) NULLS LAST, v.data, v.id",
    "tipo": "v.tipo, v.data, v.id",
}


def listar(db, de=None, ate=None, status="", vendedor="", cliente_id=None, tipo="", limite=5000,
           offset=0, q="", etapa="", ordem="data", negocio_id=None, campo="data") -> list[dict]:
    where, params = _filtro_lista(de, ate, status, vendedor, cliente_id, tipo, q, etapa, db, negocio_id, campo)
    rows = db.execute(_SELECT + "WHERE " + where + " ORDER BY " + ORDENS.get(ordem, ORDENS["data"])
                      + " LIMIT %s OFFSET %s", params + [limite, max(0, int(offset))]).fetchall()
    return _serializar(db, rows)


def contar(db, de=None, ate=None, status="", vendedor="", cliente_id=None, tipo="", q="", etapa="",
           negocio_id=None, campo="data") -> int:
    where, params = _filtro_lista(de, ate, status, vendedor, cliente_id, tipo, q, etapa, db, negocio_id, campo)
    juntar = " JOIN clientes c ON c.id = v.cliente_id" if q and q.strip() else ""
    return db.execute("SELECT COUNT(*) FROM visitas v" + juntar + " WHERE " + where, params).fetchone()[0]


def _mes_esperado(regras: list[dict], ref: date) -> date | None:
    """Primeiro dia do último mês com visita presencial prevista ANTES do mês atual (até 12 meses atrás)."""
    meses = next((r["meses"] for r in regras if r["tipo"] == TIPO_VISITA), None)
    if not meses:
        return None
    for volta in range(1, 13):
        m = somar_meses(date(ref.year, ref.month, 1), -volta)
        if m.month in meses:
            return m
    return None


def resumo_cliente(db, cliente_id: int) -> dict:
    """Dados de visita mostrados no cadastro do cliente (tudo calculado a partir da agenda)."""
    cfg = load_config(db)
    c = db.execute("SELECT regiao1, ultima_visita_realizada FROM clientes WHERE id = %s", (cliente_id,)).fetchone()
    curva = curvas_atuais(db, [cliente_id]).get(cliente_id)
    ref = hoje()
    rows = db.execute(_SELECT + "WHERE v.cliente_id = %s ORDER BY v.data DESC, v.hora DESC NULLS LAST, v.id DESC",
                      (cliente_id,)).fetchall()
    historico = _serializar(db, rows)
    agendadas = sorted((v for v in historico if v["status"] == "agendada"), key=lambda v: (v["data"], v["hora"] or ""))
    regras = regras_do_cliente(cfg, c["regiao1"] if c else None, curva)
    ultima = c["ultima_visita_realizada"] if c else None
    esperado = _mes_esperado(regras, ref)
    return {"ultima_visita_realizada": ultima, "regiao1": c["regiao1"] if c else None, "curva_atual": curva,
            "proxima_visita": next((v for v in agendadas if v["tipo"] == TIPO_VISITA), None),
            "proxima_tarefa": agendadas[0] if agendadas else None,
            "regras": regras, "automatico_ativo": bool(regras),
            "mes_esperado": esperado.isoformat()[:7] if esperado else None,
            "fora_do_intervalo": bool(esperado and (not ultima or ultima < esperado.isoformat())),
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
    if not parcial or "tipo" in body:
        tp = body.get("tipo") or TIPO_VISITA
        if tp not in TIPOS_PADRAO:
            erros["tipo"] = "Tipo de tarefa inválido."
        v["tipo"] = tp
    if "realizada_em" in body and body.get("realizada_em"):
        d = _data(body.get("realizada_em"))
        if d is None:
            erros["realizada_em"] = "Informe uma data de realização válida."
        elif d > hoje():
            erros["realizada_em"] = "A data da realização não pode ser futura."
        else:
            v["realizada_em"] = d.isoformat()
    return v, erros


def _data_realizacao(valores: dict, dia_finalizacao: str) -> str:
    """Data da realização: a informada no diálogo ou o dia REAL da finalização (nunca a data agendada)."""
    return valores.get("realizada_em") or dia_finalizacao


def _negocio(db, valor, cliente_id: int, erros: dict) -> int | None:
    """Negócio (oportunidade) a que a tarefa se refere: opcional; precisa existir e ser do MESMO cliente da tarefa.
    Só faz o vínculo: a tarefa não muda a etapa do negócio e nenhum negócio é criado a partir de uma tarefa."""
    if valor in (None, "", 0, "0"):
        return None
    try:
        nid = int(valor)
    except (TypeError, ValueError):
        erros["negocio_id"] = "Oportunidade inválida."
        return None
    r = db.execute("SELECT cliente_id FROM negocios WHERE id = %s", (nid,)).fetchone()
    if r is None:
        erros["negocio_id"] = "Esta oportunidade não existe mais."
    elif r[0] != cliente_id:
        erros["negocio_id"] = "A oportunidade escolhida é de outro cliente."
    return nid


def _atualizar_ultima(db, cliente_id: int) -> None:
    db.execute("UPDATE clientes SET ultima_visita_realizada = (SELECT MAX(realizada_em) FROM visitas "
               "WHERE cliente_id = %s AND status = 'realizada' AND tipo = %s) WHERE id = %s",
               (cliente_id, TIPO_VISITA, cliente_id))


def criar(db, body: dict, usuario: str | None = None) -> int:
    if not isinstance(body, dict):
        raise VisitaErro("Dados inválidos.")
    v, erros = _limpar(body, parcial=False)
    try:
        cliente_id = int(body.get("cliente_id"))
    except (TypeError, ValueError):
        cliente_id = None
    cliente = db.execute("SELECT id FROM clientes WHERE id = %s", (cliente_id,)).fetchone() if cliente_id else None
    if cliente is None:
        erros["cliente_id"] = "Selecione um cliente cadastrado."
    negocio_id = _negocio(db, body.get("negocio_id"), cliente_id, erros) if cliente is not None else None
    if v.get("status") == "realizada" and v.get("data") and v["data"] > hoje().isoformat():
        erros["status"] = "Uma tarefa com data futura não pode estar realizada."
    if erros:
        raise VisitaErro("Corrija os campos destacados.", erros)
    finalizada_em = finalizada_por = realizada_em = None
    if v["status"] == "realizada":
        # registrar uma visita que JÁ aconteceu (criada como realizada, data passada): a realização é a data dela;
        # finalizada_em/por guardam quando e quem registrou
        finalizada_em, dia = momento_finalizacao()
        realizada_em, finalizada_por = v.get("realizada_em") or min(v["data"], dia), usuario
    stamp = now()
    novo = db.execute(
        "INSERT INTO visitas (cliente_id, data, hora, vendedor, observacoes, status, origem, tipo, realizada_em, "
        "finalizada_em, finalizada_por, negocio_id, criado_por, criado_em, atualizado_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'manual', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (cliente_id, v["data"], v["hora"], v["vendedor"], v["observacoes"], v["status"], v["tipo"], realizada_em,
         finalizada_em, finalizada_por, negocio_id, usuario, stamp, stamp)).fetchone()[0]
    if realizada_em and v["tipo"] == TIPO_VISITA:
        _atualizar_ultima(db, cliente_id)
    return novo


def atualizar(db, visita_id: int, body: dict, reabrir: bool = False, atual=None, usuario: str | None = None) -> None:
    """`reabrir`: só pelo quadro (Kanban) — a tarefa realizada pode voltar para uma etapa em aberto/cancelada.
    A data da realização sai da tarefa, a última visita do cliente é recalculada pelas visitas que continuam
    realizadas e a mudança fica registrada em visitas_historico (data e usuário)."""
    if not isinstance(body, dict):
        raise VisitaErro("Dados inválidos.")
    atual = atual if atual is not None else get(db, visita_id)     # quem chama já leu a tarefa: não lê de novo
    if atual is None:
        raise VisitaErro("Tarefa não encontrada.", status=404)
    if "cliente_id" in body and body["cliente_id"] not in (None, "") and int(body["cliente_id"]) != atual["cliente_id"]:
        raise VisitaErro("O cliente de uma tarefa não pode ser trocado. Cancele esta e agende outra.")
    v, erros = _limpar(body, parcial=True)
    # vínculo com o negócio: pode mudar em qualquer tarefa (inclusive realizada), não mexe no histórico da visita
    negocio_id = (_negocio(db, body.get("negocio_id"), atual["cliente_id"], erros) if "negocio_id" in body
                  else atual.get("negocio_id"))
    reaberta = reabrir and atual["status"] == "realizada" and v.get("status", "realizada") != "realizada"
    if atual["status"] == "realizada":
        # tarefa concluída: o histórico é preservado; só as observações (ou, pelo quadro, a etapa) mudam
        if {k for k in v if k not in ("observacoes", "status" if reaberta else "") and v[k] != atual[k]}:
            raise VisitaErro("Esta tarefa já foi realizada e não pode ser alterada nem substituída "
                             "(somente as observações).", status=409)
    if erros:
        raise VisitaErro("Corrija os campos destacados.", erros)
    novo = {k: v.get(k, atual[k]) for k in ("data", "hora", "vendedor", "observacoes", "status", "tipo")}
    # finalizar antes, no dia ou depois da data agendada: vale o momento REAL (servidor); data/hora agendadas ficam
    concluiu = atual["status"] != "realizada" and novo["status"] == "realizada"
    if concluiu:
        finalizada_em, dia = momento_finalizacao()
        realizada_em, finalizada_por = _data_realizacao(v, dia), usuario
    elif reaberta:
        realizada_em = finalizada_em = finalizada_por = None
    else:
        realizada_em, finalizada_em, finalizada_por = (atual["realizada_em"], atual.get("finalizada_em"),
                                                       atual.get("finalizada_por"))
    # tarefa automática ligada a um negócio também passa a ser do usuário: o sistema não a remarca nem a retira
    ajustada = bool(atual["ajustada"]) or (atual["origem"] == "automatica" and (
        any(novo[k] != atual[k] for k in ("data", "hora", "vendedor", "tipo"))
        or negocio_id != atual.get("negocio_id")))
    db.execute("UPDATE visitas SET data = %s, hora = %s, vendedor = %s, observacoes = %s, status = %s, tipo = %s, "
               "ajustada = %s, realizada_em = %s, finalizada_em = %s, finalizada_por = %s, negocio_id = %s, "
               "atualizado_em = %s WHERE id = %s",
               (novo["data"], novo["hora"], novo["vendedor"], novo["observacoes"], novo["status"], novo["tipo"],
                ajustada, realizada_em, finalizada_em, finalizada_por, negocio_id, now(), visita_id))
    if (concluiu or reaberta) and novo["tipo"] == TIPO_VISITA:
        _atualizar_ultima(db, atual["cliente_id"])


def sincronizar(db, cliente_ids=None) -> dict:
    """Gera as tarefas automáticas pela tabela região × curva × tipo × meses (todos os clientes ou os informados).

    Idempotente: nunca duplica (cliente × tipo × mês). Retira só tarefas automáticas futuras, agendadas e não
    ajustadas que deixaram de valer (curva, região ou regra mudou) e acerta a data delas se o dia útil mudou."""
    out = {"criadas": 0, "removidas": 0, "remarcadas": 0}
    cfg = load_config(db)
    idx = _indice_regras(cfg)
    ref = hoje()
    hoje_s = ref.isoformat()
    inicio = date(ref.year, ref.month, 1)
    competencias = [somar_meses(inicio, i) for i in range(int(cfg["horizonte_meses"]))]
    comp_ini = inicio.isoformat()[:7]

    filtro, params = "", []
    if cliente_ids is not None:
        ids = [int(i) for i in cliente_ids if i]
        if not ids:
            return out
        filtro, params = " WHERE id = ANY(%s)", [ids]
    clientes = db.execute("SELECT id, vendedor, regiao1 FROM clientes" + filtro, params).fetchall()
    if not clientes:
        return out
    ids = [c["id"] for c in clientes]
    curvas = curvas_atuais(db, ids)

    desejadas: dict[tuple, dict] = {}
    for c in clientes:
        curva = curvas.get(c["id"])
        for tipo, meses in idx.get((_chave_regiao(c["regiao1"]), curva), []) if curva else []:
            for m in competencias:
                if m.month in meses:
                    comp = m.isoformat()[:7]
                    desejadas[(c["id"], tipo, comp)] = {
                        "cliente_id": c["id"], "tipo": tipo, "competencia": comp, "curva": curva,
                        "regiao": c["regiao1"], "vendedor": c["vendedor"],
                        # mês em curso com o dia útil já passado: a tarefa nasce para hoje (não nasce atrasada)
                        "data": max(dia_util(m.year, m.month, int(cfg["dia_util"])).isoformat(), hoje_s)}

    existentes = db.execute(
        "SELECT id, cliente_id, tipo, competencia, origem, ajustada, status, data, curva, regiao FROM visitas "
        "WHERE cliente_id = ANY(%s) AND (competencia >= %s OR (origem = 'manual' AND data >= %s))",
        (ids, comp_ini, comp_ini + "-01")).fetchall()
    automaticas = {(r["cliente_id"], r["tipo"], r["competencia"]): r for r in existentes if r["origem"] == "automatica"}
    # qualquer tarefa lançada pelo usuário no mês (inclusive cancelada) vale pela do sistema daquele tipo e mês
    manuais = {(r["cliente_id"], r["tipo"], r["data"][:7]) for r in existentes if r["origem"] == "manual"}

    novas = [d for k, d in desejadas.items() if k not in automaticas and k not in manuais]
    remover, remarcar = [], []
    for k, r in automaticas.items():
        intocada = r["status"] == "agendada" and not r["ajustada"] and r["data"] >= hoje_s
        if not intocada:
            continue
        if k not in desejadas or k in manuais:     # regra não vale mais, ou o usuário lançou a sua no mês
            remover.append(r["id"])
        else:
            d = desejadas[k]
            nova_data = d["data"] if d["data"] != r["data"] and d["data"] >= hoje_s else r["data"]
            if (nova_data, d["curva"], d["regiao"]) != (r["data"], r["curva"], r["regiao"]):
                # continua valendo pela regra nova: acerta a data (dia útil) e a curva/região de referência
                remarcar.append({"id": r["id"], "data": nova_data, "curva": d["curva"], "regiao": d["regiao"],
                                 "remarcada": nova_data != r["data"]})
    stamp = now()
    if remover:
        db.execute("DELETE FROM visitas WHERE id = ANY(%s) AND origem = 'automatica' AND status = 'agendada' "
                   "AND NOT ajustada", (remover,))
    if remarcar:
        db.execute("UPDATE visitas v SET data = x.data, curva = x.curva, regiao = x.regiao, atualizado_em = %s "
                   "FROM jsonb_to_recordset(%s::jsonb) AS x(id bigint, data text, curva text, regiao text) "
                   "WHERE v.id = x.id", (stamp, json.dumps(remarcar, ensure_ascii=False)))
    if novas:
        cur = db.execute(
            "INSERT INTO visitas (cliente_id, data, hora, vendedor, observacoes, status, origem, tipo, competencia, "
            "curva, regiao, ajustada, criado_em, atualizado_em) "
            "SELECT x.cliente_id, x.data, NULL, x.vendedor, NULL, 'agendada', 'automatica', x.tipo, x.competencia, "
            "x.curva, x.regiao, false, %s, %s FROM jsonb_to_recordset(%s::jsonb) AS x(cliente_id bigint, data text, "
            "vendedor text, tipo text, competencia text, curva text, regiao text) "
            "ON CONFLICT DO NOTHING RETURNING id", (stamp, stamp, json.dumps(novas, ensure_ascii=False)))
        out["criadas"] = len(cur.fetchall())
    out["removidas"], out["remarcadas"] = len(remover), sum(1 for x in remarcar if x["remarcada"])
    return out


# --------------------------------------------------------------------------- alertas

def alertas(db, listas: bool = True) -> dict:
    """`listas=False` (página inicial): sem as listas de próximas/atrasadas, que o Início não mostra."""
    cfg = load_config(db)
    ref = hoje()
    hoje_s = ref.isoformat()
    ate = (ref + timedelta(days=int(cfg["dias_proximas"] or 7))).isoformat()

    def lista(where, params):
        return _serializar(db, db.execute(_SELECT + "WHERE " + where + " ORDER BY v.data, v.hora NULLS FIRST LIMIT %s",
                                          params + [LIMITE_ALERTAS]).fetchall())

    proximas = lista("v.status = 'agendada' AND v.data >= %s AND v.data <= %s", [hoje_s, ate]) if listas else []
    atrasadas = lista("v.status = 'agendada' AND v.data < %s", [hoje_s]) if listas else []
    tot = db.execute("SELECT COUNT(*) FILTER (WHERE data < %(h)s) AS atrasadas, "
                     "COUNT(*) FILTER (WHERE data >= %(h)s AND data <= %(a)s) AS proximas "
                     "FROM visitas WHERE status = 'agendada'", {"h": hoje_s, "a": ate}).fetchone()
    total_atrasadas, total_proximas = tot["atrasadas"], tot["proximas"]
    curvas = curvas_atuais(db)
    sem_visita = []
    if cfg["meses_sem_visita"]:
        limite = (somar_meses(date(ref.year, ref.month, 1), -int(cfg["meses_sem_visita"]))
                  .replace(day=min(ref.day, 28))).isoformat()
        sem_visita = [_cliente(r, curvas) for r in db.execute(
            "SELECT id, codigo, coalesce(nome_fantasia, razao_social) AS nome, vendedor, regiao1, "
            "ultima_visita_realizada FROM clientes WHERE ultima_visita_realizada < %s "
            "ORDER BY ultima_visita_realizada LIMIT %s", (limite, LIMITE_ALERTAS)).fetchall()]
    # A+ e A fora do intervalo: pela regra da região/curva (meses de visita presencial) e pela última visita realizada
    fora = []
    ids = [i for i, cl in curvas.items() if cl in ("A+", "A")]
    if ids:
        for r in db.execute("SELECT id, codigo, coalesce(nome_fantasia, razao_social) AS nome, vendedor, regiao1, "
                            "ultima_visita_realizada FROM clientes WHERE id = ANY(%s)", (ids,)).fetchall():
            esperado = _mes_esperado(regras_do_cliente(cfg, r["regiao1"], curvas[r["id"]]), ref)
            ultima = r["ultima_visita_realizada"]
            if esperado and (not ultima or ultima < esperado.isoformat()):
                fora.append({**_cliente(r, curvas), "mes_esperado": esperado.isoformat()[:7]})
        fora.sort(key=lambda x: (x["curva_atual"] != "A+", x["ultima_visita_realizada"] or "", x["nome"] or ""))
    return {"hoje": hoje_s, "dias_proximas": cfg["dias_proximas"], "meses_sem_visita": cfg["meses_sem_visita"],
            "proximas": proximas, "atrasadas": atrasadas, "total_proximas": total_proximas,
            "total_atrasadas": total_atrasadas,
            "sem_visita": sem_visita, "fora_intervalo": fora[:LIMITE_ALERTAS], "total_fora_intervalo": len(fora),
            "regras_configuradas": bool(cfg["regras"])}


def _cliente(r, curvas) -> dict:
    return {"cliente_id": r["id"], "codigo": r["codigo"], "nome": r["nome"], "vendedor": r["vendedor"],
            "regiao1": r["regiao1"], "ultima_visita_realizada": r["ultima_visita_realizada"],
            "curva_atual": curvas.get(r["id"])}


# --------------------------------------------------------------------------- excluir
def excluir(db, visita_id: int) -> int:
    """Exclui uma tarefa manual ainda pendente. Tarefas realizadas, canceladas ou não realizadas fazem parte do
    histórico e não são excluídas; a automática voltaria na próxima geração (para tirá-la da agenda: Cancelada).
    O evento no Google Agenda (se houver) é cancelado pela sincronização. Retorna o cliente da tarefa."""
    r = db.execute("SELECT cliente_id, status, origem FROM visitas WHERE id = %s", (visita_id,)).fetchone()
    if r is None:
        raise VisitaErro("Tarefa não encontrada.", status=404)
    if r["status"] != "agendada":
        raise VisitaErro("Tarefas realizadas, canceladas ou não realizadas fazem parte do histórico e não podem ser "
                         "excluídas.", status=409)
    if r["origem"] != "manual":
        raise VisitaErro("Tarefa automática (regra de frequência): para tirá-la da agenda, mude a etapa para "
                         "Cancelada.", status=409)
    db.execute("DELETE FROM visitas WHERE id = %s", (visita_id,))
    return r["cliente_id"]


# --------------------------------------------------------------------------- importar tarefas
# A planilha é lida no navegador (static/planilhas.js) e chega como linhas [número, [células]]. A primeira linha
# preenchida é o cabeçalho. Cliente pelo CPF/CNPJ ou pelo código; nada é gravado enquanto houver erro.
MAX_IMPORTACAO = 2000
_COLUNAS_IMPORTACAO = {
    "documento": {"cpfcnpj", "cnpjcpf", "cnpj", "cpf", "documento", "doc"},
    "codigo": {"codigo", "codigocliente", "codcliente", "clientecodigo", "cod"},
    "cliente": {"cliente"},
    "data": {"data", "prazo", "dataagendada", "datadatarefa", "dataatividade", "vencimento", "agendadapara"},
    "hora": {"hora", "horario", "horadatarefa"},
    "tipo": {"tipo", "atividade", "tipodeatividade", "tipodatarefa"},
    "vendedor": {"responsavel", "vendedor", "responsaveis"},
    "observacoes": {"observacoes", "observacao", "descricao", "obs", "detalhes"},
}
_TIPOS_TEXTO = {"presencial": "presencial", "visita": "presencial", "visitar": "presencial",
                "visitapresencial": "presencial", "whatsapp": "whatsapp", "zap": "whatsapp", "wpp": "whatsapp",
                "contatoporwhatsapp": "whatsapp", "homio": "homio", "acaohomio": "homio"}


def modelo_importacao_csv() -> str:
    return ("CPF/CNPJ;Código;Data;Hora;Tipo;Responsável;Observações\r\n"
            "12.345.678/0001-90;;20/01/2027;10:00;Visita presencial;Ana;Apresentar a renovação\r\n")


def _celula_texto(v) -> str:
    if isinstance(v, dict) and "$d" in v:
        return str(v["$d"])
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _data_planilha(v) -> str | None:
    if isinstance(v, dict) and "$d" in v:
        return str(v["$d"])[:10] if _data(str(v["$d"])[:10]) else None
    s = _celula_texto(v)
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$", s)
    if m:
        d, mth, y = m.groups()
        y = ("20" + y) if len(y) == 2 else y
        s = f"{y}-{int(mth):02d}-{int(d):02d}"
    return s[:10] if _data(s[:10]) else None


def _hora_planilha(v) -> str:
    if isinstance(v, dict) and "$d" in v:
        t = str(v["$d"])[11:16]
        return "" if t in ("", "00:00") else t
    if isinstance(v, (int, float)) and 0 <= v < 1:            # fração do dia (Excel)
        minutos = round(v * 1440)
        return f"{minutos // 60:02d}:{minutos % 60:02d}"
    s = _celula_texto(v)
    m = re.match(r"^(\d{1,2})[:hH](\d{2})", s)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else s


def importar(db, linhas, usuario: str | None = None, confirmar: bool = False) -> dict:
    from .importer import slug
    from .validation import _documento
    if not isinstance(linhas, list):
        raise VisitaErro("Planilha inválida.")
    linhas = [ln for ln in linhas if isinstance(ln, list) and len(ln) == 2 and isinstance(ln[1], list)
              and any(_celula_texto(c) for c in ln[1])]
    if not linhas:
        raise VisitaErro("A planilha está vazia.")
    cab, dados = linhas[0][1], linhas[1:]
    if len(dados) > MAX_IMPORTACAO:
        raise VisitaErro(f"Envie no máximo {MAX_IMPORTACAO} tarefas por vez (a planilha tem {len(dados)}).")
    col = {}
    for i, nome in enumerate(cab):
        s = slug(_celula_texto(nome))
        for campo, nomes in _COLUNAS_IMPORTACAO.items():
            if s in nomes and campo not in col:
                col[campo] = i
    faltam = []
    if not ({"documento", "codigo", "cliente"} & col.keys()):
        faltam.append("CPF/CNPJ ou Código do cliente")
    if "data" not in col:
        faltam.append("Data")
    if faltam:
        raise VisitaErro("Colunas obrigatórias não encontradas no cabeçalho: " + ", ".join(faltam) + ".")

    def cel(cells, campo):
        i = col.get(campo)
        return cells[i] if i is not None and i < len(cells) else None

    brutas, docs, codigos = [], set(), set()
    for n, cells in dados:
        doc = _celula_texto(cel(cells, "documento"))
        cod = _celula_texto(cel(cells, "codigo")) or _celula_texto(cel(cells, "cliente"))
        doc_c = _documento(doc)[0] if doc else ""
        if doc_c:
            docs.add(doc_c)
        if cod:
            codigos.add(cod.lower())
            if not doc_c and re.sub(r"\D", "", cod):
                docs.add(_documento(cod)[0])
        brutas.append((n, cells, doc, doc_c, cod))
    achados = db.execute("SELECT id, lower(codigo) AS codigo, cnpj, coalesce(nome_fantasia, razao_social) AS nome "
                         "FROM clientes WHERE cnpj = ANY(%s::text[]) OR lower(codigo) = ANY(%s::text[])",
                         (sorted(docs), sorted(codigos))).fetchall()
    por_doc = {r["cnpj"]: r for r in achados if r["cnpj"]}
    por_cod = {r["codigo"]: r for r in achados}

    erros, validas = [], []
    for n, cells, doc, doc_c, cod in brutas:
        cli = por_doc.get(doc_c) if doc_c else None
        if cli is None and cod:
            cli = por_cod.get(cod.lower()) or (por_doc.get(_documento(cod)[0]) if re.sub(r"\D", "", cod) else None)
        msgs = []
        if cli is None:
            msgs.append(f"cliente não encontrado ({doc or cod})" if doc or cod
                        else "informe o CPF/CNPJ ou o código do cliente")
        tipo_txt = slug(_celula_texto(cel(cells, "tipo")))
        tipo = _TIPOS_TEXTO.get(tipo_txt) if tipo_txt else TIPO_VISITA
        if tipo is None:
            msgs.append(f"tipo “{_celula_texto(cel(cells, 'tipo'))}” desconhecido (use Visita presencial, WhatsApp ou HOMIO)")
        data_txt = _data_planilha(cel(cells, "data"))
        hora = _hora_planilha(cel(cells, "hora")) if "hora" in col else _hora_planilha(cel(cells, "data"))
        v, e = _limpar({"data": data_txt, "hora": hora, "vendedor": _celula_texto(cel(cells, "vendedor")),
                        "observacoes": _celula_texto(cel(cells, "observacoes")), "tipo": tipo or TIPO_VISITA},
                       parcial=False)
        msgs += [f"{m[0].lower()}{m[1:]}" for m in e.values()]
        if msgs:
            erros.append({"linha": n, "mensagem": "; ".join(msgs)})
        else:
            validas.append({"linha": n, "cliente_id": cli["id"], "cliente_nome": cli["nome"], **v})

    # repetidas: mesma tarefa (cliente, data, horário e tipo) já cadastrada ou duas vezes na planilha
    existentes = set()
    if validas:
        existentes = {(r["cliente_id"], r["data"], r["hora"] or "", r["tipo"]) for r in db.execute(
            "SELECT v.cliente_id, v.data, v.hora, v.tipo FROM visitas v JOIN jsonb_to_recordset(%s::jsonb) "
            "AS x(cliente_id bigint, data text) ON x.cliente_id = v.cliente_id AND x.data = v.data",
            (json.dumps([{"cliente_id": t["cliente_id"], "data": t["data"]} for t in validas]),)).fetchall()}
    novas, repetidas, vistas = [], [], set()
    for t in validas:
        chave = (t["cliente_id"], t["data"], t["hora"] or "", t["tipo"])
        (repetidas if chave in existentes or chave in vistas else novas).append(t)
        vistas.add(chave)

    resumo = {"linhas": len(brutas), "validas": len(novas), "repetidas": [t["linha"] for t in repetidas],
              "erros": erros[:300], "total_erros": len(erros), "previa": novas[:8], "criadas": 0}
    if not confirmar:
        return resumo
    if erros:
        raise VisitaErro("Corrija as linhas com erro na planilha antes de importar.")
    if novas:
        stamp = now()
        db.execute(
            "INSERT INTO visitas (cliente_id, data, hora, vendedor, observacoes, status, origem, tipo, criado_por, "
            "criado_em, atualizado_em) SELECT cliente_id, data, hora, vendedor, observacoes, 'agendada', 'manual', tipo, "
            "%s, %s, %s FROM jsonb_to_recordset(%s::jsonb) AS x(cliente_id bigint, data text, hora text, "
            "vendedor text, observacoes text, tipo text)",
            (usuario, stamp, stamp, json.dumps([{k: t[k] for k in ("cliente_id", "data", "hora", "vendedor",
                                                                    "observacoes", "tipo")} for t in novas])))
        sincronizar(db, sorted({t["cliente_id"] for t in novas}))   # tarefa manual no mês substitui a automática
    resumo["criadas"] = len(novas)
    return resumo
