/* ==========================================================================
   Calendário — agenda de visitas e tarefas (visão mês, dia e lista), alertas, cadastro de tarefa,
   regras de frequência por região × curva × tipo × meses (Configurações) e bloco de visitas na ficha.
   Tudo é gravado no banco (API /api/visitas); nada fica guardado no navegador.
   Usa os utilitários globais de app.js ($, $$, api, esc, toast, badge).
   ========================================================================== */
(() => {
  const DIAS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];
  const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
    "outubro", "novembro", "dezembro"];
  const MESES_ABREV = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const STATUS = { agendada: "Agendada", realizada: "Realizada", cancelada: "Cancelada", nao_realizada: "Não realizada" };
  const TIPOS = { presencial: { simbolo: "●", rotulo: "Visita presencial" }, whatsapp: { simbolo: "◆", rotulo: "Contato por WhatsApp" },
    homio: { simbolo: "✉", rotulo: "Ação HOMIO" } };
  const CURVAS = ["A+", "A", "B", "C"];
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const deIso = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const dataBR = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "—");
  const mesBR = (s) => (s ? `${MESES_ABREV[+s.slice(5, 7) - 1]}/${s.slice(0, 4)}` : "—");
  const diaLongo = (s) => { const d = deIso(s); return `${DIAS[d.getDay()]}, ${d.getDate()} de ${MESES[d.getMonth()]} de ${d.getFullYear()}`; };
  const curvaBadge = (c) => (c ? badge(c) : `<span class="badge cls-none">Sem curva</span>`);
  const statusPill = (v) => `<span class="vis-status st-${v.atrasada ? "atrasada" : v.status}">${v.atrasada ? "Atrasada" : esc(v.status_rotulo || STATUS[v.status])}</span>`;
  const rotuloTipo = (t) => (cal.tipos[t] && cal.tipos[t].rotulo) || (TIPOS[t] && TIPOS[t].rotulo) || t;
  const tipoTag = (v) => `<span class="vis-tipo tp-${esc(v.tipo)}" title="${esc(v.tipo_rotulo || rotuloTipo(v.tipo))}">${TIPOS[v.tipo] ? TIPOS[v.tipo].simbolo : ""}</span>`;

  const cal = { vista: "mes", ref: null, dia: null, hoje: null, visitas: [], lista: [], total: 0, alertas: null, tipos: {},
    vendedor: "", status: "", tipo: "", alertaAberto: null, urlAtual: "",
  };
  // tela Tarefas (aba própria): filtros e página atual
  const tk = { periodo: "todas", de: "", ate: "", pagina: 1, vendedor: "", tipo: "", etapa: "", q: "", ordem: "data",
    etapas: [], lista: [], total: 0, urlAtual: "", hoje: null };
  const POR_PAGINA = 30;
  const ICO_NAV = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11l18-8-8 18-2-8-8-2z"/></svg>';
  const ICO = {"nav": ICO_NAV, "cal": "<svg viewBox=\"0 0 24 24\" width=\"14\" height=\"14\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\"><rect x=\"3\" y=\"4\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"M16 2v4M8 2v4M3 10h18\"/></svg>", "user": "<svg viewBox=\"0 0 24 24\" width=\"14\" height=\"14\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\"><circle cx=\"12\" cy=\"8\" r=\"4\"/><path d=\"M4 21v-1a6 6 0 0112 0v1\"/></svg>", "check": "<svg viewBox=\"0 0 24 24\" width=\"14\" height=\"14\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2.4\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"M20 6L9 17l-5-5\"/></svg>"};

  /* --------------------------------------------------------------- carregamento */
  async function abrirCalendario() {
    if (!cal.ref) {
      const h = new Date();
      cal.ref = new Date(h.getFullYear(), h.getMonth(), 1);
      cal.dia = iso(h);
    }
    if (!$("#cal-corpo")) renderEsqueleto();     // voltar à aba não reconstrói a tela: só confere se os dados mudaram
    await carregarVisitas();
  }

  function intervaloVisivel() {
    if (cal.vista === "dia") return [cal.dia, cal.dia];
    if (cal.vista === "semana") {                         // domingo a sábado da semana do dia escolhido
      const ini = deIso(cal.dia); ini.setDate(ini.getDate() - ini.getDay());
      const fim = new Date(ini); fim.setDate(ini.getDate() + 6);
      return [iso(ini), iso(fim)];
    }
    const ini = new Date(cal.ref.getFullYear(), cal.ref.getMonth(), 1);
    const fim = new Date(cal.ref.getFullYear(), cal.ref.getMonth() + 1, 0);
    ini.setDate(ini.getDate() - ini.getDay());            // começa no domingo
    fim.setDate(fim.getDate() + (6 - fim.getDay()));       // termina no sábado
    return [iso(ini), iso(fim)];
  }

  function urlTela() {
    const qs = new URLSearchParams();
    if (cal.vendedor) qs.set("vendedor", cal.vendedor);
    if (cal.tipo) qs.set("tipo", cal.tipo);
    const [de, ate] = intervaloVisivel();
    qs.set("de", de); qs.set("ate", ate);
    if (cal.status) qs.set("status", cal.status);
    return `/api/visitas/tela?${qs}`;
  }

  /* Tarefas do período + alertas + tipos numa requisição só. Tela já vista aparece na hora (cache de 15 s, apagado
     em qualquer gravação) e é conferida em seguida; o carregamento aparece só na área da agenda. */
  async function carregarVisitas() {
    const url = urlTela();
    cal.urlAtual = url;
    renderCorpo();
    try {
      await carregarSecao(url, (d) => {
        if (cal.urlAtual !== url) return;            // o usuário já trocou de mês/filtro: resposta antiga não vale
        cal.hoje = d.hoje; cal.tipos = d.tipos || cal.tipos; cal.alertas = d.alertas; cal.visitas = d.visitas;
        renderCorpo(); renderAlertas();
      }, { fresco: 15000, box: $("#cal-corpo"), chave: "agenda" });
    } catch (err) {
      if (cal.urlAtual !== url || !$("#cal-corpo")) return;
      $("#cal-corpo").innerHTML = `<div class="notice erro">Não foi possível carregar a agenda: ${esc(err.message)}
        <button type="button" class="btn btn-sm" data-cal-tentar>Tentar de novo</button></div>`;
    }
  }

  const recarregar = () => carregarVisitas();

  /* --------------------------------------------------------------- estrutura */
  function vendedores() {
    return (state.meta && state.meta.perfil && state.meta.perfil.opcoes && state.meta.perfil.opcoes.vendedor) || [];
  }

  function renderEsqueleto() {
    const box = $("#calendario-tela");
    box.innerHTML = `
      <div id="cal-alertas" class="cal-alertas" aria-live="polite"></div>
      <section class="card cal-card">
        <div class="cal-toolbar">
          <div class="cal-nav">
            <button type="button" class="btn btn-sm" data-cal="anterior" aria-label="Anterior">‹</button>
            <button type="button" class="btn btn-sm" data-cal="hoje">Hoje</button>
            <button type="button" class="btn btn-sm" data-cal="proximo" aria-label="Próximo">›</button>
            <h2 id="cal-titulo"></h2>
          </div>
          <div class="tabs cal-vistas" role="tablist">
            <button type="button" class="tab" data-vista="mes" role="tab">Mês</button>
            <button type="button" class="tab" data-vista="semana" role="tab">Semana</button>
            <button type="button" class="tab" data-vista="dia" role="tab">Dia</button>
          </div>
          <div class="cal-filtros">
            <select id="cal-tipo" aria-label="Filtrar por tipo de tarefa"><option value="">Todos os tipos</option>
              ${Object.entries(TIPOS).map(([k, t]) => `<option value="${k}"${k === cal.tipo ? " selected" : ""}>${t.simbolo} ${esc(rotuloTipo(k))}</option>`).join("")}</select>
            <select id="cal-vendedor" aria-label="Filtrar por responsável"><option value="">Todos os responsáveis</option>
              ${vendedores().map((v) => `<option${v === cal.vendedor ? " selected" : ""}>${esc(v)}</option>`).join("")}</select>
            <select id="cal-status" aria-label="Filtrar por status"><option value="">Todos os status</option>
              ${Object.entries(STATUS).map(([k, r]) => `<option value="${k}"${k === cal.status ? " selected" : ""}>${r}</option>`).join("")}
              <option value="atrasada"${cal.status === "atrasada" ? " selected" : ""}>Atrasadas</option></select>
            <button type="button" class="btn btn-sm" data-cal="sincronizar" title="Gera as tarefas automáticas pelos meses de cada região e curva (nunca duplica)">Gerar tarefas automáticas</button>
            <button type="button" class="btn btn-sm btn-primary" data-cal="nova">+ Adicionar tarefa</button>
          </div>
        </div>
        <div id="cal-corpo"></div>
      </section>`;
    $("#cal-tipo").addEventListener("change", (e) => { cal.tipo = e.target.value; carregarVisitas(); });
    $("#cal-vendedor").addEventListener("change", (e) => { cal.vendedor = e.target.value; carregarVisitas(); });
    $("#cal-status").addEventListener("change", (e) => { cal.status = e.target.value; carregarVisitas(); });
    box.querySelector(".cal-toolbar").addEventListener("click", onToolbar);
    $("#cal-corpo").addEventListener("click", onCorpo);
    $("#cal-alertas").addEventListener("click", onAlertas);
  }

  const nomeMes = () => `${MESES[cal.ref.getMonth()][0].toUpperCase()}${MESES[cal.ref.getMonth()].slice(1)} de ${cal.ref.getFullYear()}`;

  function titulo() {
    if (cal.vista === "dia") return diaLongo(cal.dia);
    if (cal.vista === "semana") {
      const [de, ate] = intervaloVisivel();
      const a = deIso(de), b = deIso(ate);
      return a.getMonth() === b.getMonth()
        ? `${a.getDate()} a ${b.getDate()} de ${MESES[b.getMonth()]} de ${b.getFullYear()}`
        : `${a.getDate()} de ${MESES_ABREV[a.getMonth()]} a ${b.getDate()} de ${MESES_ABREV[b.getMonth()]} de ${b.getFullYear()}`;
    }
    return nomeMes();
  }

  async function onToolbar(e) {
    const vista = e.target.closest("[data-vista]");
    if (vista) { cal.vista = vista.dataset.vista; carregarVisitas(); return; }
    const b = e.target.closest("[data-cal]");
    if (!b) return;
    const acao = b.dataset.cal;
    if (acao === "nova") { abrirVisita({ data: cal.vista !== "mes" ? cal.dia : (cal.hoje || iso(new Date())) }); return; }
    if (acao === "sincronizar") {
      b.disabled = true;
      try { const d = await api("/api/visitas/sincronizar", { method: "POST", json: {} }); toast(d.mensagem); await recarregar(); }
      catch (err) { toast(err.message, "error"); }
      b.disabled = false;
      return;
    }
    const passo = acao === "anterior" ? -1 : acao === "proximo" ? 1 : 0;
    if (acao === "hoje") {
      const h = cal.hoje ? deIso(cal.hoje) : new Date();
      cal.ref = new Date(h.getFullYear(), h.getMonth(), 1); cal.dia = iso(h);
    } else if (cal.vista === "dia" || cal.vista === "semana") {
      const d = deIso(cal.dia); d.setDate(d.getDate() + passo * (cal.vista === "semana" ? 7 : 1)); cal.dia = iso(d);
      cal.ref = new Date(d.getFullYear(), d.getMonth(), 1);
    } else {
      cal.ref = new Date(cal.ref.getFullYear(), cal.ref.getMonth() + passo, 1);
    }
    carregarVisitas();
  }

  /* --------------------------------------------------------------- vistas */
  function renderCorpo() {
    if (!$("#cal-corpo")) return;
    $("#cal-titulo").textContent = titulo();
    $$(".cal-vistas .tab[data-vista]").forEach((t) => { const on = t.dataset.vista === cal.vista; t.classList.toggle("active", on); t.setAttribute("aria-selected", on); });
    $("#cal-corpo").innerHTML = cal.vista === "dia" ? htmlDia() : cal.vista === "semana" ? htmlSemana() : htmlMes();
    if (painel.v) {                 // painel aberto: segue o chip redesenhado da mesma tarefa
      const a = $(`#cal-corpo [data-visita="${painel.v.id}"]`);
      if (a) { painel.ancora = a; posicionarPainel(); } else if (!painel.finalizou) fecharPainel();
    }
  }

  function porDia() {
    const m = {};
    for (const v of cal.visitas) (m[v.data] = m[v.data] || []).push(v);
    return m;
  }

  function chip(v) {
    const cls = v.atrasada ? "atrasada" : v.status;
    return `<button type="button" class="cal-chip st-${cls}" data-visita="${v.id}" title="${esc(`${v.tipo_rotulo} · ${v.cliente_nome} · ${v.atrasada ? "Atrasada" : v.status_rotulo}${v.vendedor ? ` · ${v.vendedor}` : ""}`)}">
      ${tipoTag(v)} ${v.hora ? `<b>${esc(v.hora)}</b> ` : ""}${esc(v.cliente_nome)}</button>`;
  }

  /* Dia com mais tarefas do que cabem: as 3 primeiras (por horário) e "+ mais N" com o número exato das que
     não aparecem. O clique abre o dia com todas. Nenhuma tarefa é escondida dos dados nem excluída. */
  const MAX_CHIPS = 3;
  function chipsDoDia(itens, s) {
    const ord = [...itens].sort(ordemDia);
    if (ord.length <= MAX_CHIPS) return ord.map(chip).join("");
    const resto = ord.length - MAX_CHIPS;
    return ord.slice(0, MAX_CHIPS).map(chip).join("")
      + `<button type="button" class="cal-mais" data-ver-dia="${s}" title="Ver as ${ord.length} tarefas de ${esc(dataBR(s))}"
          aria-label="Mais ${resto} tarefa(s) em ${esc(dataBR(s))}: ver todas">+ mais ${resto}</button>`;
  }

  function htmlMes() {
    const [de] = intervaloVisivel();
    const ini = deIso(de);
    const mapa = porDia();
    const mes = cal.ref.getMonth();
    let cells = "";
    for (let i = 0; i < 42; i++) {
      const d = new Date(ini); d.setDate(ini.getDate() + i);
      if (i >= 35 && d.getMonth() !== mes) break;
      const s = iso(d);
      const itens = mapa[s] || [];
      const fora = d.getMonth() !== mes;
      cells += `<div class="cal-dia${fora ? " fora" : ""}${s === cal.hoje ? " hoje" : ""}${itens.length ? " tem" : ""}" data-dia="${s}" role="gridcell" tabindex="0" aria-label="${esc(diaLongo(s))}: ${itens.length} tarefa(s)">
        <div class="cal-dia-top"><span class="num">${d.getDate()}</span>
          <button type="button" class="cal-add" data-add="${s}" aria-label="Adicionar tarefa em ${esc(dataBR(s))}" title="Adicionar tarefa">+</button></div>
        ${chipsDoDia(itens, s)}
      </div>`;
    }
    return `<div class="cal-grade" role="grid">${DIAS.map((d) => `<div class="cal-semana" role="columnheader">${d}</div>`).join("")}${cells}</div>
      <p class="help cal-legenda">${Object.keys(TIPOS).map((t) => `<span class="vis-tipo tp-${t}">${TIPOS[t].simbolo}</span> ${esc(rotuloTipo(t))}`).join(" · ")}<br>
        <span class="cal-chip st-agendada">Agendada</span> <span class="cal-chip st-atrasada">Atrasada</span>
        <span class="cal-chip st-realizada">Realizada</span> <span class="cal-chip st-cancelada">Cancelada</span>
        <span class="cal-chip st-nao_realizada">Não realizada</span> · Clique no dia para ver e adicionar tarefas.</p>`;
  }

  /* Semana: sete colunas (domingo a sábado) com TODAS as tarefas de cada dia, por horário. Clique no dia abre a
     visão do dia; "+" adiciona uma tarefa naquela data. No celular os dias ficam um embaixo do outro. */
  function htmlSemana() {
    const [de] = intervaloVisivel();
    const ini = deIso(de);
    const mapa = porDia();
    let dias = "";
    for (let i = 0; i < 7; i++) {
      const d = new Date(ini); d.setDate(ini.getDate() + i);
      const s = iso(d);
      const itens = (mapa[s] || []).sort(ordemDia);
      dias += `<section class="cal-sem-dia${s === cal.hoje ? " hoje" : ""}" aria-label="${esc(diaLongo(s))}: ${itens.length} tarefa(s)">
        <header class="cal-sem-cab"><button type="button" class="link" data-ver-dia="${s}" title="Ver o dia">${DIAS[d.getDay()]} <b>${d.getDate()}</b></button>
          <span class="muted">${itens.length || ""}</span>
          <button type="button" class="cal-add" data-add="${s}" aria-label="Adicionar tarefa em ${esc(dataBR(s))}" title="Adicionar tarefa">+</button></header>
        <div class="cal-sem-lista">${itens.map(chip).join("") || `<span class="muted cal-sem-vazio">—</span>`}</div>
      </section>`;
    }
    return `<div class="cal-semana-grade">${dias}</div>`;
  }

  function linhaVisita(v, comData) {
    return `<tr data-visita="${v.id}" class="clicavel">
      ${comData ? `<td>${esc(dataBR(v.data))}</td>` : ""}<td>${esc(v.hora || "—")}</td>
      <td>${tipoTag(v)} ${esc(v.tipo_rotulo || rotuloTipo(v.tipo))}</td>
      <td><b>${esc(v.cliente_nome)}</b><div class="muted">${esc(v.codigo)}${v.regiao1 ? ` · ${esc(v.regiao1)}` : ""}</div>
        ${v.status === "agendada" ? wazeBotao(v) : ""}</td>
      <td>${curvaBadge(v.curva_atual)}</td><td>${esc(v.vendedor || "—")}</td><td>${statusPill(v)}
        ${v.origem === "automatica" ? `<div class="muted">automática${v.ajustada ? " (ajustada)" : ""}</div>` : ""}</td>
      <td class="obs">${esc(v.observacoes || "")}</td></tr>`;
  }

  const cabec = (comData) => `<thead><tr>${comData ? "<th>Data</th>" : ""}<th>Hora</th><th>Tipo</th><th>Cliente</th><th>Curva</th><th>Vendedor</th><th>Status</th><th>Observações</th></tr></thead>`;

  /* Dia: roteiro em ordem de horário (sem horário por último), com endereço e "Abrir no Waze" em cada visita e um
     atalho para a PRÓXIMA visita presencial pendente: o vendedor segue de um cliente para o outro sem procurar. */
  const ordemDia = (a, b) => (a.hora || "99:99").localeCompare(b.hora || "99:99") || a.id - b.id;

  function htmlDia() {
    const itens = cal.visitas.filter((v) => v.data === cal.dia).sort(ordemDia);
    const prox = itens.find((v) => v.status === "agendada" && v.tipo === "presencial");
    const presenciais = itens.filter((v) => v.tipo === "presencial").length;
    return `<div class="cal-dia-acoes"><button type="button" class="btn btn-primary btn-sm" data-add="${cal.dia}">Adicionar tarefa neste dia</button>
        <span class="muted">${itens.length} tarefa(s)${presenciais ? ` · ${presenciais} visita(s) presencial(is)` : ""}</span></div>
      ${prox ? `<div class="rota-proxima"><div><span class="muted">Próxima visita</span>
          <b>${esc(prox.hora || "sem horário")} · ${esc(prox.cliente_nome)}</b>
          <span class="rota-end">${esc((prox.endereco && prox.endereco.texto) || "Sem endereço no cadastro")}</span></div>
          ${wazeBotao(prox)}</div>` : ""}
      ${itens.length ? `<ol class="rota">${itens.map((v, i) => cartaoRota(v, i + 1, v === prox)).join("")}</ol>`
        : `<p class="muted cal-vazio">Nenhuma tarefa neste dia.</p>`}`;
  }

  function cartaoRota(v, n, proxima) {
    const end = v.endereco || {};
    return `<li class="rota-item${proxima ? " proxima" : ""}${v.status !== "agendada" ? " fechada" : ""}">
      <div class="rota-hora"><b>${esc(v.hora || "—")}</b><span class="muted">${n}ª</span></div>
      <div class="rota-info">
        <div class="rota-l1"><a href="#cliente/${v.cliente_id}" class="rota-cliente">${esc(v.cliente_nome)}</a> ${statusPill(v)} ${googlePill(v)}</div>
        <div class="rota-end">${esc(end.texto || "Sem endereço no cadastro")}</div>
        <div class="muted rota-meta">${tipoTag(v)} ${esc(v.tipo_rotulo || rotuloTipo(v.tipo))} · ${ICO.user} ${esc(v.vendedor || "sem responsável")}</div>
        ${v.observacoes ? `<p class="tarefa-obs">${esc(v.observacoes)}</p>` : ""}
      </div>
      <div class="rota-acoes">${wazeBotao(v)}
        ${v.status === "agendada" ? `<button type="button" class="btn btn-sm" data-finalizar="${v.id}">${ICO.check} Finalizar</button>` : ""}
        <button type="button" class="btn btn-sm" data-visita="${v.id}">${v.status === "realizada" ? "Ver" : "Editar"}</button></div>
    </li>`;
  }

  /* Waze: link oficial (https://www.waze.com/ul) com o destino — abre o aplicativo quando instalado, senão o site.
     Um destino por vez (o Waze não recebe várias paradas): a sequência é a do roteiro do dia. */
  function wazeBotao(v) {
    if (v.tipo !== "presencial" || !v.endereco) return "";
    const e = v.endereco;
    if (e.waze) {
      return `<a class="btn btn-sm btn-waze" href="${esc(e.waze)}" target="_blank" rel="noopener"
        title="${e.coordenadas ? "Navegar pelas coordenadas do cadastro" : `Navegar até ${esc(e.texto)}`}">${ICO.nav} Abrir no Waze</a>`;
    }
    return `<a class="aviso-endereco" href="#cliente/${v.cliente_id}" title="Abra o cliente e use Editar para completar o endereço">
      Endereço incompleto (falta ${esc(e.faltando.join(", "))}) · corrigir cadastro</a>`;
  }

  const G_ROTULOS = { sincronizado: ["No Google Agenda", "ok"], pendente: ["Enviando ao Google", "pend"],
    erro: ["Erro no Google", "erro"], cancelado: ["Removida do Google", "cancel"] };
  function googlePill(v) {
    if (!v.google || !G_ROTULOS[v.google.estado]) return "";
    const [r, c] = G_ROTULOS[v.google.estado];
    return `<span class="g-sync g-${c}" title="${esc(v.google.erro || `${r}${v.google.conta ? ` (${v.google.conta})` : ""}`)}">${r}</span>${v.google.estado === "erro"
      ? ` <button type="button" class="link" data-g-tentar="${v.id}">Tentar de novo</button>` : ""}`;
  }

  async function tentarGoogle(btn) {
    btn.disabled = true;
    try {
      const r = await api("/api/integracoes/google/sincronizar", { method: "POST", json: { forcar: true, visita_id: +btn.dataset.gTentar }, manterCache: true });
      toast(r.erros ? "O Google ainda não aceitou. Veja a mensagem e tente mais tarde." : "Tarefa enviada ao Google Agenda.", r.erros ? "error" : "success");
      vencerCache((u) => u.startsWith("/api/visitas"));
      document.dispatchEvent(new Event("google-sincronizado"));
    } catch (err) { toast(err.message, "error"); btn.disabled = false; }
  }

  function cartao(v) {
    const pend = v.status === "agendada";
    return `<article class="tarefa${v.atrasada ? " atrasada" : ""}${v.status !== "agendada" ? " fechada" : ""}${emGravacao.has(v.id) ? " salvando" : ""}" data-tarefa="${v.id}">
      <div class="tarefa-ico tp-${esc(v.tipo)}" aria-hidden="true">${TIPOS[v.tipo] ? TIPOS[v.tipo].simbolo : ""}</div>
      <div class="tarefa-info">
        <div class="tarefa-linha1"><b>${esc(v.tipo_rotulo || rotuloTipo(v.tipo))}</b> ${etapaPill(v)} ${googlePill(v)}${v.origem === "automatica" ? ` <span class="muted tarefa-auto">automática${v.ajustada ? " · ajustada" : ""}</span>` : ""}</div>
        <div class="tarefa-cliente"><a href="#cliente/${v.cliente_id}">${esc(v.cliente_nome)}</a> <span class="muted">${esc(v.codigo)}${v.regiao1 ? ` · ${esc(v.regiao1)}` : ""}</span> ${v.curva_atual ? badge(v.curva_atual) : ""}</div>
        <div class="tarefa-meta"><span title="Prazo">${ICO.cal} ${esc(dataBR(v.data))}${v.hora ? ` ${esc(v.hora)}` : ""}</span>
          <span title="Responsável">${ICO.user} ${esc(v.vendedor || "sem responsável")}</span>
          ${v.realizada_em ? `<span>${ICO.check} realizada em ${esc(dataBR(v.realizada_em))}</span>` : ""}</div>
        ${v.negocio_id ? `<div class="tarefa-negocio"><span class="muted">Negócio:</span> <button type="button" class="link" data-abrir-negocio="${v.negocio_id}">${esc(v.negocio_titulo || "oportunidade")}</button></div>` : ""}
        ${v.observacoes ? `<p class="tarefa-obs">${esc(v.observacoes)}</p>` : ""}
      </div>
      <div class="tarefa-acoes">
        ${pend ? wazeBotao(v) : ""}
        ${pend ? `<button type="button" class="btn btn-sm btn-primary" data-finalizar="${v.id}">${ICO.check} Finalizar</button>` : ""}
        <button type="button" class="btn btn-sm" data-visita="${v.id}">${v.status === "realizada" ? "Ver" : "Editar"}</button>
      </div></article>`;
  }

  /* --------------------------------------------------------------- tela Tarefas (lista)
     Agenda de trabalho em lista: etapas (Pendente, Em andamento, Em tratamento, Realizada, Não realizada, Cancelada —
     personalizáveis), pesquisa, filtros por responsável, tipo e período. A mesma tarefa aparece no Calendário
     (mesmos registros, mesma API). O funil comercial com cartões arrastáveis fica em Negócios. */
  const ORDENS = [["data", "Data (mais antigas primeiro)"], ["data_desc", "Data (mais recentes primeiro)"],
    ["cliente", "Cliente (A–Z)"], ["responsavel", "Responsável (A–Z)"], ["tipo", "Tipo de atividade"]];
  const PERIODOS = [["todas", "Qualquer data"], ["hoje", "Hoje"], ["7", "Próximos 7 dias"], ["30", "Próximos 30 dias"],
    ["mes", "Este mês"], ["atrasadas", "Atrasadas"], ["personalizado", "Personalizado"]];
  const FRESCO_TAREFAS = 60000;   // dados das tarefas valem 60 s; gravações feitas aqui já atualizam na hora
  const quadro = { cfg: null };   // etapas das tarefas (lista de seleção do diálogo e da lista)

  async function garantirQuadroCfg(forcar = false) {
    try { quadro.cfg = await api("/api/configuracoes/quadro", forcar ? {} : { cache: 60000 }); }
    catch (err) { if (!quadro.cfg) throw err; }
    return quadro.cfg;
  }

  const etapaPill = (v) => (v.etapa_nome
    ? `<span class="kb-etapa"><i class="kb-cor cor-${esc(v.etapa_cor || "cinza")}"></i>${esc(v.etapa_nome)}</span>${v.atrasada ? ` <span class="vis-status st-atrasada">Atrasada</span>` : ""}`
    : statusPill(v));

  function periodoTarefas() {
    const h = tk.hoje ? deIso(tk.hoje) : new Date();
    const mais = (n) => { const d = new Date(h); d.setDate(d.getDate() + n); return iso(d); };
    if (tk.periodo === "hoje") return [iso(h), iso(h)];
    if (tk.periodo === "7") return [iso(h), mais(7)];
    if (tk.periodo === "30") return [iso(h), mais(30)];
    if (tk.periodo === "mes") return [iso(new Date(h.getFullYear(), h.getMonth(), 1)), iso(new Date(h.getFullYear(), h.getMonth() + 1, 0))];
    if (tk.periodo === "personalizado") return [tk.de, tk.ate];
    return ["", ""];
  }

  function urlTarefas() {
    const qs = new URLSearchParams();
    if (tk.vendedor) qs.set("vendedor", tk.vendedor);
    if (tk.tipo) qs.set("tipo", tk.tipo);
    if (tk.etapa) qs.set("etapa", tk.etapa);
    if (tk.q) qs.set("q", tk.q);
    if (tk.periodo === "atrasadas") qs.set("status", "atrasada");
    else {
      const [de, ate] = periodoTarefas();
      if (de) qs.set("de", de);
      if (ate) qs.set("ate", ate);
    }
    if (tk.ordem !== "data") qs.set("ordem", tk.ordem);
    qs.set("pagina", tk.pagina); qs.set("por_pagina", POR_PAGINA);
    return `/api/visitas?${qs}`;
  }

  function abrirTarefas(params = {}) {
    const chaves = ["periodo", "tipo", "vendedor", "etapa", "q"].filter((k) => params[k] !== undefined);
    if (chaves.length) {                     // atalho do Início: aplica os filtros e limpa o endereço
      for (const k of chaves) tk[k] = params[k];
      tk.pagina = 1;
      history.replaceState(null, "", "#tarefas");
    }
    if (!$("#tk-corpo")) {
      const box = $("#tarefas-tela");
      box.innerHTML = `<div class="barra-filtros" id="tk-filtros"></div><div id="tk-etapas" class="tk-etapas"></div><div id="tk-corpo" class="tk-corpo"></div>`;
      box.addEventListener("click", onTarefas);
      box.addEventListener("change", onFiltroTarefas);
      box.addEventListener("input", (e) => { if (e.target.id === "tk-busca") buscarTarefas(e.target.value); });
      renderFiltrosTarefas();
    } else if (chaves.length) renderFiltrosTarefas();
    renderEtapasTarefas();
    carregarTarefas();
  }

  const buscarTarefas = debounce((texto) => {
    const q = texto.trim();
    if (q === tk.q) return;
    tk.q = q; tk.pagina = 1;
    carregarTarefas();
  }, 300);

  function renderFiltrosTarefas() {
    const f = tk;
    const ativos = [f.vendedor, f.tipo, f.periodo !== "todas"].filter(Boolean).length;   // celular: filtros recolhidos
    const busca = $("#tk-busca");
    const foco = busca && document.activeElement === busca;
    $("#tk-filtros").innerHTML = `
      <input type="search" id="tk-busca" class="tk-busca" placeholder="Pesquisar cliente, responsável ou observação" value="${esc(f.q)}" aria-label="Pesquisar tarefas">
      <button type="button" class="btn btn-sm tk-filtros-btn" data-tk-filtros aria-expanded="${!!f.filtrosAbertos}">Filtros${ativos ? ` (${ativos})` : ""}</button>
      <div class="tk-mais${f.filtrosAbertos ? " aberto" : ""}">
      <label class="filter filter-inline"><span>Responsável</span><select id="tk-vendedor"><option value="">Todos</option>
        ${vendedores().map((v) => `<option${v === f.vendedor ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
      <label class="filter filter-inline"><span>Tipo</span><select id="tk-tipo"><option value="">Todos</option>
        ${Object.keys(TIPOS).map((k) => `<option value="${k}"${k === f.tipo ? " selected" : ""}>${TIPOS[k].simbolo} ${esc(rotuloTipo(k))}</option>`).join("")}</select></label>
      <label class="filter filter-inline"><span>Período</span><select id="tk-periodo">
        ${PERIODOS.map(([k, r]) => `<option value="${k}"${f.periodo === k ? " selected" : ""}>${r}</option>`).join("")}</select></label>
      ${f.periodo === "personalizado" ? `<label class="filter filter-inline"><span>De</span><input type="date" id="tk-de" value="${esc(f.de)}"></label>
        <label class="filter filter-inline"><span>Até</span><input type="date" id="tk-ate" value="${esc(f.ate)}"></label>` : ""}
      <label class="filter filter-inline"><span>Ordenar</span><select id="tk-ordem">
        ${ORDENS.map(([k, r]) => `<option value="${k}"${f.ordem === k ? " selected" : ""}>${r}</option>`).join("")}</select></label>
      </div>
      <button type="button" class="btn btn-sm tk-colunas" data-et-tarefas title="Adicionar, renomear, ordenar ou excluir etapas das tarefas">Etapas</button>`;
    if (foco) { const b = $("#tk-busca"); b.focus(); b.setSelectionRange(b.value.length, b.value.length); }
  }

  /* Etapas como abas da lista (Todas + cada etapa configurada): a mesma lista, filtrada no banco. */
  function renderEtapasTarefas() {
    const cols = tk.etapas.length ? tk.etapas : ((quadro.cfg && quadro.cfg.colunas) || []);
    const aba = (id, nome, cor) => `<button type="button" class="chip${tk.etapa === id ? " ativo" : ""}" data-tk-etapa="${esc(id)}" aria-pressed="${tk.etapa === id}">${cor ? `<i class="kb-cor cor-${esc(cor)}"></i>` : ""}${esc(nome)}</button>`;
    $("#tk-etapas").innerHTML = `<div class="chips" role="group" aria-label="Etapa">${aba("", "Todas")}${cols.map((c) => aba(c.id, c.nome, c.cor)).join("")}</div>`;
  }

  async function carregarTarefas() {
    const url = urlTarefas();
    tk.urlAtual = url;
    try {
      await carregarSecao(url, (d) => {
        if (tk.urlAtual !== url) return;            // filtro já mudou: resposta antiga não vale
        tk.hoje = d.hoje; tk.lista = d.visitas; tk.total = d.total || 0;
        const novasEtapas = JSON.stringify(d.etapas || []) !== JSON.stringify(tk.etapas);
        tk.etapas = d.etapas || [];
        if (novasEtapas) renderEtapasTarefas();
        if (tk.etapa && !tk.etapas.some((c) => c.id === tk.etapa)) { tk.etapa = ""; renderEtapasTarefas(); carregarTarefas(); return; }
        renderTarefas();
      }, { fresco: FRESCO_TAREFAS, box: $("#tk-corpo"), chave: "tarefas" });
    } catch (err) {
      if (tk.urlAtual !== url) return;
      $("#tk-corpo").innerHTML = `<div class="notice erro">Não foi possível carregar as tarefas: ${esc(err.message)}
        <button type="button" class="btn btn-sm" data-tk-tentar>Tentar de novo</button></div>`;
    }
  }

  const opcoesEtapa = (v) => tk.etapas.map((c) => `<option value="${esc(c.id)}"${c.id === v.etapa_id ? " selected" : ""}>${esc(c.nome)}</option>`).join("");

  function cartaoTarefa(v) {
    const html = cartao(v);
    if (!tk.etapas.length) return html;
    // troca de etapa direto na lista (sem abrir a tarefa); o status segue o tipo da etapa, como no diálogo
    return html.replace('<div class="tarefa-acoes">', `<div class="tarefa-acoes"><label class="tk-mover"><span class="sr-only">Etapa</span>
      <select data-mover="${v.id}" aria-label="Etapa da tarefa" title="Mudar a etapa">${opcoesEtapa(v)}</select></label>`);
  }

  function renderTarefas() {
    const f = tk;
    const rot = (PERIODOS.find(([k]) => k === f.periodo) || [, ""])[1].toLowerCase();
    const etapa = f.etapa ? (tk.etapas.find((c) => c.id === f.etapa) || {}).nome : "";
    $("#tk-sub").textContent = `${f.total.toLocaleString("pt-BR")} tarefa(s)${etapa ? ` · ${etapa}` : " · todas as etapas"}${f.periodo === "atrasadas" ? " · atrasadas" : ` · ${rot}`}${f.q ? ` · “${f.q}”` : ""}`;
    if (!tk.lista.length) { $("#tk-corpo").innerHTML = `<p class="muted cal-vazio">Nenhuma tarefa com estes filtros.</p>`; return; }
    const ini = (f.pagina - 1) * POR_PAGINA + 1;
    const fim = Math.min(f.total, ini + tk.lista.length - 1);
    const paginas = Math.max(1, Math.ceil(f.total / POR_PAGINA));
    $("#tk-corpo").innerHTML = `<div class="tarefas">${tk.lista.map(cartaoTarefa).join("")}</div>
      <div class="tarefas-pag"><span class="muted">Mostrando ${ini}–${fim} de ${f.total.toLocaleString("pt-BR")}</span>
        <button type="button" class="btn btn-sm" data-tf-pag="-1"${f.pagina <= 1 ? " disabled" : ""}>Anterior</button>
        <span class="muted">Página ${f.pagina} de ${paginas}</span>
        <button type="button" class="btn btn-sm" data-tf-pag="1"${f.pagina >= paginas ? " disabled" : ""}>Próxima</button></div>`;
  }

  function onFiltroTarefas(e) {
    const f = tk, id = e.target.id;
    if (e.target.dataset.mover) { mudarEtapa(+e.target.dataset.mover, e.target.value, e.target); return; }
    if (id === "tk-periodo") {
      f.periodo = e.target.value;
      if (f.periodo === "personalizado" && !f.de) { [f.de, f.ate] = [iso(new Date()), iso(new Date(Date.now() + 30 * 864e5))]; }
      renderFiltrosTarefas();
    } else if (id === "tk-de") f.de = e.target.value;
    else if (id === "tk-ate") f.ate = e.target.value;
    else if (id === "tk-vendedor") f.vendedor = e.target.value;
    else if (id === "tk-tipo") f.tipo = e.target.value;
    else if (id === "tk-ordem") f.ordem = e.target.value;
    else return;
    f.pagina = 1;
    carregarTarefas();
  }

  /* Muda a etapa pela lista: grava no banco (com histórico); se falhar, a seleção volta para a etapa gravada.
     O cartão é trocado pelo que o servidor devolveu e a lista confere os filtros com o banco em seguida. */
  async function mudarEtapa(id, destino, sel) {
    const v = tk.lista.find((x) => x.id === id);
    if (!v || v.etapa_id === destino) return;
    const art = sel.closest(".tarefa");
    art?.classList.add("salvando");
    sel.disabled = true;
    try {
      const r = await api(`/api/visitas/${id}/mover`, { method: "POST", json: { etapa: destino } });
      if (r.visita.status === "realizada" && v.status !== "realizada") {
        toast(r.visita.tipo === "presencial" ? `Visita concluída em ${dataBR(r.visita.realizada_em)}. Última visita do cliente atualizada.`
          : `Tarefa concluída em ${dataBR(r.visita.realizada_em)}.`);
      } else toast(`Etapa alterada para ${r.visita.etapa_nome || destino}.`);
      aplicarSalva(r.visita, v);
    } catch (err) {
      sel.value = v.etapa_id || "";
      sel.disabled = false;
      art?.classList.remove("salvando");
      toast(`Não foi possível mudar a etapa: ${err.message}`, "error");
    }
  }

  /* Tarefa gravada (diálogo, Finalizar ou troca de etapa): entra no lugar da antiga na lista e nas listas
     guardadas; depois a tela confere com o banco (a tarefa pode ter saído dos filtros). */
  function aplicarSalva(nova) {
    try {
      for (const [, e] of cacheApi) (e.data && e.data.visitas || []).forEach((x, i, l) => { if (x.id === nova.id) l[i] = nova; });
      tk.lista = tk.lista.map((x) => (x.id === nova.id ? nova : x));
      if ($("#tk-corpo") && !$("#view-tasks").hidden) renderTarefas();
    } catch (err) { console.error(err); }
    vencerCache((u) => u.startsWith("/api/visitas"));
    if ($("#tk-corpo")) carregarTarefas();
  }

  function abrirCartao(id) {
    const v = tk.lista.find((x) => x.id === id);
    if (v) editarVisita(id, null, v);        // ao salvar, a tela Tarefas aplica a tarefa gravada (aplicarSalva)
  }

  function onTarefas(e) {
    if (e.target.closest("[data-tk-tentar]")) { carregarTarefas(); return; }
    const ng = e.target.closest("[data-abrir-negocio]");
    if (ng) { window.negocios.editar(+ng.dataset.abrirNegocio); return; }
    const et = e.target.closest("[data-tk-etapa]");
    if (et) { tk.etapa = et.dataset.tkEtapa; tk.pagina = 1; renderEtapasTarefas(); carregarTarefas(); return; }
    if (e.target.closest("[data-et-tarefas]")) {
      window.etapas.tarefas(() => { quadro.cfg = null; vencerCache((u) => u.startsWith("/api/visitas")); carregarTarefas(); });
      return;
    }
    if (e.target.closest("[data-tk-filtros]")) { tk.filtrosAbertos = !tk.filtrosAbertos; renderFiltrosTarefas(); return; }
    if (e.target.closest(".tk-mover")) return;
    const gt = e.target.closest("[data-g-tentar]");
    if (gt) { tentarGoogle(gt); return; }
    const fin = e.target.closest("[data-finalizar]");
    if (fin) { finalizar(fin, tk.lista, (d) => aplicarSalva(d.visita)); return; }
    const pag = e.target.closest("[data-tf-pag]");
    if (pag) { tk.pagina += +pag.dataset.tfPag; carregarTarefas(); $("#view-tasks").scrollIntoView({ block: "start" }); return; }
    const vis = e.target.closest("[data-visita]");
    if (vis) { abrirCartao(+vis.dataset.visita); }
  }

  /* Finalizar direto da lista (Tarefas, Início, perfil): mesma regra do diálogo — só a visita presencial
     atualiza a última visita do cliente. */
  async function finalizar(btn, lista, depois) {
    const v = (lista || []).find((x) => x.id === +btn.dataset.finalizar);
    btn.disabled = true;
    try {
      const d = await api(`/api/visitas/${btn.dataset.finalizar}`, { method: "PUT", json: { status: "realizada" } });
      toast(v && v.tipo === "presencial"
        ? `Visita finalizada em ${dataBR(d.visita.realizada_em)}. Última visita do cliente atualizada.`
        : `Tarefa finalizada em ${dataBR(d.visita.realizada_em)}.`);
      if (depois) await depois(d, v);
    } catch (err) { toast(err.message, "error"); btn.disabled = false; }
  }

  function onCorpo(e) {
    if (e.target.closest("[data-cal-tentar]")) { carregarVisitas(); return; }
    const gt = e.target.closest("[data-g-tentar]");
    if (gt) { e.stopPropagation(); tentarGoogle(gt); return; }
    const fin = e.target.closest("[data-finalizar]");
    if (fin) { e.stopPropagation(); finalizar(fin, cal.visitas, recarregar); return; }
    if (e.target.closest(".btn-waze, .aviso-endereco, .rota-cliente")) { e.stopPropagation(); return; }
    const add = e.target.closest("[data-add]");
    if (add) { e.stopPropagation(); abrirVisita({ data: add.dataset.add }); return; }
    const vis = e.target.closest("[data-visita]");
    if (vis) {
      e.stopPropagation();
      const v = cal.visitas.find((x) => x.id === +vis.dataset.visita) || cal.lista.find((x) => x.id === +vis.dataset.visita);
      if (v && vis.matches(".cal-chip, tr")) abrirPainel(v, vis); else editarVisita(+vis.dataset.visita);
      return;
    }
    const dia = e.target.closest("[data-ver-dia], [data-dia]");
    if (dia) { cal.dia = dia.dataset.verDia || dia.dataset.dia; cal.vista = "dia"; carregarVisitas(); }
  }

  /* --------------------------------------------------------------- painel da tarefa (calendário)
     Clique na tarefa: painel pequeno ao lado, com cliente, data/horário agendados, responsável e FINALIZAR.
     Finalizar grava o momento REAL do clique, gerado no servidor (finalizada_em/finalizada_por); a data agendada
     não muda. "Editar" abre o diálogo completo de sempre. */
  const painel = { el: null, v: null, ancora: null, finalizou: false };
  window.addEventListener("hashchange", () => fecharPainel());

  const momentoBR = (s) => (s && s.length >= 16 ? `${dataBR(s.slice(0, 10))} às ${s.slice(11, 16)}` : "");

  function fecharPainel() {
    if (painel.el) painel.el.remove();
    painel.el = painel.v = painel.ancora = null; painel.finalizou = false;
    document.removeEventListener("pointerdown", foraDoPainel, true);
    document.removeEventListener("keydown", escPainel, true);
    window.removeEventListener("resize", fecharPainel);
  }
  function foraDoPainel(e) { if (painel.el && !painel.el.contains(e.target) && !(painel.ancora && painel.ancora.contains(e.target))) fecharPainel(); }
  function escPainel(e) { if (e.key === "Escape") fecharPainel(); }

  function htmlPainel(v) {
    const fin = v.status === "realizada";
    const quando = fin ? (v.finalizada_em
      ? `Finalizada em <b>${esc(momentoBR(v.finalizada_em))}</b>${v.finalizada_por ? ` por ${esc(v.finalizada_por)}` : ""}`
      : `Finalizada em <b>${esc(dataBR(v.realizada_em))}</b>`) : "";
    const end = v.tipo === "presencial" && v.endereco;
    return `<div class="tp-cab"><span class="tp-tipo">${tipoTag(v)} ${esc(v.tipo_rotulo || rotuloTipo(v.tipo))}</span>
        ${statusPill(v)}<button type="button" class="tp-fechar" data-tp-fechar aria-label="Fechar">×</button></div>
      <dl class="tp-info">
        <dt>${ICO.cal}<span class="sr-only">Agendada para</span></dt><dd>${esc(dataBR(v.data))}${v.hora ? ` às ${esc(v.hora)}` : " (sem horário)"}</dd>
        <dt><span aria-hidden="true">▦</span><span class="sr-only">Cliente</span></dt><dd><a href="#cliente/${v.cliente_id}" data-tp-cliente>${esc(v.cliente_nome)}</a></dd>
        <dt>${ICO.user}<span class="sr-only">Responsável</span></dt><dd>${esc(v.vendedor || "Sem responsável")}</dd>
        ${end ? `<dt>${ICO.nav}<span class="sr-only">Endereço</span></dt><dd class="tp-end">${esc(v.endereco.texto || "Sem endereço no cadastro")}
          ${v.status === "agendada" ? `<div class="tp-waze">${wazeBotao(v)}</div>` : ""}</dd>` : ""}
      </dl>
      ${quando ? `<p class="tp-fim">${ICO.check}<span>${quando}</span></p>` : ""}
      ${v.observacoes ? `<p class="tp-obs">${esc(v.observacoes)}</p>` : ""}
      <div class="tp-acoes">
        <button type="button" class="btn btn-sm" data-tp-editar>${fin ? "Ver detalhes" : "Editar"}</button>
        ${v.status === "agendada" ? `<button type="button" class="btn btn-primary btn-sm" data-tp-finalizar>Finalizar</button>` : ""}
      </div>
      <p class="err tp-erro" role="alert"></p>`;
  }

  function posicionarPainel() {
    const el = painel.el, a = painel.ancora;
    if (!el) return;
    if (window.innerWidth < 600 || !a || !a.isConnected) { el.classList.add("tp-baixo"); el.style.left = el.style.top = ""; return; }
    el.classList.remove("tp-baixo");
    const r = a.getBoundingClientRect(), w = el.offsetWidth, h = el.offsetHeight, m = 8;
    let x = r.right + m;
    if (x + w > window.innerWidth - m) x = r.left - w - m;             // sem espaço à direita: à esquerda
    if (x < m) x = Math.min(Math.max(m, r.left), window.innerWidth - w - m);
    let y = r.top;
    if (y + h > window.innerHeight - m) y = Math.max(m, window.innerHeight - h - m);
    el.style.left = `${Math.round(x)}px`; el.style.top = `${Math.round(y)}px`;
  }

  function abrirPainel(v, ancora) {
    if (painel.v && painel.v.id === v.id && painel.el) { fecharPainel(); return; }
    fecharPainel();
    const el = document.createElement("div");
    el.className = "tarefa-painel"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", `Tarefa: ${v.cliente_nome}`);
    Object.assign(painel, { el, v, ancora });
    el.innerHTML = htmlPainel(v);
    document.body.appendChild(el);
    posicionarPainel();
    el.addEventListener("click", onPainel);
    document.addEventListener("pointerdown", foraDoPainel, true);
    document.addEventListener("keydown", escPainel, true);
    window.addEventListener("resize", fecharPainel);
    (el.querySelector("[data-tp-finalizar]") || el.querySelector("[data-tp-fechar]")).focus();
  }

  async function onPainel(e) {
    const v = painel.v;
    if (!v) return;
    if (e.target.closest("[data-tp-fechar]")) { fecharPainel(); return; }
    if (e.target.closest("[data-tp-cliente], .btn-waze, .aviso-endereco")) { setTimeout(fecharPainel, 0); return; }
    if (e.target.closest("[data-tp-editar]")) { fecharPainel(); editarVisita(v.id, null, v); return; }
    const btn = e.target.closest("[data-tp-finalizar]");
    if (!btn || btn.disabled) return;
    btn.disabled = true; btn.textContent = "Finalizando…";
    painel.el.querySelector(".tp-erro").textContent = "";
    try {
      // o horário NÃO vai do navegador: o servidor grava o instante em que recebe o pedido
      const d = await api(`/api/visitas/${v.id}`, { method: "PUT", json: { status: "realizada" } });
      const nova = d.visita;
      vencerCache((u) => u.startsWith("/api/visitas") || u.startsWith("/api/inicio") || u.startsWith("/api/painel"));
      for (const lista of [cal.visitas, cal.lista]) { const i = lista.findIndex((x) => x.id === nova.id); if (i >= 0) lista[i] = { ...lista[i], ...nova }; }
      toast(`${nova.tipo === "presencial" ? "Visita" : "Tarefa"} finalizada em ${momentoBR(nova.finalizada_em) || dataBR(nova.realizada_em)}.`
        + (nova.tipo === "presencial" ? " Última visita do cliente atualizada." : ""));
      if (painel.v && painel.v.id === nova.id) {             // painel ainda aberto: mostra como ficou gravado
        painel.v = { ...v, ...nova };
        painel.el.innerHTML = htmlPainel(painel.v);
      }
      if (painel.v && painel.v.id === nova.id) painel.finalizou = true;   // filtro Agendada: o chip some, o painel fica
      renderCorpo();
      carregarVisitas();          // confere com o banco (filtro Agendada: a tarefa sai; Realizada: entra)
    } catch (err) {
      if (painel.el && painel.v && painel.v.id === v.id) {
        painel.el.querySelector(".tp-erro").textContent = err.message;
        btn.disabled = false; btn.textContent = "Finalizar";
      } else toast(`A tarefa não foi finalizada: ${err.message}`, "error");
    }
  }

  /* --------------------------------------------------------------- alertas */
  function renderAlertas() {
    const box = $("#cal-alertas");
    if (!box) return;
    const a = cal.alertas;
    if (!a) { box.innerHTML = ""; return; }
    const card = (chave, n, rotulo, cls, ajuda) => `<button type="button" class="cal-alerta ${cls}${cal.alertaAberto === chave ? " aberto" : ""}" data-alerta="${chave}" aria-expanded="${cal.alertaAberto === chave}">
      <b>${n.toLocaleString("pt-BR")}</b><span>${rotulo}</span><small>${ajuda}</small></button>`;
    const semCfg = a.meses_sem_visita ? `sem visita há mais de ${a.meses_sem_visita} mês(es)` : "configure em Configurações";
    box.innerHTML = `<div class="cal-alertas-grade">
      ${card("proximas", a.total_proximas, "Tarefas próximas", "info", `nos próximos ${a.dias_proximas} dia(s)`)}
      ${card("atrasadas", a.total_atrasadas, "Tarefas atrasadas", a.total_atrasadas ? "alerta" : "", "agendadas com data passada")}
      ${card("sem_visita", a.sem_visita.length, "Clientes sem visita há muito tempo", a.sem_visita.length ? "aviso" : "", semCfg)}
      ${card("fora_intervalo", a.total_fora_intervalo, "A+ e A fora do intervalo", a.total_fora_intervalo ? "alerta" : "",
        a.regras_configuradas ? "visita presencial prevista e não realizada" : "configure as regras em Configurações")}
    </div>${cal.alertaAberto ? htmlAlerta(cal.alertaAberto) : ""}`;
  }

  function htmlAlerta(chave) {
    const a = cal.alertas;
    if (chave === "proximas" || chave === "atrasadas") {
      const itens = a[chave];
      const total = chave === "proximas" ? a.total_proximas : a.total_atrasadas;
      return `<div class="card cal-alerta-lista">${itens.length ? `<div class="preview-table"><table class="cal-tabela">${cabec(true)}<tbody>${itens.map((v) => linhaVisita(v, true)).join("")}</tbody></table></div>
        ${total > itens.length ? `<p class="help">Exibindo ${itens.length} de ${total}. Use a lista de tarefas com filtros para ver todas.</p>` : ""}`
        : `<p class="muted cal-vazio">Nada a mostrar.</p>`}</div>`;
    }
    const itens = chave === "sem_visita" ? a.sem_visita : a.fora_intervalo;
    return `<div class="card cal-alerta-lista">${itens.length ? `<div class="preview-table"><table class="cal-tabela"><thead><tr><th>Cliente</th><th>Curva</th><th>Região</th><th>Vendedor</th><th>Última visita realizada</th>${chave === "fora_intervalo" ? "<th>Visita prevista em</th>" : ""}<th></th></tr></thead><tbody>
      ${itens.map((c) => `<tr><td><b>${esc(c.nome)}</b><div class="muted">${esc(c.codigo)}</div></td><td>${curvaBadge(c.curva_atual)}</td><td>${esc(c.regiao1 || "—")}</td><td>${esc(c.vendedor || "—")}</td>
        <td>${c.ultima_visita_realizada ? esc(dataBR(c.ultima_visita_realizada)) : `<span class="muted">nunca visitado</span>`}</td>
        ${chave === "fora_intervalo" ? `<td>${esc(mesBR(c.mes_esperado))}</td>` : ""}
        <td><button type="button" class="btn btn-sm" data-agendar-cliente="${c.cliente_id}" data-nome="${esc(c.nome)}" data-vendedor="${esc(c.vendedor || "")}">Agendar</button></td></tr>`).join("")}
      </tbody></table></div>${chave === "fora_intervalo" && a.total_fora_intervalo > itens.length ? `<p class="help">Exibindo ${itens.length} de ${a.total_fora_intervalo}.</p>` : ""}`
      : `<p class="muted cal-vazio">Nada a mostrar.</p>`}</div>`;
  }

  function onAlertas(e) {
    if (e.target.closest(".btn-waze, .aviso-endereco")) return;     // abre o Waze/cliente sem abrir a tarefa
    const ag = e.target.closest("[data-agendar-cliente]");
    if (ag) {
      abrirVisita({ cliente: { id: +ag.dataset.agendarCliente, nome: ag.dataset.nome, vendedor: ag.dataset.vendedor },
        data: cal.hoje || iso(new Date()) });
      return;
    }
    const vis = e.target.closest("[data-visita]");
    if (vis) { editarVisita(+vis.dataset.visita); return; }
    const b = e.target.closest("[data-alerta]");
    if (b) { cal.alertaAberto = cal.alertaAberto === b.dataset.alerta ? null : b.dataset.alerta; renderAlertas(); }
  }

  /* --------------------------------------------------------------- cadastro/edição de tarefa */
  const form = { id: null, cliente: null, visita: null, aoSalvar: null, extras: [] };
  const emGravacao = new Set();      // tarefas com salvamento otimista em andamento (ver salvarVisita)

  function erroCampo(nome, msg) {
    const el = $(`#vis-err-${nome}`);
    if (el) el.textContent = msg || "";
  }

  function abrirVisita({ cliente = null, data = null, aoSalvar = null, tipo = "presencial", negocio = null } = {}) {
    form.id = null; form.cliente = cliente; form.visita = null; form.aoSalvar = aoSalvar;
    preencherForm({ data: data || cal.hoje || iso(new Date()), hora: "", vendedor: cliente ? cliente.vendedor || "" : "",
      observacoes: "", status: "agendada", tipo, negocio_id: negocio ? negocio.id : null, negocio_titulo: negocio ? negocio.titulo : null });
  }

  async function editarVisita(id, aoSalvar = null, conhecida = null) {
    if (emGravacao.has(id)) { toast("Esta tarefa ainda está sendo salva. Aguarde um instante."); return; }
    const v = conhecida || cal.visitas.concat(tk.lista, (cal.alertas && cal.alertas.proximas) || [], (cal.alertas && cal.alertas.atrasadas) || [],
      form.extras || []).find((x) => x.id === id);
    if (!v) { toast("Tarefa não encontrada. Atualize a tela.", "error"); return; }
    form.id = id; form.visita = v; form.aoSalvar = aoSalvar;
    form.cliente = { id: v.cliente_id, nome: v.cliente_nome, codigo: v.codigo };
    preencherForm(v);
  }

  function preencherForm(v) {
    const dlg = $("#dlg-visita");
    form.sessao = (form.sessao || 0) + 1;      // cada abertura do diálogo é uma sessão nova (ver salvarVisita)
    const realizada = form.visita && form.visita.status === "realizada";
    if (!Object.keys(cal.tipos).length) {      // nomes dos tipos personalizados: só quando o diálogo é usado
      api("/api/configuracoes/visitas", { cache: 60000 }).then((c) => {
        cal.tipos = c.tipos || {};
        $$("#vis-tipo option").forEach((o) => { o.textContent = `${TIPOS[o.value].simbolo} ${rotuloTipo(o.value)}`; });
      }).catch(() => {});
    }
    $("#vis-titulo").textContent = form.id ? (realizada ? "Tarefa realizada" : "Editar tarefa") : "Nova tarefa";
    ["cliente_id", "tipo", "data", "hora", "vendedor", "status", "observacoes", "realizada_em"].forEach((k) => erroCampo(k, ""));
    $("#vis-busca").value = "";
    $("#vis-resultados").innerHTML = "";
    renderClienteEscolhido();
    $("#vis-busca-box").hidden = !!form.id || !!form.cliente;
    $$("#vis-tipo option").forEach((o) => { o.textContent = `${TIPOS[o.value].simbolo} ${rotuloTipo(o.value)}`; });
    $("#vis-tipo").value = v.tipo || "presencial";
    renderEnderecoModal();
    $("#vis-data").value = v.data || "";
    $("#vis-hora").value = v.hora || "";
    $("#vis-vendedor").value = v.vendedor || "";
    preencherEtapas(v);
    carregarHistorico(form.id);
    $("#vis-obs").value = v.observacoes || "";
    preencherNegocios(v.negocio_id || null, v.negocio_titulo);
    $("#vis-realizada-em").value = "";
    $("#vis-vendedores").innerHTML = vendedores().map((x) => `<option value="${esc(x)}">`).join("");
    for (const id of ["vis-tipo", "vis-data", "vis-hora", "vis-vendedor", "vis-status"]) $(`#${id}`).disabled = realizada;
    const desc = cal.tipos[v.tipo || "presencial"] && cal.tipos[v.tipo || "presencial"].descricao;
    $("#vis-aviso").innerHTML = realizada
      ? `<div class="notice info">Realizada em <b>${esc(dataBR(form.visita.realizada_em))}</b>. O histórico é preservado: só as observações podem ser completadas.</div>`
      : form.visita && form.visita.origem === "automatica" && !form.visita.ajustada
        ? `<div class="notice info">Gerada automaticamente pela regra de ${esc(mesBR(form.visita.competencia))} (curva ${esc(form.visita.curva || "")}${form.visita.regiao1 ? `, ${esc(form.visita.regiao1)}` : ""}). Se você alterar tipo, data, horário ou vendedor, o sistema não a altera mais.</div>`
        : "";
    if (desc && !realizada) $("#vis-aviso").insertAdjacentHTML("beforeend", `<p class="help">${esc(desc)}</p>`);
    syncRealizada();
    dlg.showModal();
    (form.cliente ? $("#vis-data") : $("#vis-busca")).focus();
  }

  function renderClienteEscolhido() {
    const box = $("#vis-cliente");
    if (!form.cliente) { box.innerHTML = `<span class="muted">Nenhum cliente selecionado.</span>`; return; }
    box.innerHTML = `<b>${esc(form.cliente.nome)}</b>${form.cliente.codigo ? ` <span class="muted">· ${esc(form.cliente.codigo)}</span>` : ""}
      ${form.id ? "" : `<button type="button" class="link" id="vis-trocar">Trocar cliente</button>`}
      <div id="vis-endereco"></div>`;
    renderEnderecoModal();
    const trocar = $("#vis-trocar");
    if (trocar) trocar.addEventListener("click", () => { form.cliente = null; renderClienteEscolhido(); $("#vis-busca-box").hidden = false; $("#vis-busca").focus(); });
  }

  /* Modal da tarefa: endereço do cadastro + Abrir no Waze, logo abaixo do cliente (só Visita presencial).
     Segue o tipo escolhido no próprio modal: trocar para WhatsApp/HOMIO esconde o botão. */
  function renderEnderecoModal() {
    const box = $("#vis-endereco");
    if (!box) return;
    const v = form.visita;
    const tipo = $("#vis-tipo").value || (v && v.tipo);
    if (!v || !v.endereco || tipo !== "presencial") { box.innerHTML = ""; return; }
    box.innerHTML = `<div class="vis-endereco"><span>${esc(v.endereco.texto || "Sem endereço no cadastro")}</span>
      ${wazeBotao({ ...v, tipo: "presencial" })}</div>`;
  }

  /* Oportunidade (Negócios) da tarefa: só as do MESMO cliente (o servidor confere). Lista buscada ao abrir o diálogo
     ou ao escolher o cliente; a tarefa só guarda o vínculo, a etapa do negócio não muda. */
  async function preencherNegocios(atual, tituloAtual) {
    const sel = $("#vis-negocio");
    erroCampo("negocio_id", "");
    const opcao = (id, t) => `<option value="${id}"${id === atual ? " selected" : ""}>${esc(t)}</option>`;
    sel.innerHTML = `<option value="">Nenhuma</option>${atual ? opcao(atual, tituloAtual || "Oportunidade ligada") : ""}`;
    sel.value = atual ? String(atual) : "";
    const cid = form.cliente && form.cliente.id;
    sel.disabled = !cid;
    if (!cid) return;
    const sessao = form.sessao;
    try {
      const d = await api(`/api/negocios?cliente_id=${cid}`, { cache: 30000 });
      if (form.sessao !== sessao || !form.cliente || form.cliente.id !== cid) return;
      const lista = d.colunas.flatMap((c) => c.negocios.map((x) => ({ ...x, col: c.nome })));
      if (atual && !lista.some((x) => x.id === atual)) lista.unshift({ id: atual, titulo: tituloAtual || "Oportunidade ligada", col: "" });
      const escolhido = sel.value;
      sel.innerHTML = `<option value="">Nenhuma</option>${lista.map((x) => `<option value="${x.id}">${esc(x.titulo)}${x.col ? ` · ${esc(x.col)}` : ""}</option>`).join("")}`;
      sel.value = escolhido;
      $("#vis-negocio-ajuda").textContent = lista.length
        ? "Opcional: ligue a tarefa a uma oportunidade deste cliente. A etapa do negócio não muda."
        : "Este cliente não tem oportunidades em Negócios.";
    } catch { /* sem a lista, o vínculo atual continua como está */ }
  }

  /* Etapa da tarefa = colunas do quadro (o status vem do tipo da coluna). Sem as colunas carregadas, usa os status. */
  function preencherEtapas(v) {
    const sel = $("#vis-status");
    const cols = quadro.cfg && quadro.cfg.colunas;
    if (!cols) {
      sel.innerHTML = Object.entries(STATUS).map(([k, r]) => `<option value="${k}">${r}</option>`).join("");
      sel.value = v.status || "agendada";
      garantirQuadroCfg().then(() => { if ($("#dlg-visita").open && !sel.dataset.mexeu) preencherEtapas(v); }).catch(() => {});
      return;
    }
    const st = (c) => ({ aberta: "agendada", concluida: "realizada", cancelada: "cancelada", nao_realizada: "nao_realizada" })[c.tipo];
    sel.innerHTML = cols.map((c) => `<option value="${esc(c.id)}" data-status="${st(c)}">${esc(c.nome)}</option>`).join("");
    const entrada = cols.find((c) => c.tipo === "aberta" && c.entrada) || cols.find((c) => c.tipo === "aberta");
    sel.value = v.etapa_id && cols.some((c) => c.id === v.etapa_id) ? v.etapa_id : (v.status && v.status !== "agendada"
      ? (cols.find((c) => st(c) === v.status && c.entrada) || cols.find((c) => st(c) === v.status) || entrada).id : entrada.id);
    delete sel.dataset.mexeu;
    syncRealizada();
  }

  /* Histórico de mudanças de etapa/status (data e usuário), carregado só ao abrir uma tarefa existente. */
  async function carregarHistorico(id) {
    const box = $("#vis-historico");
    box.hidden = true; box.innerHTML = "";
    if (!id) return;
    try {
      const { historico } = await api(`/api/visitas/${id}/historico`);
      if (form.id !== id || !historico.length) return;
      const quando = (s) => `${dataBR(s.slice(0, 10))} ${s.slice(11, 16)}`;
      box.innerHTML = `<label>Histórico de etapas</label><ul class="vis-hist">${historico.map((h) => `<li>
        <span class="muted">${esc(quando(h.alterado_em))}</span> ${esc(h.etapa_anterior || STATUS[h.status_anterior] || "—")} → <b>${esc(h.etapa_nova || STATUS[h.status_novo] || h.status_novo)}</b>
        <span class="muted">· ${esc(h.usuario || "usuário não identificado")}</span></li>`).join("")}</ul>`;
      box.hidden = false;
    } catch { /* histórico é complementar: a tarefa continua editável */ }
  }

  const statusEscolhido = () => { const o = $("#vis-status").selectedOptions[0]; return o ? (o.dataset.status || o.value) : "agendada"; };

  function syncRealizada() {
    const st = statusEscolhido();
    const jaRealizada = form.visita && form.visita.status === "realizada";
    $("#vis-realizada-box").hidden = st !== "realizada" || jaRealizada;
  }

  const buscarClientes = debounce(async (texto) => {
    if (texto.trim().length < 2) { $("#vis-resultados").innerHTML = ""; return; }
    try {
      const d = await api(`/api/clientes?${new URLSearchParams({ q: texto, por_pagina: 10, ordem: "nome" })}`);
      $("#vis-resultados").innerHTML = d.clientes.length ? d.clientes.map((c) =>
        `<button type="button" class="vis-res" data-id="${c.id}" data-nome="${esc(c.nome)}" data-codigo="${esc(c.codigo)}" data-vendedor="${esc(c.vendedor || "")}">
          <b>${esc(c.nome)}</b> <span class="muted">${esc(c.codigo)}${c.cidade ? ` · ${esc(c.cidade)}` : ""}${c.regiao1 ? ` · ${esc(c.regiao1)}` : ""}</span> ${c.classificacao ? badge(c.classificacao) : ""}</button>`).join("")
        : `<p class="muted">Nenhum cliente encontrado.</p>`;
    } catch (err) { toast(err.message, "error"); }
  }, 250);

  async function salvarVisita(e) {
    e.preventDefault();
    if (!$("#dlg-visita").open) return;        // diálogo já fechado (salvamento em andamento): não envia de novo
    const corpo = { tipo: $("#vis-tipo").value, data: $("#vis-data").value, hora: $("#vis-hora").value,
      vendedor: $("#vis-vendedor").value, status: statusEscolhido(), observacoes: $("#vis-obs").value,
      negocio_id: $("#vis-negocio").value ? +$("#vis-negocio").value : null };
    const opt = $("#vis-status").selectedOptions[0];
    if (opt && opt.dataset.status && !(form.visita && form.visita.status === "realizada")) corpo.etapa = opt.value;
    if ($("#vis-realizada-em").value && !$("#vis-realizada-box").hidden) corpo.realizada_em = $("#vis-realizada-em").value;
    if (!form.id) {
      if (!form.cliente) { erroCampo("cliente_id", "Selecione um cliente cadastrado."); $("#vis-busca").focus(); return; }
      corpo.cliente_id = form.cliente.id;
    }
    const btn = $("#vis-salvar");
    if (form.salvando) return;                 // Enter + clique, clique duplo: uma gravação só
    // o que vale para ESTE salvamento (o usuário pode abrir outra tarefa enquanto ele termina)
    const ctx = { id: form.id, visita: form.visita, aoSalvar: form.aoSalvar, sessao: form.sessao };
    // Tarefas: editar uma tarefa fecha o diálogo na hora e o cartão fica "salvando" até o servidor confirmar.
    // Se a gravação falhar, o cartão volta ao normal e o diálogo reabre com o que foi digitado e o erro.
    const otimista = !!(ctx.id && !$("#view-tasks").hidden && !ctx.aoSalvar);
    const cartaoEl = () => $(`.tarefa[data-tarefa="${ctx.id}"]`);
    form.salvando = true;
    btn.disabled = true;
    const rotulo = btn.textContent;
    btn.textContent = "Salvando…";
    if (otimista) { emGravacao.add(ctx.id); $("#dlg-visita").close(); cartaoEl()?.classList.add("salvando"); form.salvando = false; btn.disabled = false; btn.textContent = rotulo; }
    try {
      // o resumo do cliente (histórico inteiro) só é pedido pela ficha do cliente, que o mostra
      const resumo = ctx.aoSalvar && ctx.aoSalvar.resumo ? "?resumo=1" : "";
      const d = await api((ctx.id ? `/api/visitas/${ctx.id}` : "/api/visitas") + resumo, { method: ctx.id ? "PUT" : "POST", json: corpo });
      if (!otimista) $("#dlg-visita").close();
      const concluiu = corpo.status === "realizada" && !(ctx.visita && ctx.visita.status === "realizada");
      let msg = ctx.id ? "Tarefa salva." : "Tarefa agendada.";
      if (concluiu) msg = corpo.tipo === "presencial" ? "Visita realizada. Última visita do cliente atualizada." : "Tarefa realizada (registrada no histórico).";
      toast(msg);
      if (ctx.aoSalvar) ctx.aoSalvar(d);
      if (!$("#view-calendar").hidden) recarregar();
      else if (!$("#view-tasks").hidden && ctx.id) aplicarSalva(d.visita);   // só o que mudou
      if (otimista) cartaoEl()?.classList.remove("salvando");
      else if (!ctx.aoSalvar) recarregarTelaAtual();     // Tarefas (nova), Início, perfil (cache já vencido)
    } catch (err) {
      if (otimista) {
        cartaoEl()?.classList.remove("salvando");
        const dlg = $("#dlg-visita");
        if (form.sessao === ctx.sessao && !dlg.open) {   // nada novo aberto: o diálogo volta com o que foi digitado
          dlg.showModal();
        } else {
          toast(`A tarefa não foi salva: ${err.message}`, "error");
          return;
        }
      }
      for (const [k, m] of Object.entries(err.fields || {})) erroCampo(k, m);
      toast(err.message, "error");
    } finally {
      emGravacao.delete(ctx.id);
      if (!otimista) { form.salvando = false; btn.disabled = false; btn.textContent = rotulo; }
    }
  }

  let ligado = false;
  function wireDialogo() {
    const dlg = $("#dlg-visita");
    if (!dlg || ligado) return;
    ligado = true;
    $("#form-visita").addEventListener("submit", salvarVisita);
    $("#vis-status").addEventListener("change", () => { $("#vis-status").dataset.mexeu = "1"; syncRealizada(); });
    $("#vis-busca").addEventListener("input", (e) => buscarClientes(e.target.value));
    $("#vis-tipo").addEventListener("change", renderEnderecoModal);
    $("#vis-resultados").addEventListener("click", (e) => {
      const b = e.target.closest(".vis-res");
      if (!b) return;
      form.cliente = { id: +b.dataset.id, nome: b.dataset.nome, codigo: b.dataset.codigo, vendedor: b.dataset.vendedor };
      if (!$("#vis-vendedor").value && b.dataset.vendedor) $("#vis-vendedor").value = b.dataset.vendedor;
      erroCampo("cliente_id", "");
      $("#vis-busca-box").hidden = true;
      renderClienteEscolhido();
      preencherNegocios(null);
      $("#vis-data").focus();
    });
    dlg.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => dlg.close()));
  }

  /* --------------------------------------------------------------- ficha do cliente */
  function renderVisitasFicha(cliente) {
    const box = $("#visitas-box");
    if (!box) return;
    if (!cliente || !cliente.visitas) { box.hidden = true; box.innerHTML = ""; return; }
    const r = cliente.visitas;
    form.extras = r.historico;
    box.hidden = false;
    const prox = r.proxima_visita;
    const outra = r.proxima_tarefa && (!prox || r.proxima_tarefa.id !== prox.id) ? r.proxima_tarefa : null;
    const freq = r.regras.length ? r.regras.map((g) => `${g.simbolo} ${esc(g.rotulo)}: ${esc(g.meses_rotulo)}`).join("<br>")
      : !r.curva_atual ? "sem curva no mês de referência" : !r.regiao1 ? "cliente sem região" : `nenhuma regra para ${esc(r.regiao1)} / ${esc(r.curva_atual)}`;
    box.innerHTML = `<h3>Visitas e tarefas</h3>
      <div class="vis-resumo">
        <div><span>Última visita realizada</span><b>${esc(dataBR(r.ultima_visita_realizada))}</b>${r.fora_do_intervalo ? `<small class="vis-fora">fora do intervalo (visita prevista em ${esc(mesBR(r.mes_esperado))})</small>` : ""}</div>
        <div><span>Próxima visita agendada</span><b>${prox ? `${esc(dataBR(prox.data))}${prox.hora ? ` ${esc(prox.hora)}` : ""}${prox.origem === "automatica" ? ` <small class="muted">(automática)</small>` : ""}` : "—"}</b>
          ${outra ? `<small class="muted">próxima tarefa: ${tipoTag(outra)} ${esc(dataBR(outra.data))}</small>` : ""}</div>
        <div><span>Curva atual · Região</span><b>${curvaBadge(r.curva_atual)} ${esc(r.regiao1 || "sem região")}</b></div>
        <div class="vis-freq"><span>Frequência configurada</span><b>${freq}</b></div>
        <div class="vis-resumo-acao"><button type="button" class="btn btn-sm btn-primary" id="vis-agendar-ficha">Agendar tarefa</button></div>
      </div>
      ${r.historico.length ? `<table><thead><tr><th>Data</th><th>Tipo</th><th>Vendedor</th><th>Status</th><th>Observações</th><th></th></tr></thead><tbody>
        ${r.historico.map((v) => `<tr><td>${esc(dataBR(v.data))}${v.hora ? ` <span class="muted">${esc(v.hora)}</span>` : ""}
          ${v.realizada_em && v.realizada_em !== v.data ? `<div class="muted">realizada em ${esc(dataBR(v.realizada_em))}</div>` : ""}</td>
          <td>${tipoTag(v)} ${esc(v.tipo_rotulo)}</td>
          <td>${esc(v.vendedor || "—")}</td><td>${statusPill(v)}${v.origem === "automatica" ? `<div class="muted">automática</div>` : ""}</td>
          <td class="obs">${esc(v.observacoes || "")}</td>
          <td><button type="button" class="link" data-vis-ficha="${v.id}">${v.status === "realizada" ? "Ver" : "Editar"}</button></td></tr>`).join("")}
      </tbody></table>` : `<p class="muted vis-sem">Nenhuma tarefa registrada.</p>`}`;
    const atualizar = (d) => renderVisitasFicha({ ...cliente, visitas: d.cliente });
    atualizar.resumo = true;
    $("#vis-agendar-ficha").addEventListener("click", () => abrirVisita({
      cliente: { id: cliente.id || clientForm.id, nome: cliente.nome || $("#client-title").textContent, codigo: cliente.codigo, vendedor: cliente.vendedor },
      aoSalvar: atualizar }));
    box.querySelectorAll("[data-vis-ficha]").forEach((b) => b.addEventListener("click", () => editarVisita(+b.dataset.visFicha, atualizar)));
  }

  /* --------------------------------------------------------------- configuração (regras por meses) */
  let cfgAtual = null;

  async function loadAgendaConfig() {
    const box = $("#agenda-body");
    if (!box) return;
    try { renderAgendaConfig(await api("/api/configuracoes/visitas", { cache: 30000 })); }
    catch (err) { box.innerHTML = `<div class="notice">${esc(err.message)}</div>`; }
  }

  function regioes() {
    return (state.meta && state.meta.perfil && state.meta.perfil.regioes1_cep) || [];
  }

  function linhaRegra(r, i, erro) {
    const sel = (opts, val, cls, rot) => `<select class="${cls}" aria-label="${rot}">${opts.map(([v, t]) => `<option value="${esc(v)}"${v === val ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
    return `<tr data-regra="${i}">
      <td><input class="rg-regiao" list="ag-regioes" value="${esc(r.regiao1 || "")}" maxlength="100" aria-label="Região"></td>
      <td>${sel(CURVAS.map((c) => [c, c]), r.curva, "rg-curva", "Curva")}</td>
      <td>${sel(Object.keys(TIPOS).map((t) => [t, `${TIPOS[t].simbolo} ${rotuloTipo(t)}`]), r.tipo, "rg-tipo", "Tipo de tarefa")}</td>
      ${MESES_ABREV.map((m, k) => `<td class="rg-mes"><input type="checkbox" class="rg-m" value="${k + 1}" aria-label="${m}"${(r.meses || []).includes(k + 1) ? " checked" : ""}></td>`).join("")}
      <td><button type="button" class="link danger" data-rg-remover="${i}" aria-label="Remover regra">Remover</button></td>
    </tr>${erro ? `<tr class="rg-erro"><td colspan="16"><small class="err">${esc(erro)}</small></td></tr>` : ""}`;
  }

  function renderAgendaConfig(c, erros = {}) {
    cfgAtual = c;
    cal.tipos = c.tipos || cal.tipos;
    const campo = (id, rotulo, valor, ajuda, err) => `<div class="field"><label for="${id}">${rotulo}</label>
      <input id="${id}" inputmode="numeric" value="${valor ?? ""}" placeholder="não definido" maxlength="3">
      ${ajuda ? `<small class="help">${ajuda}</small>` : ""}<small class="err">${esc(err || "")}</small></div>`;
    $("#agenda-body").innerHTML = `<form id="agenda-form" novalidate>
      <p class="muted">${c.regras_oficiais ? "Usando a <b>tabela oficial da Zona Leste</b>. As demais regiões não têm regra até você incluir." : `${c.regras.length} regra(s) configurada(s).`}
        Só os meses marcados recebem tarefa; meses sem marcação ficam vazios.</p>
      <datalist id="ag-regioes">${regioes().map((r) => `<option value="${esc(r)}">`).join("")}</datalist>
      <div class="preview-table"><table class="agenda-regras"><thead><tr><th>Região</th><th>Curva</th><th>Tipo</th>
        ${MESES_ABREV.map((m) => `<th class="rg-mes">${m}</th>`).join("")}<th></th></tr></thead>
        <tbody>${c.regras.map((r, i) => linhaRegra(r, i, erros[`regra.${i}`])).join("")}</tbody></table></div>
      ${erros.regras ? `<small class="err">${esc(erros.regras)}</small>` : ""}
      <button type="button" class="btn btn-sm" id="ag-nova-regra">Adicionar regra</button>
      <h3 class="agenda-sub">Tipos de tarefa</h3>
      <p class="help">O sistema não presume o que é cada ação: ajuste o nome e descreva, se quiser.</p>
      <div class="agenda-grade">
        ${Object.keys(TIPOS).map((t) => `<div class="field"><label for="ag-tp-${t}">${TIPOS[t].simbolo} Nome</label>
          <input id="ag-tp-${t}" value="${esc(c.tipos[t].rotulo)}" maxlength="60"><small class="err">${esc(erros[`tipo.${t}.rotulo`] || "")}</small>
          <textarea id="ag-tpd-${t}" rows="2" maxlength="500" placeholder="Descrição (opcional)" aria-label="Descrição de ${esc(c.tipos[t].rotulo)}">${esc(c.tipos[t].descricao || "")}</textarea>
          <small class="err">${esc(erros[`tipo.${t}.descricao`] || "")}</small></div>`).join("")}
      </div>
      <h3 class="agenda-sub">Geração e alertas</h3>
      <div class="agenda-grade">
        ${campo("ag-dia-util", "Dia útil do mês da tarefa", c.dia_util, "1 = primeiro dia útil (seg–sex). Cada tarefa pode ser remarcada no calendário.", erros.dia_util)}
        ${campo("ag-horizonte", "Gerar com antecedência (meses)", c.horizonte_meses, "Meses à frente, a partir do mês atual.", erros.horizonte_meses)}
        ${campo("ag-dias", "Tarefas próximas (dias)", c.dias_proximas, "Destaque para as agendadas nos próximos dias.", erros.dias_proximas)}
        ${campo("ag-meses-sem", "Sem visita há (meses)", c.meses_sem_visita, "Alerta de cliente sem visita presencial há mais tempo (vazio = desligado).", erros.meses_sem_visita)}
      </div>
      <div class="curva-foot"><span class="muted">Ao salvar, as tarefas automáticas futuras ainda não tocadas seguem as regras novas. Realizadas, canceladas e ajustadas não mudam.</span>
        <button type="submit" class="btn btn-primary" id="agenda-salvar">Salvar regras</button></div></form>`;
    $("#agenda-form").addEventListener("submit", salvarAgendaConfig);
    $("#ag-nova-regra").addEventListener("click", () => {
      const atual = lerConfig();
      atual.regras.push({ regiao1: "", curva: "A+", tipo: "presencial", meses: [] });
      renderAgendaConfig({ ...cfgAtual, ...atual, regras_oficiais: false });
    });
    $("#agenda-body").querySelectorAll("[data-rg-remover]").forEach((b) => b.addEventListener("click", () => {
      const atual = lerConfig();
      atual.regras.splice(+b.dataset.rgRemover, 1);
      renderAgendaConfig({ ...cfgAtual, ...atual, regras_oficiais: false });
    }));
  }

  function lerConfig() {
    const v = (id) => $(`#${id}`).value.trim();
    const tipos = {};
    for (const t of Object.keys(TIPOS)) tipos[t] = { rotulo: v(`ag-tp-${t}`), descricao: v(`ag-tpd-${t}`) };
    const regras = $$("#agenda-body tr[data-regra]").map((tr) => ({
      regiao1: tr.querySelector(".rg-regiao").value.trim(), curva: tr.querySelector(".rg-curva").value,
      tipo: tr.querySelector(".rg-tipo").value, meses: [...tr.querySelectorAll(".rg-m:checked")].map((c) => +c.value) }));
    return { tipos: { ...cfgAtual.tipos, ...Object.fromEntries(Object.entries(tipos).map(([k, t]) => [k, { ...cfgAtual.tipos[k], ...t }])) },
      regras, dia_util: v("ag-dia-util"), horizonte_meses: v("ag-horizonte"), dias_proximas: v("ag-dias"), meses_sem_visita: v("ag-meses-sem") };
  }

  async function salvarAgendaConfig(e) {
    e.preventDefault();
    const corpo = lerConfig();
    $("#agenda-salvar").disabled = true;
    try {
      const d = await api("/api/configuracoes/visitas", { method: "PUT", json: corpo });
      renderAgendaConfig(d);
      toast(d.mensagem);
    } catch (err) {
      renderAgendaConfig({ ...cfgAtual, ...corpo, regras_oficiais: false }, err.fields || {});
      toast(err.message, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", wireDialogo);
  if (document.readyState !== "loading") wireDialogo();
  window.abrirCalendario = abrirCalendario;
  window.abrirVisita = abrirVisita;
  window.renderVisitasFicha = renderVisitasFicha;
  window.abrirTarefas = abrirTarefas;
  // depois de um envio ao Google, a tela aberta confere a situação de novo (busca só o que venceu, sem piscar)
  document.addEventListener("google-sincronizado", () => {
    if (!$("#view-calendar")?.hidden && $("#cal-corpo")) carregarVisitas();
    if (!$("#view-tasks")?.hidden && $("#tk-corpo")) carregarTarefas();
  });
  document.addEventListener("meta-carregada", () => {      // listas de responsáveis depois que os metadados chegam
    if ($("#tk-filtros")) renderFiltrosTarefas();
    const sel = $("#cal-vendedor");
    if (sel) sel.innerHTML = `<option value="">Todos os responsáveis</option>${vendedores().map((v) => `<option${v === cal.vendedor ? " selected" : ""}>${esc(v)}</option>`).join("")}`;
  });
  // peças reaproveitadas pelo Início e pelo perfil do cliente (telas.js)
  window.agenda = { abrirVisita, editarVisita, finalizar, cartao, tipoTag, statusPill, rotuloTipo, TIPOS, STATUS, dataBR, mesBR };
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-nova-tarefa]")) abrirVisita({});
  });
  window.loadAgendaConfig = loadAgendaConfig;
})();
