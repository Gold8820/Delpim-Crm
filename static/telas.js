/* ==========================================================================
   Início (painel), perfil completo do cliente e Relatórios.
   Cada tela busca só os próprios dados, quando é aberta (uma requisição), com o cache de app.js: tela já vista
   aparece na hora e é conferida em seguida; qualquer gravação apaga o cache. Nada é guardado no navegador.
   Usa os utilitários globais de app.js ($, $$, api, esc, toast, badge, brl, carregarSecao, state) e as peças da
   agenda expostas por calendario.js (window.agenda).
   ========================================================================== */
(() => {
  const CURVAS = ["A+", "A", "B", "C"];
  const n = (v) => (v || 0).toLocaleString("pt-BR");
  const pct = (v, t) => (t ? Math.round((v / t) * 1000) / 10 : 0);
  const dataBR = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "—");
  const quandoBR = (s) => (s ? `${dataBR(s.slice(0, 10))}${s.length > 10 ? ` ${s.slice(11, 16)}` : ""}` : "");
  const curva = (c) => (c ? badge(c) : `<span class="badge cls-none">Sem valor</span>`);
  const erroBox = (msg, attr) => `<div class="notice erro">${esc(msg)} <button type="button" class="btn btn-sm" ${attr}>Tentar de novo</button></div>`;
  // barra de proporção (uma cor só; o número fica sempre escrito ao lado e no título)
  const barra = (v, max, titulo = "") => `<span class="rbar" title="${esc(titulo)}"><i style="width:${max ? Math.max(1.5, (v / max) * 100) : 0}%"></i></span>`;
  const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null)).toString();

  /* ======================================================================== INÍCIO */
  let painelAtual = null;

  async function abrirInicio() {
    const box = $("#home-tela");
    if (!box.dataset.ligado) { box.dataset.ligado = "1"; box.addEventListener("click", onInicio); }
    try {
      await carregarSecao("/api/painel", (d) => { painelAtual = d; desenharInicio(d); },
        { fresco: 30000, box, chave: "painel" });
    } catch (err) {
      if (!painelAtual) box.innerHTML = erroBox(`Não foi possível carregar o painel: ${err.message}`, "data-home-tentar");
    }
  }

  function desenharInicio(d) {
    const ag = window.agenda;
    $("#home-sub").textContent = `Hoje, ${dataBR(d.hoje)}${d.mes ? ` · curva pelos valores de ${monthLabel(d.mes)}` : ""}`;
    const kpi = (rotulo, valor, href, cls = "", dica = "") => `<a class="kpi ${cls}" href="${href}" title="${esc(dica || rotulo)}">
      <span class="kpi-label">${esc(rotulo)}</span><b>${n(valor)}</b></a>`;
    const totalCurva = d.total_clientes || 0;
    const linhaCurva = (c, valor) => `<a class="curva-linha" href="#clientes?${qs({ classificacao: c, mes: d.mes })}" title="Ver os clientes">
      <span class="curva-rot">${c === "none" ? curva(null) : badge(c)}</span>
      ${barra(valor, totalCurva, `${n(valor)} de ${n(totalCurva)} clientes`)}
      <b>${n(valor)}</b><span class="muted">${pct(valor, totalCurva).toLocaleString("pt-BR")}%</span></a>`;

    const agenda = d.agenda_hoje.length ? `<ul class="lista-simples">${d.agenda_hoje.map((v) => `<li>
        ${ag.tipoTag(v)}<div class="ls-info"><a href="#cliente/${v.cliente_id}"><b>${esc(v.cliente_nome)}</b></a>
          <span class="muted">${esc(v.tipo_rotulo || ag.rotuloTipo(v.tipo))}${v.hora ? ` · ${esc(v.hora)}` : ""} · ${esc(v.vendedor || "sem responsável")}</span></div>
        <button type="button" class="btn btn-sm" data-finalizar="${v.id}">Finalizar</button></li>`).join("")}</ul>
        ${d.tarefas_hoje > d.agenda_hoje.length ? `<a class="link-mais" href="#tarefas?periodo=hoje">Ver as ${n(d.tarefas_hoje)} tarefas de hoje</a>` : ""}`
      : `<p class="muted vazio">Nenhuma tarefa pendente para hoje.</p>`;

    const sem = !d.regras_configuradas ? `<p class="muted vazio">Configure as regras de frequência em Configurações.</p>`
      : d.sem_acompanhamento.length ? `<ul class="lista-simples">${d.sem_acompanhamento.map((c) => `<li>
          ${badge(c.curva_atual)}<div class="ls-info"><a href="#cliente/${c.cliente_id}"><b>${esc(c.nome)}</b></a>
            <span class="muted">${c.ultima_visita_realizada ? `última visita ${dataBR(c.ultima_visita_realizada)}` : "nunca visitado"} · prevista em ${esc(ag.mesBR(c.mes_esperado))}${c.vendedor ? ` · ${esc(c.vendedor)}` : ""}</span></div>
          <button type="button" class="btn btn-sm" data-agendar="${c.cliente_id}" data-nome="${esc(c.nome)}" data-codigo="${esc(c.codigo)}" data-vendedor="${esc(c.vendedor || "")}">Agendar</button></li>`).join("")}</ul>
          ${d.total_sem_acompanhamento > d.sem_acompanhamento.length ? `<a class="link-mais" href="#relatorios">Ver todos (${n(d.total_sem_acompanhamento)}) em Relatórios</a>` : ""}`
        : `<p class="muted vazio">Todos os clientes A+ e A estão com a visita em dia.</p>`;

    const atividades = d.atividades.length ? `<ul class="lista-simples atividades">${d.atividades.map((a) => a.tipo === "importacao"
      ? `<li><span class="at-ico" aria-hidden="true">⇪</span><div class="ls-info"><b>Importação</b>
          <span class="muted">${esc(a.arquivo)}${a.arquivo_contratos ? ` + ${esc(a.arquivo_contratos)}` : ""} · ${n(a.clientes_criados)} novo(s), ${n(a.clientes_atualizados)} atualizado(s), ${n(a.contratos_gravados)} contrato(s)</span></div>
          <span class="muted at-quando">${esc(quandoBR(a.quando))}</span></li>`
      : `<li>${window.agenda.tipoTag({ tipo: a.tarefa })}<div class="ls-info"><a href="#cliente/${a.cliente_id}"><b>${esc(a.cliente_nome)}</b></a>
          <span class="muted">${esc(ag.rotuloTipo(a.tarefa))} · ${a.status === "realizada" ? `realizada em ${dataBR(a.realizada_em)}`
            : a.status === "agendada" ? `agendada para ${dataBR(a.data)}` : esc((ag.STATUS[a.status] || a.status).toLowerCase())}${a.vendedor ? ` · ${esc(a.vendedor)}` : ""}</span></div>
          <span class="muted at-quando">${esc(quandoBR(a.quando))}</span></li>`).join("")}</ul>`
      : `<p class="muted vazio">Nenhuma atividade registrada ainda.</p>`;

    $("#home-tela").innerHTML = `
      <section class="kpis kpis-inicio" aria-label="Indicadores">
        ${kpi("Contratos na carteira", d.total_contratos, "#clientes?contrato=sim", "", "Contratos cadastrados (cada contrato conta uma vez, mesmo com vários por cliente). Abre os clientes com contrato.")}
        ${kpi("Visitas hoje", d.visitas_hoje, "#tarefas?periodo=hoje&tipo=presencial", "", "Visitas presenciais agendadas para hoje")}
        ${kpi("Tarefas pendentes", d.tarefas_pendentes, "#tarefas?periodo=todas", "", "Tarefas agendadas de hoje em diante (todos os tipos)")}
        ${kpi("Visitas atrasadas", d.visitas_atrasadas, "#tarefas?periodo=atrasadas&tipo=presencial", d.visitas_atrasadas ? "alert" : "", "Visitas presenciais agendadas com data passada")}
        ${kpi("A+ e A sem acompanhamento", d.total_sem_acompanhamento, "#relatorios", d.total_sem_acompanhamento ? "warn" : "", "Visita presencial prevista pela tabela de frequência e não realizada")}
      </section>
      <div class="painel-grade">
        <section class="bloco"><header class="bloco-cab"><h2>Clientes por curva</h2><a class="link-mais" href="#relatorios">Relatórios</a></header>
          <div class="curvas">${CURVAS.map((c) => linhaCurva(c, d.por_curva[c])).join("")}${linhaCurva("none", d.sem_valor)}</div></section>
        <section class="bloco"><header class="bloco-cab"><h2>Agenda de hoje</h2><a class="link-mais" href="#calendario">Calendário</a></header>${agenda}</section>
        <section class="bloco"><header class="bloco-cab"><h2>Clientes importantes sem acompanhamento</h2></header>${sem}</section>
        <section class="bloco"><header class="bloco-cab"><h2>Atividades recentes</h2></header>${atividades}</section>
      </div>`;
  }

  function onInicio(e) {
    if (e.target.closest("[data-home-tentar]")) { abrirInicio(); return; }
    const fin = e.target.closest("[data-finalizar]");
    if (fin) { window.agenda.finalizar(fin, painelAtual ? painelAtual.agenda_hoje : [], abrirInicio); return; }
    const ag = e.target.closest("[data-agendar]");
    if (ag) {
      window.agenda.abrirVisita({ cliente: { id: +ag.dataset.agendar, nome: ag.dataset.nome, codigo: ag.dataset.codigo, vendedor: ag.dataset.vendedor } });
    }
  }

  /* ======================================================================== PERFIL DO CLIENTE */
  let perfilAtual = null;

  async function abrirPerfilCliente(id) {
    const box = $("#perfil-tela");
    if (!box.dataset.ligado) { box.dataset.ligado = "1"; box.addEventListener("click", onPerfil); }
    if (!id) { location.hash = "#clientes"; return; }
    if (!perfilAtual || perfilAtual.id !== id) box.innerHTML = `<p class="muted vazio">Carregando cliente…</p>`;
    const url = `/api/clientes/${id}`;
    try {
      await carregarSecao(url, (c) => { if (lerHash().arg == id) { perfilAtual = c; desenharPerfil(c); } },
        { fresco: 15000, box, chave: "perfil" });
    } catch (err) {
      box.innerHTML = err.status === 404
        ? `<div class="notice erro">Cliente não encontrado (pode ter sido excluído). <a href="#clientes">Voltar para a lista</a></div>`
        : erroBox(`Não foi possível carregar o cliente: ${err.message}`, "data-perfil-tentar");
    }
  }

  const campo = (rotulo, valor) => `<div class="dl-item"><dt>${esc(rotulo)}</dt><dd>${valor ? esc(valor) : `<span class="muted">—</span>`}</dd></div>`;

  function desenharPerfil(c) {
    const ag = window.agenda;
    const v = c.visitas || { historico: [], regras: [] };
    const pag = c.pagamentos || [];
    const ultimoPag = pag[0];
    const agendadas = v.historico.filter((x) => x.status === "agendada").sort((a, b) => (a.data + (a.hora || "")).localeCompare(b.data + (b.hora || "")));
    const historico = v.historico.filter((x) => x.status !== "agendada");
    const endereco = [c.endereco, c.numero, c.complemento].filter(Boolean).join(", ");
    const local = [c.bairro, c.cidade && c.estado ? `${c.cidade}/${c.estado}` : c.cidade || c.estado].filter(Boolean).join(" · ");
    document.title = c.nome;

    const linhaTarefa = (x, acoes) => `<tr><td>${esc(dataBR(x.data))}${x.hora ? ` ${esc(x.hora)}` : ""}</td>
      <td>${ag.tipoTag(x)} ${esc(x.tipo_rotulo || ag.rotuloTipo(x.tipo))}</td><td>${esc(x.vendedor || "—")}</td>
      <td>${ag.statusPill(x)}${x.realizada_em ? ` <span class="muted">${dataBR(x.realizada_em)}</span>` : ""}</td>
      <td class="obs">${esc(x.observacoes || "")}</td>
      <td class="col-acoes">${acoes && x.status === "agendada" ? `<button type="button" class="btn btn-sm" data-finalizar="${x.id}">Finalizar</button> ` : ""}<button type="button" class="btn btn-sm" data-editar-visita="${x.id}">${x.status === "realizada" ? "Ver" : "Editar"}</button></td></tr>`;
    const tabTarefas = (itens, acoes, vazio) => itens.length
      ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Data</th><th>Tipo</th><th>Responsável</th><th>Situação</th><th>Observações</th><th></th></tr></thead>
        <tbody>${itens.map((x) => linhaTarefa(x, acoes)).join("")}</tbody></table></div>` : `<p class="muted vazio">${vazio}</p>`;

    const contratos = (c.contratos || []).length
      ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Número</th><th>Produto</th><th>Situação</th><th>Início</th><th>Fim</th><th class="num">Último valor</th></tr></thead><tbody>
        ${c.contratos.map((k) => `<tr><td><b>${esc(k.numero)}</b></td><td>${esc(k.produto || "—")}</td><td>${esc(k.situacao || "—")}</td>
          <td>${esc(dataBR(k.data_inicio))}</td><td>${esc(dataBR(k.data_fim))}</td>
          <td class="num">${k.ultimo_valor_centavos != null ? `${brl(k.ultimo_valor_centavos)} <span class="muted">${esc(monthLabel(k.ultimo_mes))}</span>` : "—"}</td></tr>`).join("")}</tbody></table></div>`
      : `<p class="muted vazio">Nenhum contrato vinculado a este cliente.</p>`;

    const valores = pag.length
      ? `<table class="tabela-compacta"><thead><tr><th>Mês</th><th class="num">Valor</th><th>Curva</th></tr></thead><tbody>
        ${pag.slice(0, 6).map((p) => `<tr><td>${esc(monthLabel(p.mes_referencia))}</td><td class="num">${brl(p.valor_centavos)}</td><td>${badge(p.classificacao)}</td></tr>`).join("")}</tbody></table>
        ${pag.length > 6 ? `<p class="help">Mais ${pag.length - 6} mês(es) em "Editar".</p>` : ""}`
      : `<p class="muted vazio">Nenhum valor mensal registrado.</p>`;

    const regras = v.regras.length
      ? `<ul class="regras-lista">${v.regras.map((r) => `<li><span class="vis-tipo tp-${esc(r.tipo)}">${esc(r.simbolo)}</span> ${esc(r.rotulo)}: <b>${esc(r.meses_rotulo)}</b></li>`).join("")}</ul>`
      : `<p class="muted">Sem regra de frequência para ${v.regiao1 ? esc(v.regiao1) : "a região"}${v.curva_atual ? ` / curva ${esc(v.curva_atual)}` : " (sem curva no mês)"}.</p>`;

    const resumo = (rotulo, valor, extra = "") => `<div class="kpi kpi-estatico"><span class="kpi-label">${esc(rotulo)}</span><b>${valor}</b>${extra ? `<small class="muted">${extra}</small>` : ""}</div>`;
    $("#perfil-tela").innerHTML = `
      <a class="voltar" href="#clientes">← Clientes</a>
      <header class="page-header perfil-cab">
        <div class="perfil-titulo">
          <h1>${esc(c.nome)} ${curva(v.curva_atual)}</h1>
          <p class="muted">Código ${esc(c.codigo)}${c.cnpj ? ` · ${esc(c.cnpj)}` : ""}${c.tipo_cadastro ? ` · ${esc(c.tipo_cadastro)}` : ""}
            ${c.regiao1 ? ` · ${esc(c.regiao1)}` : ""}${c.regiao2 ? ` / ${esc(c.regiao2)}` : ""}</p>
        </div>
        <div class="actions">
          <button type="button" class="btn" data-perfil="agendar">+ Agendar visita</button>
          <button type="button" class="btn btn-primary" data-perfil="editar">Editar</button>
          <button type="button" class="btn btn-perigo-sutil" data-perfil="excluir">Excluir</button>
        </div>
      </header>
      <section class="kpis" aria-label="Resumo do cliente">
        ${resumo("Valor no mês", ultimoPag ? brl(ultimoPag.valor_centavos) : "—", ultimoPag ? esc(monthLabel(ultimoPag.mes_referencia)) : "")}
        ${resumo("Contratos", n((c.contratos || []).length), esc(c.situacao_contratual || ""))}
        ${resumo("Última visita realizada", v.ultima_visita_realizada ? dataBR(v.ultima_visita_realizada) : "—", v.fora_do_intervalo ? `<span class="txt-alerta">visita prevista em ${esc(ag.mesBR(v.mes_esperado))}</span>` : "")}
        ${resumo("Próxima visita", v.proxima_visita ? dataBR(v.proxima_visita.data) : "—", v.proxima_tarefa && v.proxima_tarefa !== v.proxima_visita && (!v.proxima_visita || v.proxima_tarefa.id !== v.proxima_visita.id) ? `próxima tarefa: ${esc(ag.rotuloTipo(v.proxima_tarefa.tipo))} em ${dataBR(v.proxima_tarefa.data)}` : "")}
      </section>
      <div class="perfil-grade">
        <section class="bloco"><header class="bloco-cab"><h2>Dados cadastrais</h2></header><dl class="dl-grade">
          ${campo("Razão social", c.razao_social)}${campo("Nome fantasia", c.nome_fantasia)}${campo("CPF / CNPJ", c.cnpj)}
          ${campo("Telefone", c.telefone)}${campo("E-mail", c.email)}${campo("CEP", c.cep)}
          ${campo("Endereço", endereco)}${campo("Bairro / cidade", local)}</dl></section>
        <section class="bloco"><header class="bloco-cab"><h2>Informações comerciais</h2></header><dl class="dl-grade">
          ${campo("Vendedor", c.vendedor)}${campo("Ramo de atividade", c.segmento)}${campo("Tipo de cadastro", c.tipo_cadastro)}
          ${campo("Escritório de contabilidade", c.escritorio_contabil)}${campo("Região 1 (zona)", c.regiao1)}${campo("Região 2", c.regiao2)}</dl>
          <h3 class="sub">Valores mensais</h3>${valores}</section>
        <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Contratos</h2><span class="muted">${n((c.contratos || []).length)}</span></header>${contratos}</section>
        <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Oportunidades</h2><span class="muted" id="pf-ng-n"></span>
          <button type="button" class="btn btn-sm pf-ng-novo" data-perfil="negocio">+ Nova oportunidade</button></header>
          <div id="pf-ng-corpo"><p class="muted vazio">Carregando oportunidades…</p></div></section>
        <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Próximas visitas e tarefas</h2><span class="muted">${n(agendadas.length)}</span></header>
          ${tabTarefas(agendadas, true, "Nenhuma tarefa agendada.")}
          <h3 class="sub">Frequência pela tabela de curvas e regiões</h3>${regras}</section>
        <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Histórico de visitas</h2><span class="muted">${n(historico.length)}</span></header>
          ${tabTarefas(historico, false, "Nenhuma visita realizada ou encerrada ainda.")}</section>
        <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Observações</h2></header>
          ${c.observacoes ? `<p class="obs-texto">${esc(c.observacoes)}</p>` : `<p class="muted vazio">Sem observações. Use "Editar" para incluir.</p>`}</section>
      </div>`;
    negociosDoCliente(c.id);
  }

  /* Oportunidades (Negócios) do cliente: seção carregada à parte, sem atrasar o perfil. */
  async function negociosDoCliente(id) {
    const box = $("#pf-ng-corpo");
    if (!box) return;
    try {
      await carregarSecao(`/api/negocios?cliente_id=${id}`, (d) => {
        if (!perfilAtual || perfilAtual.id !== id || !$("#pf-ng-corpo")) return;
        const itens = d.colunas.flatMap((col) => col.negocios);
        $("#pf-ng-n").textContent = n(d.indicadores.total);
        $("#pf-ng-corpo").innerHTML = itens.length
          ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Oportunidade</th><th>Etapa</th><th class="num">Valor estimado</th><th>Previsão</th><th>Responsável</th></tr></thead><tbody>
            ${itens.map((x) => `<tr class="linha-clicavel" data-negocio="${x.id}" tabindex="0" title="Ver detalhes"><td><b>${esc(x.titulo)}</b>${x.contato ? ` <span class="muted">· ${esc(x.contato)}</span>` : ""}</td>
              <td><span class="kb-etapa"><i class="kb-cor cor-${esc(x.etapa_cor)}"></i>${esc(x.etapa_nome)}</span></td>
              <td class="num">${x.valor_centavos != null ? brl(x.valor_centavos) : "—"}</td>
              <td>${x.previsao_fechamento ? esc(dataBR(x.previsao_fechamento)) : "—"}${x.atrasado ? ` <span class="vis-status st-atrasada">vencida</span>` : ""}</td>
              <td>${esc(x.vendedor || "—")}</td></tr>`).join("")}</tbody></table></div>`
          : `<p class="muted vazio">Nenhuma oportunidade para este cliente.</p>`;
      }, { fresco: 15000, box, chave: "perfil-negocios" });
    } catch (err) {
      if ($("#pf-ng-corpo")) $("#pf-ng-corpo").innerHTML = `<p class="muted vazio">Não foi possível carregar as oportunidades: ${esc(err.message)}</p>`;
    }
  }
  document.addEventListener("negocio-salvo", () => {
    if (perfilAtual && !$("#view-profile").hidden) negociosDoCliente(perfilAtual.id);
  });

  function onPerfil(e) {
    const c = perfilAtual;
    if (e.target.closest("[data-perfil-tentar]")) { abrirPerfilCliente(+lerHash().arg); return; }
    if (!c) return;
    const recarregar = () => abrirPerfilCliente(c.id);
    const fin = e.target.closest("[data-finalizar]");
    if (fin) { window.agenda.finalizar(fin, c.visitas.historico, recarregar); return; }
    const ed = e.target.closest("[data-editar-visita]");
    if (ed) {
      const v = c.visitas.historico.find((x) => x.id === +ed.dataset.editarVisita);
      window.agenda.editarVisita(v.id, recarregar, v);
      return;
    }
    const ng = e.target.closest("[data-negocio]");
    if (ng) { window.negocios.editar(+ng.dataset.negocio); return; }
    const b = e.target.closest("[data-perfil]");
    if (!b) return;
    if (b.dataset.perfil === "negocio") window.negocios.novo({ cliente: { id: c.id, nome: c.nome, codigo: c.codigo }, vendedor: c.vendedor || "" });
    if (b.dataset.perfil === "editar") openClientForm(c.id);
    if (b.dataset.perfil === "excluir") askDelete(c.id, null, { nome: c.nome, codigo: c.codigo });
    if (b.dataset.perfil === "agendar") {
      window.agenda.abrirVisita({ cliente: { id: c.id, nome: c.nome, codigo: c.codigo, vendedor: c.vendedor }, aoSalvar: recarregar });
    }
  }

  /* ======================================================================== RELATÓRIOS */
  const rel = { mes: "", vendedor: "", regiao1: "", regiao2: "", tipo_cadastro: "", dias: "90", dados: null, url: "" };

  function abrirRelatorios() {
    const box = $("#rel-tela");
    if (!$("#rel-filtros")) {
      box.innerHTML = `<div class="barra-filtros" id="rel-filtros"></div><div id="rel-corpo"></div>`;
      box.addEventListener("change", onFiltroRel);
      box.addEventListener("click", (e) => { if (e.target.closest("[data-rel-tentar]")) carregarRelatorios(); });
    }
    desenharFiltrosRel();
    carregarRelatorios();
  }

  function desenharFiltrosRel() {
    const m = state.meta || { meses: [], perfil: { opcoes: {} } };
    const op = (m.perfil && m.perfil.opcoes) || {};
    const sel = (id, rotulo, valores, atual, todos = "Todos") => `<label class="filter filter-inline"><span>${rotulo}</span><select id="${id}">
      <option value="">${todos}</option>${valores.map((v) => {
        const [val, txt] = Array.isArray(v) ? v : [v, v];
        return `<option value="${esc(val)}"${String(val) === String(atual) ? " selected" : ""}>${esc(txt)}</option>`;
      }).join("")}</select></label>`;
    $("#rel-filtros").innerHTML =
      sel("rel-mes", "Mês", m.meses.map((x) => [x, monthLabel(x)]), rel.mes, "Mais recente")
      + sel("rel-vendedor", "Vendedor", op.vendedor || [], rel.vendedor)
      + sel("rel-regiao1", "Região 1", op.regiao1 || [], rel.regiao1, "Todas")
      + sel("rel-regiao2", "Região 2", op.regiao2 || [], rel.regiao2, "Todas")
      + sel("rel-tipo_cadastro", "Tipo", op.tipo_cadastro || [], rel.tipo_cadastro)
      + sel("rel-dias", "Sem visita há", [["30", "30 dias"], ["60", "60 dias"], ["90", "90 dias"], ["180", "180 dias"], ["365", "1 ano"]], rel.dias, "90 dias");
  }

  function onFiltroRel(e) {
    const k = (e.target.id || "").replace("rel-", "");
    if (!(k in rel)) return;
    rel[k] = e.target.value || (k === "dias" ? "90" : "");
    carregarRelatorios();
  }

  const filtrosRel = () => ({ mes: rel.mes, vendedor: rel.vendedor, regiao1: rel.regiao1, regiao2: rel.regiao2, tipo_cadastro: rel.tipo_cadastro });

  async function carregarRelatorios() {
    const url = `/api/relatorios?${qs({ ...filtrosRel(), dias: rel.dias })}`;
    rel.url = url;
    const corpo = $("#rel-corpo");
    try {
      await carregarSecao(url, (d) => { if (rel.url === url) { rel.dados = d; desenharRelatorios(d); } },
        { fresco: 30000, box: corpo, chave: "relatorios" });
    } catch (err) {
      if (rel.url === url) corpo.innerHTML = erroBox(`Não foi possível carregar os relatórios: ${err.message}`, "data-rel-tentar");
    }
  }

  function desenharRelatorios(d) {
    const f = filtrosRel();
    const lista = (extra) => `#clientes?${qs({ ...f, mes: d.mes, ...extra })}`;
    const total = d.total_clientes;
    const ativos = Object.entries(f).filter(([k, v]) => v && k !== "mes").length;
    $("#rel-sub").textContent = `${n(total)} cliente(s)${ativos ? " nos filtros" : " cadastrado(s)"} · valores de ${d.mes ? monthLabel(d.mes) : "—"}`;

    // curva
    const cv = d.por_curva;
    const maxCurva = Math.max(...[...CURVAS, "sem"].map((c) => cv[c].clientes), 1);
    const somaValor = CURVAS.reduce((s, c) => s + cv[c].valor_centavos, 0);
    const tCurva = `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Curva</th><th class="num">Clientes</th><th class="col-barra"></th><th class="num">%</th><th class="num">Valor no mês</th><th class="num">% do valor</th></tr></thead><tbody>
      ${[...CURVAS, "sem"].map((c) => `<tr class="clicavel" data-href="${lista({ classificacao: c === "sem" ? "none" : c })}">
        <td>${c === "sem" ? curva(null) : badge(c)}</td><td class="num">${n(cv[c].clientes)}</td><td class="col-barra">${barra(cv[c].clientes, maxCurva, `${n(cv[c].clientes)} clientes`)}</td>
        <td class="num">${pct(cv[c].clientes, total).toLocaleString("pt-BR")}%</td><td class="num">${c === "sem" ? "—" : brl(cv[c].valor_centavos)}</td>
        <td class="num">${c === "sem" ? "—" : `${pct(cv[c].valor_centavos, somaValor).toLocaleString("pt-BR")}%`}</td></tr>`).join("")}
      <tr class="total"><td>Total</td><td class="num">${n(total)}</td><td></td><td class="num">100%</td><td class="num">${brl(somaValor)}</td><td class="num">100%</td></tr></tbody></table></div>`;

    // evolução
    const maxEv = Math.max(...d.evolucao.map((e) => e.valor_centavos), 1);
    const tEvol = d.evolucao.length ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Mês</th><th class="num">Valor total</th><th class="col-barra"></th><th class="num">Clientes com valor</th>${CURVAS.map((c) => `<th class="num">${c}</th>`).join("")}</tr></thead><tbody>
      ${d.evolucao.map((e) => `<tr><td>${esc(monthLabel(e.mes))}</td><td class="num">${brl(e.valor_centavos)}</td><td class="col-barra">${barra(e.valor_centavos, maxEv, brl(e.valor_centavos))}</td>
        <td class="num">${n(e.clientes)}</td>${CURVAS.map((c) => `<td class="num">${n(e.curvas[c])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <p class="help">Valores mensais registrados (importação de contratos ou cadastro manual) dos clientes filtrados, nos 12 meses até o mês escolhido.</p>`
      : `<p class="muted vazio">Nenhum valor mensal registrado.</p>`;

    // visitas por mês
    const maxVis = Math.max(...d.visitas_por_mes.map((m) => Math.max(m.realizadas, m.pendentes)), 1);
    const tVis = `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Mês</th><th class="num">Realizadas</th><th class="col-barra"></th><th class="num">Presenciais</th><th class="num">Pendentes</th><th class="num" title="Canceladas ou não realizadas">Não feitas</th></tr></thead><tbody>
      ${d.visitas_por_mes.map((m) => `<tr><td>${esc(monthLabel(m.mes))}</td><td class="num">${n(m.realizadas)}</td><td class="col-barra">${barra(m.realizadas, maxVis, `${n(m.realizadas)} realizadas`)}</td>
        <td class="num">${n(m.presenciais)}</td><td class="num">${n(m.pendentes)}</td><td class="num">${n(m.nao_realizadas)}</td></tr>`).join("")}</tbody></table></div>
      <p class="help">Realizadas pelo mês da realização; pendentes e não feitas (canceladas ou não realizadas) pelo mês da data agendada (todos os tipos de tarefa).</p>`;

    // vendedores
    const maxVend = Math.max(...d.por_vendedor.map((v) => v.valor_centavos), 1);
    const tVend = d.por_vendedor.length ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Vendedor</th><th class="num">Clientes</th><th class="num">A+ / A</th><th class="num">Valor no mês</th><th class="col-barra"></th>
      <th class="num">Realizadas no mês</th><th class="num">Presenciais</th><th class="num">Pendentes no mês</th><th class="num">Atrasadas</th></tr></thead><tbody>
      ${d.por_vendedor.map((v) => `<tr${v.clientes ? ` class="clicavel" data-href="${lista({ vendedor: v.chave || "__vazio__" })}"` : ""}>
        <td>${v.chave ? esc(v.chave) : `<span class="muted">Sem vendedor</span>`}</td><td class="num">${n(v.clientes)}</td><td class="num">${n(v.curvas["A+"] + v.curvas.A)}</td>
        <td class="num">${brl(v.valor_centavos)}</td><td class="col-barra">${barra(v.valor_centavos, maxVend, brl(v.valor_centavos))}</td>
        <td class="num">${n(v.visitas.realizadas)}</td><td class="num">${n(v.visitas.presenciais)}</td><td class="num">${n(v.visitas.pendentes)}</td>
        <td class="num${v.visitas.atrasadas ? " txt-alerta" : ""}">${n(v.visitas.atrasadas)}</td></tr>`).join("")}</tbody></table></div>
      <p class="help">Clientes e valor pelo vendedor do cadastro; visitas pelo responsável da tarefa.</p>` : `<p class="muted vazio">Nenhum cliente nos filtros.</p>`;

    // regiões (Região 1 e Região 2 em tabelas separadas: não se misturam)
    const tReg = (linhas, campo, rotulo) => linhas.length ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>${rotulo}</th><th class="num">Clientes</th>${CURVAS.map((c) => `<th class="num">${c}</th>`).join("")}<th class="num">Sem valor</th><th class="num">Valor no mês</th></tr></thead><tbody>
      ${linhas.map((r) => `<tr class="clicavel" data-href="${lista({ [campo]: r.chave || "__vazio__" })}"><td>${r.chave ? esc(r.chave) : `<span class="muted">Não identificada</span>`}</td>
        <td class="num">${n(r.clientes)}</td>${CURVAS.map((c) => `<td class="num">${n(r.curvas[c])}</td>`).join("")}<td class="num">${n(r.sem_valor)}</td><td class="num">${brl(r.valor_centavos)}</td></tr>`).join("")}</tbody></table></div>`
      : `<p class="muted vazio">Nenhum cliente nos filtros.</p>`;

    // sem acompanhamento
    const s = d.sem_acompanhamento;
    const tSem = `<p class="sem-resumo">${n(s.total)} cliente(s) sem visita presencial realizada há mais de ${n(d.dias_sem_visita)} dias (ou nunca visitados):
        ${[...CURVAS, "sem"].map((c) => `<span>${c === "sem" ? curva(null) : badge(c)} ${n(s.por_curva[c])}</span>`).join(" ")}</p>
      ${s.clientes.length ? `<div class="tabela-rolagem"><table class="tabela-compacta"><thead><tr><th>Cliente</th><th>Curva</th><th class="num">Valor no mês</th><th>Região 1</th><th>Vendedor</th><th>Última visita</th></tr></thead><tbody>
        ${s.clientes.map((c) => `<tr class="clicavel" data-href="#cliente/${c.id}"><td><b>${esc(c.nome)}</b> <span class="muted">${esc(c.codigo)}</span></td><td>${curva(c.curva)}</td>
          <td class="num">${brl(c.valor_centavos)}</td><td>${esc(c.regiao1 || "—")}</td><td>${esc(c.vendedor || "—")}</td>
          <td>${c.ultima_visita_realizada ? dataBR(c.ultima_visita_realizada) : `<span class="muted">nunca</span>`}</td></tr>`).join("")}</tbody></table></div>
        ${s.total > s.clientes.length ? `<p class="help">Exibindo os ${s.clientes.length} de maior valor no mês.</p>` : ""}` : ""}`;

    $("#rel-corpo").innerHTML = `<div class="rel-grade">
      <section class="bloco"><header class="bloco-cab"><h2>Clientes por curva</h2></header>${tCurva}</section>
      <section class="bloco"><header class="bloco-cab"><h2>Visitas realizadas e pendentes</h2></header>${tVis}</section>
      <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Desempenho por vendedor</h2><span class="muted">${esc(d.mes ? monthLabel(d.mes) : "")}</span></header>${tVend}</section>
      <section class="bloco"><header class="bloco-cab"><h2>Clientes por Região 1 (zona)</h2></header>${tReg(d.por_regiao1, "regiao1", "Região 1")}</section>
      <section class="bloco"><header class="bloco-cab"><h2>Clientes por Região 2</h2></header>${tReg(d.por_regiao2, "regiao2", "Região 2")}</section>
      <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Evolução comercial</h2></header>${tEvol}</section>
      <section class="bloco bloco-largo"><header class="bloco-cab"><h2>Clientes sem acompanhamento</h2></header>${tSem}</section>
    </div>`;
  }

  // linhas clicáveis (relatórios): abre a lista filtrada ou o perfil
  document.addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-href]");
    if (tr && !e.target.closest("a, button")) location.hash = tr.dataset.href;
  });

  document.addEventListener("meta-carregada", () => { if ($("#rel-filtros")) desenharFiltrosRel(); });
  Object.assign(window, { abrirInicio, abrirPerfilCliente, abrirRelatorios });
})();
