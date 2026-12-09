/* ==========================================================================
   Calendário — agenda de visitas (visão mês, dia e lista), alertas, cadastro de visita,
   frequência por curva (Configurações) e bloco de visitas na ficha do cliente.
   Tudo é gravado no banco (API /api/visitas); nada fica guardado no navegador.
   Usa os utilitários globais de app.js ($, $$, api, esc, toast, badge).
   ========================================================================== */
(() => {
  const DIAS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];
  const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
    "outubro", "novembro", "dezembro"];
  const STATUS = { agendada: "Agendada", realizada: "Realizada", cancelada: "Cancelada", nao_realizada: "Não realizada" };
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const deIso = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const dataBR = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)}` : "—");
  const diaLongo = (s) => { const d = deIso(s); return `${DIAS[d.getDay()]}, ${d.getDate()} de ${MESES[d.getMonth()]} de ${d.getFullYear()}`; };
  const curvaBadge = (c) => (c ? badge(c) : `<span class="badge cls-none">Sem curva</span>`);
  const statusPill = (v) => `<span class="vis-status st-${v.atrasada ? "atrasada" : v.status}">${v.atrasada ? "Atrasada" : esc(v.status_rotulo || STATUS[v.status])}</span>`;

  const cal = { vista: "mes", ref: null, dia: null, hoje: null, visitas: [], lista: [], alertas: null,
    vendedor: "", status: "", carregando: false, alertaAberto: null };

  /* --------------------------------------------------------------- carregamento */
  async function abrirCalendario() {
    if (!cal.ref) {
      const h = new Date();
      cal.ref = new Date(h.getFullYear(), h.getMonth(), 1);
      cal.dia = iso(h);
    }
    renderEsqueleto();
    await Promise.all([carregarVisitas(), carregarAlertas()]);
  }

  function intervaloVisivel() {
    if (cal.vista === "dia") return [cal.dia, cal.dia];
    const ini = new Date(cal.ref.getFullYear(), cal.ref.getMonth(), 1);
    const fim = new Date(cal.ref.getFullYear(), cal.ref.getMonth() + 1, 0);
    ini.setDate(ini.getDate() - ini.getDay());            // começa no domingo
    fim.setDate(fim.getDate() + (6 - fim.getDay()));       // termina no sábado
    return [iso(ini), iso(fim)];
  }

  async function carregarVisitas() {
    const qs = new URLSearchParams();
    if (cal.vendedor) qs.set("vendedor", cal.vendedor);
    try {
      if (cal.vista === "lista") {
        qs.set("status", cal.status || "agendada");
        const d = await api(`/api/visitas?${qs}`);
        cal.hoje = d.hoje; cal.lista = d.visitas;
      } else {
        const [de, ate] = intervaloVisivel();
        qs.set("de", de); qs.set("ate", ate);
        if (cal.status) qs.set("status", cal.status);
        const d = await api(`/api/visitas?${qs}`);
        cal.hoje = d.hoje; cal.visitas = d.visitas;
      }
    } catch (err) { toast(err.message, "error"); }
    renderCorpo();
  }

  async function carregarAlertas() {
    try { cal.alertas = await api("/api/visitas/alertas"); } catch (err) { cal.alertas = null; }
    renderAlertas();
  }

  const recarregar = () => Promise.all([carregarVisitas(), carregarAlertas()]);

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
            <button type="button" class="tab" data-vista="dia" role="tab">Dia</button>
            <button type="button" class="tab" data-vista="lista" role="tab">Lista de tarefas</button>
          </div>
          <div class="cal-filtros">
            <select id="cal-vendedor" aria-label="Filtrar por vendedor"><option value="">Todos os vendedores</option>
              ${vendedores().map((v) => `<option${v === cal.vendedor ? " selected" : ""}>${esc(v)}</option>`).join("")}</select>
            <select id="cal-status" aria-label="Filtrar por status"><option value="">Todos os status</option>
              ${Object.entries(STATUS).map(([k, r]) => `<option value="${k}"${k === cal.status ? " selected" : ""}>${r}</option>`).join("")}
              <option value="atrasada"${cal.status === "atrasada" ? " selected" : ""}>Atrasadas</option></select>
            <button type="button" class="btn btn-sm" data-cal="sincronizar" title="Gera as próximas visitas automáticas pela curva (nunca duplica)">Atualizar automáticas</button>
            <button type="button" class="btn btn-sm btn-primary" data-cal="nova">Nova visita</button>
          </div>
        </div>
        <div id="cal-corpo"></div>
      </section>`;
    $("#cal-vendedor").addEventListener("change", (e) => { cal.vendedor = e.target.value; recarregar(); });
    $("#cal-status").addEventListener("change", (e) => { cal.status = e.target.value; carregarVisitas(); });
    box.querySelector(".cal-toolbar").addEventListener("click", onToolbar);
    $("#cal-corpo").addEventListener("click", onCorpo);
    $("#cal-alertas").addEventListener("click", onAlertas);
  }

  function titulo() {
    if (cal.vista === "dia") return diaLongo(cal.dia);
    if (cal.vista === "lista") return cal.status === "atrasada" ? "Visitas atrasadas"
      : cal.status && cal.status !== "agendada" ? `Visitas: ${STATUS[cal.status]}` : "Visitas agendadas";
    return `${MESES[cal.ref.getMonth()][0].toUpperCase()}${MESES[cal.ref.getMonth()].slice(1)} de ${cal.ref.getFullYear()}`;
  }

  async function onToolbar(e) {
    const vista = e.target.closest("[data-vista]");
    if (vista) { cal.vista = vista.dataset.vista; carregarVisitas(); return; }
    const b = e.target.closest("[data-cal]");
    if (!b) return;
    const acao = b.dataset.cal;
    if (acao === "nova") { abrirVisita({ data: cal.vista === "dia" ? cal.dia : (cal.hoje || iso(new Date())) }); return; }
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
    } else if (cal.vista === "dia") {
      const d = deIso(cal.dia); d.setDate(d.getDate() + passo); cal.dia = iso(d);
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
    $$(".cal-vistas .tab").forEach((t) => { const on = t.dataset.vista === cal.vista; t.classList.toggle("active", on); t.setAttribute("aria-selected", on); });
    $$("[data-cal=anterior],[data-cal=proximo]").forEach((b) => { b.hidden = cal.vista === "lista"; });
    $("#cal-corpo").innerHTML = cal.vista === "mes" ? htmlMes() : cal.vista === "dia" ? htmlDia() : htmlLista();
  }

  function porDia() {
    const m = {};
    for (const v of cal.visitas) (m[v.data] = m[v.data] || []).push(v);
    return m;
  }

  function chip(v) {
    const cls = v.atrasada ? "atrasada" : v.status;
    return `<button type="button" class="cal-chip st-${cls}" data-visita="${v.id}" title="${esc(`${v.cliente_nome} · ${v.atrasada ? "Atrasada" : v.status_rotulo}${v.vendedor ? ` · ${v.vendedor}` : ""}`)}">
      ${v.hora ? `<b>${esc(v.hora)}</b> ` : ""}${esc(v.cliente_nome)}${v.origem === "automatica" ? ` <span class="auto" title="Agendada automaticamente pela curva">auto</span>` : ""}</button>`;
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
      cells += `<div class="cal-dia${fora ? " fora" : ""}${s === cal.hoje ? " hoje" : ""}${itens.length ? " tem" : ""}" data-dia="${s}" role="gridcell" tabindex="0" aria-label="${esc(diaLongo(s))}: ${itens.length} visita(s)">
        <div class="cal-dia-top"><span class="num">${d.getDate()}</span>
          <button type="button" class="cal-add" data-add="${s}" aria-label="Adicionar visita em ${esc(dataBR(s))}" title="Adicionar visita">+</button></div>
        ${itens.slice(0, 3).map(chip).join("")}
        ${itens.length > 3 ? `<button type="button" class="link cal-mais" data-ver-dia="${s}">+${itens.length - 3} visita(s)</button>` : ""}
      </div>`;
    }
    return `<div class="cal-grade" role="grid">${DIAS.map((d) => `<div class="cal-semana" role="columnheader">${d}</div>`).join("")}${cells}</div>
      <p class="help cal-legenda"><span class="cal-chip st-agendada">Agendada</span> <span class="cal-chip st-atrasada">Atrasada</span>
        <span class="cal-chip st-realizada">Realizada</span> <span class="cal-chip st-cancelada">Cancelada</span>
        <span class="cal-chip st-nao_realizada">Não realizada</span> · Clique no dia para ver e adicionar visitas.</p>`;
  }

  function linhaVisita(v, comData) {
    return `<tr data-visita="${v.id}" class="clicavel">
      ${comData ? `<td>${esc(dataBR(v.data))}</td>` : ""}<td>${esc(v.hora || "—")}</td>
      <td><b>${esc(v.cliente_nome)}</b><div class="muted">${esc(v.codigo)}</div></td>
      <td>${curvaBadge(v.curva_atual)}</td><td>${esc(v.vendedor || "—")}</td><td>${statusPill(v)}
        ${v.origem === "automatica" ? `<div class="muted">automática</div>` : ""}</td>
      <td class="obs">${esc(v.observacoes || "")}</td></tr>`;
  }

  const cabec = (comData) => `<thead><tr>${comData ? "<th>Data</th>" : ""}<th>Hora</th><th>Cliente</th><th>Curva</th><th>Vendedor</th><th>Status</th><th>Observações</th></tr></thead>`;

  function htmlDia() {
    const itens = cal.visitas.filter((v) => v.data === cal.dia);
    return `<div class="cal-dia-acoes"><button type="button" class="btn btn-primary btn-sm" data-add="${cal.dia}">Adicionar visita neste dia</button></div>
      ${itens.length ? `<div class="preview-table"><table class="cal-tabela">${cabec(false)}<tbody>${itens.map((v) => linhaVisita(v, false)).join("")}</tbody></table></div>`
        : `<p class="muted cal-vazio">Nenhuma visita neste dia.</p>`}`;
  }

  function htmlLista() {
    if (!cal.lista.length) return `<p class="muted cal-vazio">Nenhuma visita nesta lista.</p>`;
    return `<div class="preview-table"><table class="cal-tabela">${cabec(true)}<tbody>${cal.lista.map((v) => linhaVisita(v, true)).join("")}</tbody></table></div>`;
  }

  function onCorpo(e) {
    const add = e.target.closest("[data-add]");
    if (add) { e.stopPropagation(); abrirVisita({ data: add.dataset.add }); return; }
    const vis = e.target.closest("[data-visita]");
    if (vis) { e.stopPropagation(); editarVisita(+vis.dataset.visita); return; }
    const dia = e.target.closest("[data-ver-dia], [data-dia]");
    if (dia) { cal.dia = dia.dataset.verDia || dia.dataset.dia; cal.vista = "dia"; carregarVisitas(); }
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
      ${card("proximas", a.proximas.length, "Visitas próximas", "info", `nos próximos ${a.dias_proximas} dia(s)`)}
      ${card("atrasadas", a.atrasadas.length, "Visitas atrasadas", a.atrasadas.length ? "alerta" : "", "agendadas com data passada")}
      ${card("sem_visita", a.sem_visita.length, "Clientes sem visita há muito tempo", a.sem_visita.length ? "aviso" : "", semCfg)}
      ${card("fora_intervalo", a.total_fora_intervalo, "A+ e A fora do intervalo", a.total_fora_intervalo ? "alerta" : "",
        a.intervalos_configurados ? "pela curva e pela última visita realizada" : "configure a frequência de A+ e A")}
    </div>${cal.alertaAberto ? htmlAlerta(cal.alertaAberto) : ""}`;
  }

  function htmlAlerta(chave) {
    const a = cal.alertas;
    if (chave === "proximas" || chave === "atrasadas") {
      const itens = a[chave];
      return `<div class="card cal-alerta-lista">${itens.length ? `<div class="preview-table"><table class="cal-tabela">${cabec(true)}<tbody>${itens.map((v) => linhaVisita(v, true)).join("")}</tbody></table></div>`
        : `<p class="muted cal-vazio">Nada a mostrar.</p>`}</div>`;
    }
    const itens = chave === "sem_visita" ? a.sem_visita : a.fora_intervalo;
    return `<div class="card cal-alerta-lista">${itens.length ? `<div class="preview-table"><table class="cal-tabela"><thead><tr><th>Cliente</th><th>Curva</th><th>Vendedor</th><th>Última visita realizada</th>${chave === "fora_intervalo" ? "<th>Prevista</th>" : ""}<th></th></tr></thead><tbody>
      ${itens.map((c) => `<tr><td><b>${esc(c.nome)}</b><div class="muted">${esc(c.codigo)}</div></td><td>${curvaBadge(c.curva_atual)}</td><td>${esc(c.vendedor || "—")}</td>
        <td>${c.ultima_visita_realizada ? esc(dataBR(c.ultima_visita_realizada)) : `<span class="muted">nunca visitado</span>`}</td>
        ${chave === "fora_intervalo" ? `<td>${c.prevista ? esc(dataBR(c.prevista)) : "—"}<div class="muted">a cada ${c.intervalo_meses} mês(es)</div></td>` : ""}
        <td><button type="button" class="btn btn-sm" data-agendar-cliente="${c.cliente_id}" data-nome="${esc(c.nome)}" data-vendedor="${esc(c.vendedor || "")}">Agendar</button></td></tr>`).join("")}
      </tbody></table></div>${chave === "fora_intervalo" && a.total_fora_intervalo > itens.length ? `<p class="help">Exibindo ${itens.length} de ${a.total_fora_intervalo}.</p>` : ""}`
      : `<p class="muted cal-vazio">Nada a mostrar.</p>`}</div>`;
  }

  function onAlertas(e) {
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

  /* --------------------------------------------------------------- cadastro/edição de visita */
  const form = { id: null, cliente: null, visita: null, aoSalvar: null };

  function erroCampo(nome, msg) {
    const el = $(`#vis-err-${nome}`);
    if (el) el.textContent = msg || "";
  }

  function abrirVisita({ cliente = null, data = null, aoSalvar = null } = {}) {
    form.id = null; form.cliente = cliente; form.visita = null; form.aoSalvar = aoSalvar;
    preencherForm({ data: data || cal.hoje || iso(new Date()), hora: "", vendedor: cliente ? cliente.vendedor || "" : "",
      observacoes: "", status: "agendada" });
  }

  async function editarVisita(id, aoSalvar = null) {
    const v = cal.visitas.concat(cal.lista, (cal.alertas && cal.alertas.proximas) || [], (cal.alertas && cal.alertas.atrasadas) || [],
      form.extras || []).find((x) => x.id === id);
    if (!v) { toast("Visita não encontrada. Atualize a tela.", "error"); return; }
    form.id = id; form.visita = v; form.aoSalvar = aoSalvar;
    form.cliente = { id: v.cliente_id, nome: v.cliente_nome, codigo: v.codigo };
    preencherForm(v);
  }

  function preencherForm(v) {
    const dlg = $("#dlg-visita");
    const realizada = form.visita && form.visita.status === "realizada";
    $("#vis-titulo").textContent = form.id ? (realizada ? "Visita realizada" : "Editar visita") : "Nova visita";
    ["cliente_id", "data", "hora", "vendedor", "status", "observacoes", "realizada_em"].forEach((k) => erroCampo(k, ""));
    $("#vis-busca").value = "";
    $("#vis-resultados").innerHTML = "";
    renderClienteEscolhido();
    $("#vis-busca-box").hidden = !!form.id || !!form.cliente;
    $("#vis-data").value = v.data || "";
    $("#vis-hora").value = v.hora || "";
    $("#vis-vendedor").value = v.vendedor || "";
    $("#vis-status").value = v.status || "agendada";
    $("#vis-obs").value = v.observacoes || "";
    $("#vis-realizada-em").value = "";
    $("#vis-vendedores").innerHTML = vendedores().map((x) => `<option value="${esc(x)}">`).join("");
    for (const id of ["vis-data", "vis-hora", "vis-vendedor", "vis-status"]) $(`#${id}`).disabled = realizada;
    $("#vis-aviso").innerHTML = realizada
      ? `<div class="notice info">Visita realizada em <b>${esc(dataBR(form.visita.realizada_em))}</b>. O histórico é preservado: só as observações podem ser completadas.</div>`
      : form.visita && form.visita.origem === "automatica"
        ? `<div class="notice info">Agendada automaticamente pela curva ${esc(form.visita.curva || "")}. Se você alterar data, horário ou vendedor, ela passa a ser manual e o sistema não a altera mais.</div>` : "";
    syncRealizada();
    dlg.showModal();
    (form.cliente ? $("#vis-data") : $("#vis-busca")).focus();
  }

  function renderClienteEscolhido() {
    const box = $("#vis-cliente");
    if (!form.cliente) { box.innerHTML = `<span class="muted">Nenhum cliente selecionado.</span>`; return; }
    box.innerHTML = `<b>${esc(form.cliente.nome)}</b>${form.cliente.codigo ? ` <span class="muted">· ${esc(form.cliente.codigo)}</span>` : ""}
      ${form.id ? "" : `<button type="button" class="link" id="vis-trocar">Trocar cliente</button>`}`;
    const trocar = $("#vis-trocar");
    if (trocar) trocar.addEventListener("click", () => { form.cliente = null; renderClienteEscolhido(); $("#vis-busca-box").hidden = false; $("#vis-busca").focus(); });
  }

  function syncRealizada() {
    const st = $("#vis-status").value;
    const jaRealizada = form.visita && form.visita.status === "realizada";
    $("#vis-realizada-box").hidden = st !== "realizada" || jaRealizada;
  }

  const buscarClientes = debounce(async (texto) => {
    if (texto.trim().length < 2) { $("#vis-resultados").innerHTML = ""; return; }
    try {
      const d = await api(`/api/clientes?${new URLSearchParams({ q: texto, por_pagina: 10, ordem: "nome" })}`);
      $("#vis-resultados").innerHTML = d.clientes.length ? d.clientes.map((c) =>
        `<button type="button" class="vis-res" data-id="${c.id}" data-nome="${esc(c.nome)}" data-codigo="${esc(c.codigo)}" data-vendedor="${esc(c.vendedor || "")}">
          <b>${esc(c.nome)}</b> <span class="muted">${esc(c.codigo)}${c.cidade ? ` · ${esc(c.cidade)}` : ""}</span> ${c.classificacao ? badge(c.classificacao) : ""}</button>`).join("")
        : `<p class="muted">Nenhum cliente encontrado.</p>`;
    } catch (err) { toast(err.message, "error"); }
  }, 250);

  async function salvarVisita(e) {
    e.preventDefault();
    const corpo = { data: $("#vis-data").value, hora: $("#vis-hora").value, vendedor: $("#vis-vendedor").value,
      status: $("#vis-status").value, observacoes: $("#vis-obs").value };
    if ($("#vis-realizada-em").value && !$("#vis-realizada-box").hidden) corpo.realizada_em = $("#vis-realizada-em").value;
    if (!form.id) {
      if (!form.cliente) { erroCampo("cliente_id", "Selecione um cliente cadastrado."); $("#vis-busca").focus(); return; }
      corpo.cliente_id = form.cliente.id;
    }
    const btn = $("#vis-salvar");
    btn.disabled = true;
    try {
      const d = await api(form.id ? `/api/visitas/${form.id}` : "/api/visitas", { method: form.id ? "PUT" : "POST", json: corpo });
      $("#dlg-visita").close();
      const concluiu = corpo.status === "realizada" && !(form.visita && form.visita.status === "realizada");
      let msg = form.id ? "Visita atualizada." : "Visita agendada.";
      if (concluiu) msg = d.cliente.proxima_visita && d.cliente.proxima_visita.origem === "automatica"
        ? `Visita realizada. Próxima visita agendada automaticamente para ${dataBR(d.cliente.proxima_visita.data)}.`
        : "Visita realizada. Última visita do cliente atualizada.";
      toast(msg);
      if (form.aoSalvar) form.aoSalvar(d);
      if (!$("#view-calendar").hidden) recarregar();
    } catch (err) {
      for (const [k, m] of Object.entries(err.fields || {})) erroCampo(k, m);
      toast(err.message, "error");
    } finally { btn.disabled = false; }
  }

  let ligado = false;
  function wireDialogo() {
    const dlg = $("#dlg-visita");
    if (!dlg || ligado) return;
    ligado = true;
    $("#form-visita").addEventListener("submit", salvarVisita);
    $("#vis-status").addEventListener("change", syncRealizada);
    $("#vis-busca").addEventListener("input", (e) => buscarClientes(e.target.value));
    $("#vis-resultados").addEventListener("click", (e) => {
      const b = e.target.closest(".vis-res");
      if (!b) return;
      form.cliente = { id: +b.dataset.id, nome: b.dataset.nome, codigo: b.dataset.codigo, vendedor: b.dataset.vendedor };
      if (!$("#vis-vendedor").value && b.dataset.vendedor) $("#vis-vendedor").value = b.dataset.vendedor;
      erroCampo("cliente_id", "");
      $("#vis-busca-box").hidden = true;
      renderClienteEscolhido();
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
    const freq = r.frequencia_meses ? `a cada ${r.frequencia_meses} mês(es)` : r.curva_atual ? "não configurada para esta curva" : "sem curva";
    const auto = r.automatico_ativo ? "ativo" : r.frequencia_meses == null || r.visitas_iniciais_manuais == null ? "desativado (configure em Configurações)"
      : `após ${r.visitas_iniciais_manuais} visita(s) realizada(s) (${r.visitas_realizadas} até agora)`;
    box.innerHTML = `<h3>Visitas</h3>
      <div class="vis-resumo">
        <div><span>Última visita realizada</span><b>${esc(dataBR(r.ultima_visita_realizada))}</b></div>
        <div><span>Próxima visita agendada</span><b>${prox ? `${esc(dataBR(prox.data))}${prox.hora ? ` ${esc(prox.hora)}` : ""}${prox.origem === "automatica" ? ` <small class="muted">(automática)</small>` : ""}` : "—"}</b></div>
        <div><span>Curva atual</span><b>${curvaBadge(r.curva_atual)}</b></div>
        <div><span>Frequência configurada</span><b>${esc(freq)}</b>${r.fora_do_intervalo ? `<small class="vis-fora">fora do intervalo (prevista ${esc(dataBR(r.proxima_prevista))})</small>` : ""}</div>
        <div><span>Agendamento automático</span><b>${esc(auto)}</b></div>
        <div class="vis-resumo-acao"><button type="button" class="btn btn-sm btn-primary" id="vis-agendar-ficha">Agendar visita</button></div>
      </div>
      ${r.historico.length ? `<table><thead><tr><th>Data</th><th>Vendedor</th><th>Status</th><th>Observações</th><th></th></tr></thead><tbody>
        ${r.historico.map((v) => `<tr><td>${esc(dataBR(v.data))}${v.hora ? ` <span class="muted">${esc(v.hora)}</span>` : ""}
          ${v.realizada_em && v.realizada_em !== v.data ? `<div class="muted">realizada em ${esc(dataBR(v.realizada_em))}</div>` : ""}</td>
          <td>${esc(v.vendedor || "—")}</td><td>${statusPill(v)}${v.origem === "automatica" ? `<div class="muted">automática</div>` : ""}</td>
          <td class="obs">${esc(v.observacoes || "")}</td>
          <td><button type="button" class="link" data-vis-ficha="${v.id}">${v.status === "realizada" ? "Ver" : "Editar"}</button></td></tr>`).join("")}
      </tbody></table>` : `<p class="muted vis-sem">Nenhuma visita registrada.</p>`}`;
    const atualizar = (d) => renderVisitasFicha({ visitas: d.cliente });
    $("#vis-agendar-ficha").addEventListener("click", () => abrirVisita({
      cliente: { id: cliente.id || clientForm.id, nome: cliente.nome || $("#client-title").textContent, codigo: cliente.codigo, vendedor: cliente.vendedor },
      aoSalvar: atualizar }));
    box.querySelectorAll("[data-vis-ficha]").forEach((b) => b.addEventListener("click", () => editarVisita(+b.dataset.visFicha, atualizar)));
    if (cliente.id) { form.fichaCliente = cliente; }
  }

  /* --------------------------------------------------------------- configuração (frequência) */
  async function loadAgendaConfig() {
    const box = $("#agenda-body");
    if (!box) return;
    try { renderAgendaConfig(await api("/api/configuracoes/visitas")); }
    catch (err) { box.innerHTML = `<div class="notice">${esc(err.message)}</div>`; }
  }

  function renderAgendaConfig(c, erros = {}) {
    const campo = (id, rotulo, valor, ajuda, err) => `<div class="field"><label for="${id}">${rotulo}</label>
      <input id="${id}" inputmode="numeric" value="${valor ?? ""}" placeholder="não definido" maxlength="3">
      ${ajuda ? `<small class="help">${ajuda}</small>` : ""}<small class="err">${esc(err || "")}</small></div>`;
    $("#agenda-body").innerHTML = `<form id="agenda-form" novalidate>
      <p class="muted">${c.automatico_ativo ? "Agendamento automático <b>ativo</b> para as curvas com intervalo definido."
        : "Agendamento automático <b>desativado</b>: defina o intervalo de pelo menos uma curva e as visitas iniciais manuais. Nenhum intervalo é presumido pelo sistema."}</p>
      <div class="agenda-grade">
        ${["A+", "A", "B", "C"].map((k) => campo(`ag-int-${k.replace("+", "p")}`, `Curva ${k}: meses entre visitas`, c.intervalo_meses[k], "", erros[`intervalo.${k}`])).join("")}
        ${campo("ag-iniciais", "Visitas iniciais manuais", c.visitas_iniciais_manuais, "Visitas realizadas antes de o sistema agendar sozinho (0 = desde a primeira).", erros.visitas_iniciais_manuais)}
        ${campo("ag-dias", "Visitas próximas (dias)", c.dias_proximas, "Destaque para as agendadas nos próximos dias.", erros.dias_proximas)}
        ${campo("ag-meses-sem", "Sem visita há (meses)", c.meses_sem_visita, "Alerta de cliente sem visita realizada há mais tempo (vazio = desligado).", erros.meses_sem_visita)}
      </div>
      <div class="curva-foot"><span class="muted">Ao salvar, as visitas automáticas pendentes são recalculadas. O histórico não muda.</span>
        <button type="submit" class="btn btn-primary" id="agenda-salvar">Salvar frequência</button></div></form>`;
    $("#agenda-form").addEventListener("submit", salvarAgendaConfig);
  }

  async function salvarAgendaConfig(e) {
    e.preventDefault();
    const v = (id) => $(`#${id}`).value.trim();
    const corpo = { intervalo_meses: { "A+": v("ag-int-Ap"), A: v("ag-int-A"), B: v("ag-int-B"), C: v("ag-int-C") },
      visitas_iniciais_manuais: v("ag-iniciais"), dias_proximas: v("ag-dias"), meses_sem_visita: v("ag-meses-sem") };
    $("#agenda-salvar").disabled = true;
    try {
      const d = await api("/api/configuracoes/visitas", { method: "PUT", json: corpo });
      renderAgendaConfig(d);
      const s = d.sincronizacao || {};
      toast(`${d.mensagem}${s.criadas || s.recalculadas ? ` ${s.criadas} visita(s) criada(s), ${s.recalculadas} recalculada(s).` : ""}`);
    } catch (err) {
      const c = await api("/api/configuracoes/visitas").catch(() => null);
      if (c) {
        renderAgendaConfig({ ...c, intervalo_meses: corpo.intervalo_meses, visitas_iniciais_manuais: corpo.visitas_iniciais_manuais,
          dias_proximas: corpo.dias_proximas, meses_sem_visita: corpo.meses_sem_visita }, err.fields || {});
      }
      toast(err.message, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", wireDialogo);
  if (document.readyState !== "loading") wireDialogo();
  window.abrirCalendario = abrirCalendario;
  window.abrirVisita = abrirVisita;
  window.renderVisitasFicha = renderVisitasFicha;
  window.loadAgendaConfig = loadAgendaConfig;
})();
