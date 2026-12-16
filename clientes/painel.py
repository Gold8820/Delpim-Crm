"""Painel inicial e relatórios gerenciais (somente leitura).

Tudo é calculado no banco a partir das tabelas que já existem (clientes, pagamentos_mensais, visitas, importacoes):
nenhuma tabela ou campo novo. A curva usada é a mesma da lista de clientes e da agenda (classificação no mês de
referência); os filtros dos relatórios são os mesmos da lista de clientes (`repository._where`), então um número do
relatório e a lista aberta a partir dele mostram os mesmos clientes.
"""
from __future__ import annotations

from datetime import timedelta

from . import repository as repo, visitas
from .classification import LABELS

CURVAS = list(LABELS)                     # A+, A, B, C
LIMITE_LISTA = 8
LIMITE_RELATORIO = 50


def _somar_meses(ym: str, n: int) -> str:
    a, m = int(ym[:4]), int(ym[5:7]) - 1 + n
    return f"{a + m // 12:04d}-{m % 12 + 1:02d}"


# --------------------------------------------------------------------------- painel inicial

def painel(db) -> dict:
    ref = visitas.hoje()
    hoje = ref.isoformat()
    mes = repo.latest_month(db)
    total, contratos = db.execute("SELECT (SELECT COUNT(*) FROM clientes) AS clientes, (SELECT COUNT(*) FROM contratos) AS contratos").fetchone()
    por_curva = {c: 0 for c in CURVAS}
    if mes:
        for r in db.execute("SELECT classificacao, COUNT(*) FROM pagamentos_mensais WHERE mes_referencia = %s "
                            "GROUP BY 1", (mes,)).fetchall():
            por_curva[r[0]] = r[1]
    # cada coluna com nome próprio: as linhas vêm como dicionário (nomes repetidos se sobreporiam)
    cont = db.execute(
        "SELECT COUNT(*) FILTER (WHERE status = 'agendada' AND data = %(h)s AND tipo = 'presencial') AS visitas_hoje,"
        "       COUNT(*) FILTER (WHERE status = 'agendada' AND data = %(h)s) AS tarefas_hoje,"
        "       COUNT(*) FILTER (WHERE status = 'agendada' AND data >= %(h)s) AS pendentes,"
        "       COUNT(*) FILTER (WHERE status = 'agendada' AND data < %(h)s AND tipo = 'presencial') AS visitas_atrasadas,"
        "       COUNT(*) FILTER (WHERE status = 'agendada' AND data < %(h)s) AS tarefas_atrasadas "
        "FROM visitas", {"h": hoje}).fetchone()
    hoje_lista = visitas.listar(db, de=hoje, ate=hoje, status="agendada", limite=LIMITE_LISTA)
    alertas = visitas.alertas(db, listas=False)      # o Início usa só os clientes fora do intervalo e totais
    return {
        "hoje": hoje, "mes": mes, "total_clientes": total, "total_contratos": contratos,
        "por_curva": por_curva, "sem_valor": max(0, total - sum(por_curva.values())),
        "visitas_hoje": cont["visitas_hoje"], "tarefas_hoje": cont["tarefas_hoje"], "tarefas_pendentes": cont["pendentes"],
        "visitas_atrasadas": cont["visitas_atrasadas"], "tarefas_atrasadas": cont["tarefas_atrasadas"],
        "agenda_hoje": hoje_lista,
        "sem_acompanhamento": alertas["fora_intervalo"][:LIMITE_LISTA],
        "total_sem_acompanhamento": alertas["total_fora_intervalo"],
        "regras_configuradas": alertas["regras_configuradas"],
        "atividades": atividades(db),
    }


def atividades(db, limite: int = 10) -> list[dict]:
    """Movimentos recentes registrados no sistema: tarefas concluídas/canceladas, tarefas cadastradas à mão e
    importações. As tarefas geradas automaticamente não entram (seriam centenas de linhas iguais)."""
    itens = []
    for r in db.execute(
            "SELECT v.id, v.cliente_id, v.tipo, v.status, v.data, v.realizada_em, v.vendedor, v.origem, v.atualizado_em,"
            " c.codigo, coalesce(c.nome_fantasia, c.razao_social) AS cliente_nome "
            "FROM visitas v JOIN clientes c ON c.id = v.cliente_id "
            "WHERE v.status <> 'agendada' OR v.origem = 'manual' ORDER BY v.atualizado_em DESC, v.id DESC LIMIT %s",
            (limite,)).fetchall():
        itens.append({"tipo": "visita", "quando": r["atualizado_em"], "visita_id": r["id"], "cliente_id": r["cliente_id"],
                      "cliente_nome": r["cliente_nome"], "codigo": r["codigo"], "tarefa": r["tipo"],
                      "status": r["status"], "data": r["data"], "realizada_em": r["realizada_em"],
                      "vendedor": r["vendedor"], "origem": r["origem"]})
    for r in db.execute("SELECT id, arquivo, arquivo_contratos, realizada_em, clientes_criados, clientes_atualizados, "
                        "contratos_gravados, linhas_rejeitadas FROM importacoes ORDER BY realizada_em DESC LIMIT 3"
                        ).fetchall():
        itens.append({"tipo": "importacao", "quando": r["realizada_em"], "arquivo": r["arquivo"],
                      "arquivo_contratos": r["arquivo_contratos"], "clientes_criados": r["clientes_criados"],
                      "clientes_atualizados": r["clientes_atualizados"], "contratos_gravados": r["contratos_gravados"],
                      "linhas_rejeitadas": r["linhas_rejeitadas"]})
    itens.sort(key=lambda x: x["quando"] or "", reverse=True)
    return itens[:limite]


# --------------------------------------------------------------------------- relatórios

def relatorios(db, *, dias_sem_visita: int = 90, **filtros) -> dict:
    """Relatórios da carteira filtrada (mesmos filtros da lista de clientes: mês, vendedor, regiões, tipo...)."""
    mes, base, params = repo._where(db, **filtros)
    ref = visitas.hoje()
    hoje = ref.isoformat()
    dias_sem_visita = max(1, min(int(dias_sem_visita or 90), 3650))
    limite_visita = (ref - timedelta(days=dias_sem_visita)).isoformat()
    params = {**params, "hoje": hoje, "limite_visita": limite_visita}

    # curva (no mês escolhido) + valor
    curva = {c: {"clientes": 0, "valor_centavos": 0} for c in CURVAS + ["sem"]}
    for r in db.execute(f"SELECT coalesce(p.classificacao, 'sem') AS cl, COUNT(*) AS n, "
                        f"coalesce(SUM(p.valor_centavos), 0) AS v {base} GROUP BY 1", params).fetchall():
        curva[r["cl"]] = {"clientes": r["n"], "valor_centavos": int(r["v"])}

    def agrupado(campo: str) -> list[dict]:
        linhas = db.execute(
            f"SELECT c.{campo} AS chave, COUNT(*) AS clientes, coalesce(SUM(p.valor_centavos), 0) AS valor, "
            + ", ".join(f"COUNT(*) FILTER (WHERE p.classificacao = '{c}') AS \"{c}\"" for c in CURVAS)
            + f", COUNT(*) FILTER (WHERE p.classificacao IS NULL) AS sem {base} GROUP BY 1 ORDER BY 2 DESC, 1",
            params).fetchall()
        return [{"chave": r["chave"], "clientes": r["clientes"], "valor_centavos": int(r["valor"]),
                 "curvas": {c: r[c] for c in CURVAS}, "sem_valor": r["sem"]} for r in linhas]

    # visitas por vendedor: das visitas dos clientes filtrados, pelo responsável da tarefa
    vis_vend = {}
    for r in db.execute(
            "SELECT coalesce(v.vendedor, '') AS vend,"
            " COUNT(*) FILTER (WHERE v.status = 'realizada' AND left(v.realizada_em, 7) = %(mes)s) AS realizadas,"
            " COUNT(*) FILTER (WHERE v.status = 'realizada' AND v.tipo = 'presencial' "
            "                  AND left(v.realizada_em, 7) = %(mes)s) AS presenciais,"
            " COUNT(*) FILTER (WHERE v.status = 'agendada' AND left(v.data, 7) = %(mes)s) AS pendentes,"
            " COUNT(*) FILTER (WHERE v.status = 'agendada' AND v.data < %(hoje)s) AS atrasadas "
            f"FROM visitas v WHERE v.cliente_id IN (SELECT c.id {base}) GROUP BY 1", params).fetchall():
        vis_vend[r["vend"]] = {k: r[k] for k in ("realizadas", "presenciais", "pendentes", "atrasadas")}
    vendedores = agrupado("vendedor")
    zero = {"realizadas": 0, "presenciais": 0, "pendentes": 0, "atrasadas": 0}
    for v in vendedores:
        v["visitas"] = vis_vend.pop(v["chave"] or "", zero)
    for nome, vis in vis_vend.items():          # responsável de tarefa que não é vendedor de nenhum cliente filtrado
        if any(vis.values()):
            vendedores.append({"chave": nome or None, "clientes": 0, "valor_centavos": 0,
                               "curvas": {c: 0 for c in CURVAS}, "sem_valor": 0, "visitas": vis})

    # visitas realizadas e pendentes: 6 meses até o mês escolhido (ou até o mês atual, se os valores estão atrasados)
    fim_visitas = max(mes or "", ref.isoformat()[:7])
    meses = [_somar_meses(fim_visitas, -i) for i in range(5, -1, -1)]
    vis_mes = {m: {"realizadas": 0, "presenciais": 0, "pendentes": 0, "nao_realizadas": 0} for m in meses}
    for r in db.execute(
            "SELECT m AS mes,"
            " COUNT(*) FILTER (WHERE v.status = 'realizada' AND left(v.realizada_em, 7) = m) AS realizadas,"
            " COUNT(*) FILTER (WHERE v.status = 'realizada' AND v.tipo = 'presencial' AND left(v.realizada_em, 7) = m)"
            "   AS presenciais,"
            " COUNT(*) FILTER (WHERE v.status = 'agendada' AND left(v.data, 7) = m) AS pendentes,"
            " COUNT(*) FILTER (WHERE v.status IN ('cancelada', 'nao_realizada') AND left(v.data, 7) = m) AS nao_realizadas "
            "FROM unnest(%(meses)s::text[]) AS m CROSS JOIN visitas v "
            f"WHERE v.cliente_id IN (SELECT c.id {base}) "
            "AND (left(v.data, 7) = ANY(%(meses)s::text[]) OR left(v.realizada_em, 7) = ANY(%(meses)s::text[])) "
            "GROUP BY m", {**params, "meses": meses}).fetchall():
        vis_mes[r["mes"]] = {k: r[k] for k in ("realizadas", "presenciais", "pendentes", "nao_realizadas")}

    # sem acompanhamento: nenhuma visita presencial realizada no período (ou nunca)
    sem_where = f"{base} AND (c.ultima_visita_realizada IS NULL OR c.ultima_visita_realizada < %(limite_visita)s)"
    sem_curva = {r["cl"]: r["n"] for r in db.execute(
        f"SELECT coalesce(p.classificacao, 'sem') AS cl, COUNT(*) AS n {sem_where} GROUP BY 1", params).fetchall()}
    sem_lista = [{"id": r["id"], "codigo": r["codigo"], "nome": r["nome"], "vendedor": r["vendedor"],
                  "regiao1": r["regiao1"], "curva": r["classificacao"], "valor_centavos": r["valor_centavos"],
                  "ultima_visita_realizada": r["ultima_visita_realizada"]} for r in db.execute(
        f"SELECT c.id, c.codigo, coalesce(c.nome_fantasia, c.razao_social) AS nome, c.vendedor, c.regiao1, "
        f"p.classificacao, p.valor_centavos, c.ultima_visita_realizada {sem_where} "
        "ORDER BY p.valor_centavos DESC NULLS LAST, c.ultima_visita_realizada NULLS FIRST, c.id LIMIT %(lim)s",
        {**params, "lim": LIMITE_RELATORIO}).fetchall()]

    # evolução comercial: 12 meses até o mês escolhido, para os mesmos clientes (filtros sem o mês)
    ini = _somar_meses(mes, -11) if mes else None
    evolucao = []
    if mes:
        filtro_ids = f"SELECT c.id {base}"
        # os filtros de classificação valem para o mês escolhido; a evolução mostra todos os meses desses clientes
        for r in db.execute(
                "SELECT pm.mes_referencia AS mes, COUNT(*) AS clientes, SUM(pm.valor_centavos) AS valor, "
                + ", ".join(f"COUNT(*) FILTER (WHERE pm.classificacao = '{c}') AS \"{c}\"" for c in CURVAS)
                + " FROM pagamentos_mensais pm WHERE pm.mes_referencia BETWEEN %(ini)s AND %(mes)s "
                f"AND pm.cliente_id IN ({filtro_ids}) GROUP BY 1 ORDER BY 1", {**params, "ini": ini}).fetchall():
            evolucao.append({"mes": r["mes"], "clientes": r["clientes"], "valor_centavos": int(r["valor"] or 0),
                             "curvas": {c: r[c] for c in CURVAS}})

    total = sum(v["clientes"] for v in curva.values())
    return {"mes": mes, "hoje": hoje, "total_clientes": total, "dias_sem_visita": dias_sem_visita,
            "por_curva": curva, "por_regiao1": agrupado("regiao1"), "por_regiao2": agrupado("regiao2"),
            "por_vendedor": vendedores, "visitas_por_mes": [{"mes": m, **vis_mes[m]} for m in meses],
            "sem_acompanhamento": {"por_curva": {c: sem_curva.get(c, 0) for c in CURVAS + ["sem"]},
                                   "total": sum(sem_curva.values()), "clientes": sem_lista},
            "evolucao": evolucao}
