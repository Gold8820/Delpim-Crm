/* ==========================================================================
   Negócios — funil de oportunidades comerciais (Kanban).
   Cada cartão é uma OPORTUNIDADE (não é tarefa nem contrato). Arrastar o cartão para outra etapa grava a etapa no
   banco (com histórico: data e usuário). A tela mostra a mudança na hora, marcada como "salvando"; se a gravação
   falhar, o cartão volta para onde estava (a tela nunca fica diferente do banco).
   Celular: uma etapa por vez (abas roláveis + deslizar) e "Mover para" em cada cartão, sem depender de arrastar.
   Usa os utilitários globais de app.js ($, $$, api, esc, toast, brl, debounce, carregarSecao, vencerCache).
   ========================================================================== */
(() => {
  const ng = { vendedor: "", q: "", periodo: "", de: "", ate: "", etapa: "", url: "", dados: null, arrasto: null,
    redesenhar: false, aba: null, filtrosAbertos: false, salvando: new Set() };
  // período = previsão de fechamento
  const PERIODOS = [["", "Qualquer data"], ["vencidos", "Previsão vencida (em aberto)"], ["mes", "Fecham este mês"],
    ["30", "Fecham nos próximos 30 dias"], ["proximo", "Fecham no próximo mês"], ["personalizado", "Personalizado"]];
  const FRESCO = 60000;
  const ICO_CAL = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>';
  const ICO_USER = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0112 0v1"/></svg>';
  const umaColuna = () => matchMedia("(max-width: 760px)").matches;
  const soToque = () => matchMedia("(hover: none) and (pointer: coarse)").matches;
  const dataBR = (s) => (s ? s.slice(0, 10).split("-").reverse().join("/") : "");
  const n = (v) => (v || 0).toLocaleString("pt-BR");
  const vendedores = () => (state.meta && state.meta.perfil && state.meta.perfil.opcoes && state.meta.perfil.opcoes.vendedor) || [];

  /* --------------------------------------------------------------- tela */
  function abrirNegocios(params = {}) {
    if (params.vendedor !== undefined || params.q !== undefined) {
      if (params.vendedor !== undefined) ng.vendedor = params.vendedor;
      if (params.q !== undefined) ng.q = params.q;
      history.replaceState(null, "", "#oportunidades");
      $("#ng-busca") && ($("#ng-busca").value = ng.q);
    }
    if (!$("#ng-corpo")) {
      const box = $("#negocios-tela");
      box.innerHTML = `<section class="kpis ng-kpis" id="ng-ind" aria-label="Indicadores do funil"></section>
        <div class="barra-filtros" id="ng-filtros"></div><div id="ng-corpo" class="tk-corpo"></div>`;
      box.addEventListener("click", onClique);
      box.addEventListener("change", onMudanca);
      box.addEventListener("input", (e) => { if (e.target.id === "ng-busca") buscar(e.target.value); });
      box.addEventListener("keydown", (e) => {
        const card = e.target.closest(".ng-card");
        if (card && e.key === "Enter" && !e.target.closest("select")) editar(+card.dataset.ng);
      });
      ligarArrasto(box);
      renderFiltros();
    }
    carregar();
  }

  const buscar = debounce((texto) => { const q = texto.trim(); if (q !== ng.q) { ng.q = q; carregar(); } }, 300);

  function renderFiltros() {
    const ativos = [ng.vendedor, ng.periodo, ng.etapa].filter(Boolean).length;
    const etapas = (ng.dados && ng.dados.colunas) || [];
    $("#ng-filtros").innerHTML = `
      <input type="search" id="ng-busca" class="tk-busca" placeholder="Pesquisar oportunidade, empresa, contato ou responsável" value="${esc(ng.q)}" aria-label="Pesquisar oportunidades">
      <button type="button" class="btn btn-sm tk-filtros-btn" data-ng-filtros aria-expanded="${ng.filtrosAbertos}">Filtros${ativos ? ` (${ativos})` : ""}</button>
      <div class="tk-mais${ng.filtrosAbertos ? " aberto" : ""}">
        <label class="filter filter-inline"><span>Responsável</span><select id="ng-vendedor"><option value="">Todos</option>
          ${vendedores().map((v) => `<option${v === ng.vendedor ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></label>
        <label class="filter filter-inline"><span>Período</span><select id="ng-periodo">
          ${PERIODOS.map(([k, r]) => `<option value="${k}"${k === ng.periodo ? " selected" : ""}>${r}</option>`).join("")}</select></label>
        ${ng.periodo === "personalizado" ? `<label class="filter filter-inline"><span>De</span><input type="date" id="ng-de" value="${esc(ng.de)}"></label>
          <label class="filter filter-inline"><span>Até</span><input type="date" id="ng-ate" value="${esc(ng.ate)}"></label>` : ""}
        <label class="filter filter-inline"><span>Etapa</span><select id="ng-etapa"><option value="">Todas</option>
          ${etapas.map((c) => `<option value="${esc(c.id)}"${c.id === ng.etapa ? " selected" : ""}>${esc(c.nome)}</option>`).join("")}</select></label>
      </div>`;
  }

  const pad = (x) => String(x).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

  function periodo() {
    const h = ng.dados && ng.dados.hoje ? new Date(`${ng.dados.hoje}T12:00:00`) : new Date();
    if (ng.periodo === "mes") return [iso(new Date(h.getFullYear(), h.getMonth(), 1)), iso(new Date(h.getFullYear(), h.getMonth() + 1, 0))];
    if (ng.periodo === "30") { const f = new Date(h); f.setDate(f.getDate() + 30); return [iso(h), iso(f)]; }
    if (ng.periodo === "proximo") return [iso(new Date(h.getFullYear(), h.getMonth() + 1, 1)), iso(new Date(h.getFullYear(), h.getMonth() + 2, 0))];
    if (ng.periodo === "personalizado") return [ng.de, ng.ate];
    return ["", ""];
  }

  function url() {
    const qs = new URLSearchParams();
    if (ng.vendedor) qs.set("vendedor", ng.vendedor);
    if (ng.q) qs.set("q", ng.q);
    if (ng.etapa) qs.set("etapa", ng.etapa);
    if (ng.periodo === "vencidos") qs.set("vencidos", "1");
    else { const [de, ate] = periodo(); if (de) qs.set("de", de); if (ate) qs.set("ate", ate); }
    return `/api/negocios${qs.toString() ? `?${qs}` : ""}`;
  }

  async function carregar() {
    const u = url();
    ng.url = u;
    try {
      await carregarSecao(u, (d) => {
        if (ng.url !== u) return;                 // filtro já mudou: resposta antiga não vale
        const etapasMudaram = !ng.dados || JSON.stringify(ng.dados.colunas.map((c) => [c.id, c.nome])) !== JSON.stringify(d.colunas.map((c) => [c.id, c.nome]));
        ng.dados = d;
        if (etapasMudaram) renderFiltros();      // a lista de etapas do filtro acompanha as etapas do funil
        render();
      }, { fresco: FRESCO, box: $("#ng-corpo"), chave: "negocios" });
    } catch (err) {
      if (ng.url !== u) return;
      $("#ng-corpo").innerHTML = `<div class="notice erro">Não foi possível carregar as oportunidades: ${esc(err.message)}
        <button type="button" class="btn btn-sm" data-ng-tentar>Tentar de novo</button></div>`;
    }
  }

  function renderIndicadores() {
    const i = ng.dados.indicadores;
    const kpi = (rotulo, valor, sub = "", cls = "") => `<div class="kpi ${cls}"><span class="kpi-label">${rotulo}</span><b>${valor}</b>${sub ? `<span class="kpi-sub muted">${sub}</span>` : ""}</div>`;
    $("#ng-ind").innerHTML = kpi("Oportunidades", n(i.total), ng.vendedor || ng.q || ng.periodo || ng.etapa ? "com os filtros" : "no funil")
      + kpi("Em negociação", n(i.abertos), "em aberto")
      + kpi("Valor em negociação", brl(i.valor_aberto))
      + kpi("Ganhos", n(i.ganhos), brl(i.valor_ganho), "ok")
      + kpi("Perdidos", n(i.perdidos), brl(i.valor_perdido), "muted-kpi");
    $("#ng-sub").textContent = `${n(i.total)} oportunidade(s) · arraste o cartão para mudar a etapa ou a ordem`;
  }

  const opcoesEtapa = (x) => ng.dados.colunas.map((c) => `<option value="${esc(c.id)}"${c.id === x.etapa ? " selected" : ""}>${esc(c.nome)}</option>`).join("");

  function cartao(x) {
    const fechado = x.etapa_tipo !== "aberta";
    return `<article class="kb-card ng-card${x.atrasado ? " atrasada" : ""}" data-ng="${x.id}"${soToque() ? "" : ' draggable="true"'} tabindex="0"
        title="${soToque() ? "Toque para ver os detalhes" : "Arraste para outra etapa ou clique para ver os detalhes"}">
      <div class="kb-l1"><b class="ng-titulo">${esc(x.titulo)}</b></div>
      <div class="ng-etapa-atual"><i class="kb-cor cor-${esc(x.etapa_cor || "cinza")}"></i>${esc(x.etapa_nome)}</div>
      <div class="kb-cliente ng-empresa">${x.cliente_id ? `<a href="#cliente/${x.cliente_id}" class="ng-link">${esc(x.nome_empresa)}</a>` : esc(x.nome_empresa)}${x.contato ? ` <span class="muted">· ${esc(x.contato)}</span>` : ""}</div>
      <div class="ng-valor">${x.valor_centavos != null ? brl(x.valor_centavos) : `<span class="muted">sem valor</span>`}</div>
      <div class="kb-meta">${x.previsao_fechamento ? `<span title="${fechado ? "Previsão de fechamento" : "Previsão de fechamento"}">${ICO_CAL} ${esc(dataBR(x.previsao_fechamento))}</span>` : ""}
        <span title="Responsável">${ICO_USER} ${esc(x.vendedor || "—")}</span>
        ${x.atrasado ? `<span class="vis-status st-atrasada">Previsão vencida</span>` : ""}
        ${fechado && x.fechado_em ? `<span>${x.etapa_tipo === "ganho" ? "ganho" : "perdido"} em ${esc(dataBR(x.fechado_em))}</span>` : ""}</div>
      <label class="kb-mover"><span>Mover para</span><select data-ng-mover="${x.id}" aria-label="Mover oportunidade para outra etapa">${opcoesEtapa(x)}</select></label>
    </article>`;
  }

  function render() {
    const d = ng.dados;
    if (!d || !$("#ng-corpo")) return;
    // trocar o HTML no meio de um arrasto deixaria o arrasto "preso": redesenha ao soltar
    if (ng.arrasto && ng.arrasto.el.isConnected && Date.now() - ng.arrasto.t < 60000) { ng.redesenhar = true; return; }
    ng.arrasto = null; ng.redesenhar = false;
    renderIndicadores();
    if (!d.colunas.some((c) => c.id === ng.aba)) ng.aba = d.colunas[0].id;
    const antigo = $("#ng-corpo .kanban");
    const rolagem = antigo ? { x: antigo.scrollLeft, listas: Object.fromEntries($$("#ng-corpo .kb-lista").map((l) => [l.dataset.col, l.scrollTop])) } : null;
    const aviso = d.mostrados < d.indicadores.total
      ? `<p class="notice">Mostrando ${n(d.mostrados)} de ${n(d.indicadores.total)} oportunidades. Use a pesquisa ou os filtros para ver as demais.</p>` : "";
    $("#ng-corpo").innerHTML = `${aviso}<div class="kb-abas" role="tablist" aria-label="Etapas do funil">${d.colunas.map((c) => `
        <button type="button" role="tab" class="kb-aba${c.id === ng.aba ? " ativa" : ""}" data-ng-aba="${esc(c.id)}" aria-selected="${c.id === ng.aba}">
          <i class="kb-cor cor-${esc(c.cor)}"></i>${esc(c.nome)} <span data-ng-total="${esc(c.id)}">${n(c.total)}</span></button>`).join("")}</div>
      <div class="kanban ng-kanban">${d.colunas.map((c) => `
      <section class="kb-col${c.id === ng.aba ? " ativa" : ""}" data-col="${esc(c.id)}" aria-label="${esc(c.nome)}">
        <header class="kb-cab"><i class="kb-cor cor-${esc(c.cor)}"></i><b>${esc(c.nome)}</b><span class="kb-total" data-ng-total="${esc(c.id)}">${n(c.total)}</span></header>
        <div class="ng-col-valor muted" data-ng-valor="${esc(c.id)}">${brl(c.valor_centavos)}</div>
        <div class="kb-lista" data-col="${esc(c.id)}">${c.negocios.map(cartao).join("") || `<p class="kb-vazio">Nenhuma oportunidade</p>`}</div>
      </section>`).join("")}</div>`;
    if (rolagem) {
      $("#ng-corpo .kanban").scrollLeft = rolagem.x;
      $$("#ng-corpo .kb-lista").forEach((l) => { if (rolagem.listas[l.dataset.col]) l.scrollTop = rolagem.listas[l.dataset.col]; });
    }
  }

  /* --------------------------------------------------------------- mover */
  const negocio = (id) => ng.dados && ng.dados.colunas.flatMap((c) => c.negocios).find((x) => x.id === id);
  const coluna = (id) => ng.dados && ng.dados.colunas.find((c) => c.id === id);

  function ajustar(colId, qtd, valor) {
    const c = coluna(colId);
    if (!c) return;
    c.total += qtd; c.valor_centavos += valor;
    $$(`[data-ng-total="${CSS.escape(colId)}"]`).forEach((el) => { el.textContent = n(c.total); });
    $$(`[data-ng-valor="${CSS.escape(colId)}"]`).forEach((el) => { el.textContent = brl(c.valor_centavos); });
  }

  /* Move o cartão para `destino`, logo acima do cartão `antes` (id) ou, sem ele, no fim da etapa ("Mover para" usa
     o topo). Serve também para reordenar dentro da etapa. Um cartão sendo gravado não aceita outro movimento. */
  async function mover(id, destino, el = null, antes = null) {
    const x = negocio(id);
    if (!x || !coluna(destino)) return;
    if (ng.salvando.has(id)) { toast("Esta oportunidade ainda está sendo salva. Aguarde um instante."); return; }
    const card = el || $(`.ng-card[data-ng="${id}"]`);
    const lista = $(`#ng-corpo .kb-lista[data-col="${CSS.escape(destino)}"]`);
    if (antes === id) return;
    const ordemAtual = coluna(x.etapa).negocios.map((y) => y.id);
    const proximo = ordemAtual[ordemAtual.indexOf(id) + 1] ?? null;
    if (x.etapa === destino && (antes ?? null) === proximo) return;           // soltou no mesmo lugar
    const origem = card ? { pai: card.parentElement, prox: card.nextSibling } : null;
    if (card && lista) {
      lista.querySelector(".kb-vazio")?.remove();
      const ref = antes ? lista.querySelector(`.ng-card[data-ng="${antes}"]`) : null;
      if (ref) lista.insertBefore(card, ref); else lista.append(card);
      card.classList.add("salvando");
    }
    const de = x.etapa, valor = x.valor_centavos || 0;
    const mudaEtapa = de !== destino;
    if (mudaEtapa) { ajustar(de, -1, -valor); ajustar(destino, 1, valor); }
    ng.salvando.add(id);
    let r;
    try {
      r = await api(`/api/negocios/${id}/mover`, { method: "POST", json: { etapa: destino, antes_de: antes } });
    } catch (err) {
      ng.salvando.delete(id);
      if (mudaEtapa) { ajustar(destino, -1, -valor); ajustar(de, 1, valor); }
      if (card && origem) { origem.pai.insertBefore(card, origem.prox); card.classList.remove("salvando"); }
      if (card) { const s = card.querySelector("select[data-ng-mover]"); if (s) s.value = de; }
      toast(`Não foi possível mover a oportunidade: ${err.message}`, "error");
      return;
    }
    ng.salvando.delete(id);
    const novo = r.negocio;
    if (novo.etapa_tipo === "ganho" && x.etapa_tipo !== "ganho") toast(`Oportunidade ganha: ${novo.titulo}.`);
    else if (novo.etapa_tipo === "perdido" && x.etapa_tipo !== "perdido") toast(`Oportunidade marcada como perdida: ${novo.titulo}.`);
    else if (!mudaEtapa) toast("Ordem salva.");
    // dados guardados corrigidos no lugar; o cartão mostra o que o servidor gravou; os indicadores conferem com o banco
    const cDe = coluna(de), cPara = coluna(novo.etapa);
    if (cDe) cDe.negocios = cDe.negocios.filter((y) => y.id !== id);
    if (cPara) {
      const i = antes ? cPara.negocios.findIndex((y) => y.id === antes) : -1;
      cPara.negocios.splice(i >= 0 ? i : cPara.negocios.length, 0, novo);
    }
    if (card && card.isConnected) card.outerHTML = cartao(novo);
    vencerCache((u) => u.startsWith("/api/negocios"));
    carregar();
  }

  /* --------------------------------------------------------------- arrastar (mouse) e deslizar (celular) */
  function ligarArrasto(box) {
    box.addEventListener("dragstart", (e) => {
      const card = e.target.closest(".ng-card");
      if (!card) return;
      ng.arrasto = { id: +card.dataset.ng, el: card, t: Date.now() };
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", card.dataset.ng);
      requestAnimationFrame(() => card.classList.add("arrastando"));
    });
    document.addEventListener("dragend", () => { if (ng.arrasto) limparArrasto(); });
    box.addEventListener("dragover", (e) => {
      const lista = e.target.closest(".kb-lista");
      if (!lista || !ng.arrasto) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      $$("#ng-corpo .kb-lista.alvo").forEach((l) => l !== lista && l.classList.remove("alvo"));
      lista.classList.add("alvo");
      // linha que mostra onde o cartão vai entrar (acima do cartão sob o ponteiro, ou no fim)
      const antes = cartaoAbaixo(lista, e.clientY);
      $$("#ng-corpo .ng-marca").forEach((m) => m.classList.remove("ng-marca", "ng-marca-fim"));
      if (antes) antes.classList.add("ng-marca"); else lista.classList.add("ng-marca-fim");
    });
    box.addEventListener("drop", (e) => {
      const lista = e.target.closest(".kb-lista");
      if (!lista || !ng.arrasto) return;
      e.preventDefault();
      const { id, el } = ng.arrasto;
      const antes = cartaoAbaixo(lista, e.clientY);
      limparArrasto();
      mover(id, lista.dataset.col, el.isConnected ? el : null, antes ? +antes.dataset.ng : null);
    });
    // celular: deslizar para os lados troca a etapa mostrada
    let ini = null;
    box.addEventListener("touchstart", (e) => { const p = e.touches[0]; ini = e.touches.length === 1 ? { x: p.clientX, y: p.clientY, t: Date.now() } : null; }, { passive: true });
    box.addEventListener("touchend", (e) => {
      const p = e.changedTouches && e.changedTouches[0];
      if (!p || !ini || !umaColuna() || !e.target.closest(".kanban") || Date.now() - ini.t > 600) return;
      const dx = p.clientX - ini.x, dy = p.clientY - ini.y;
      if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) vizinha(dx < 0 ? 1 : -1);
    });
  }

  // primeiro cartão (fora o arrastado) cuja metade fica abaixo do ponteiro: o arrastado entra acima dele
  function cartaoAbaixo(lista, y) {
    const arrastado = ng.arrasto && ng.arrasto.el;
    return [...lista.querySelectorAll(".ng-card")].find((c) => c !== arrastado && y < c.getBoundingClientRect().top + c.offsetHeight / 2) || null;
  }

  function limparArrasto() {
    if (ng.arrasto && ng.arrasto.el) ng.arrasto.el.classList.remove("arrastando");
    $$("#ng-corpo .ng-marca, #ng-corpo .ng-marca-fim").forEach((m) => m.classList.remove("ng-marca", "ng-marca-fim"));
    $$("#ng-corpo .kb-lista.alvo").forEach((l) => l.classList.remove("alvo"));
    ng.arrasto = null;
    if (ng.redesenhar) render();
  }

  function mostrarAba(id) {
    if (!coluna(id)) return;
    ng.aba = id;
    $$("#ng-corpo .kb-aba").forEach((b) => { const on = b.dataset.ngAba === id; b.classList.toggle("ativa", on); b.setAttribute("aria-selected", on); });
    $$("#ng-corpo .kb-col").forEach((c) => c.classList.toggle("ativa", c.dataset.col === id));
    $(`#ng-corpo .kb-aba[data-ng-aba="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function vizinha(passo) {
    const ids = ng.dados ? ng.dados.colunas.map((c) => c.id) : [];
    const i = ids.indexOf(ng.aba) + passo;
    if (i >= 0 && i < ids.length) mostrarAba(ids[i]);
  }

  /* --------------------------------------------------------------- eventos */
  function onClique(e) {
    if (e.target.closest("[data-ng-tentar]")) { carregar(); return; }
    if (e.target.closest("[data-ng-filtros]")) { ng.filtrosAbertos = !ng.filtrosAbertos; renderFiltros(); return; }
    const aba = e.target.closest("[data-ng-aba]");
    if (aba) { mostrarAba(aba.dataset.ngAba); return; }
    if (e.target.closest(".kb-mover, .ng-link")) return;
    const card = e.target.closest(".ng-card");
    if (card) editar(+card.dataset.ng);
  }

  function onMudanca(e) {
    if (e.target.dataset.ngMover) {
      const destino = coluna(e.target.value);
      const topo = destino && destino.negocios.find((y) => y.id !== +e.target.dataset.ngMover);
      mover(+e.target.dataset.ngMover, e.target.value, null, topo ? topo.id : null);
      return;
    }
    const id = e.target.id;
    if (id === "ng-vendedor") ng.vendedor = e.target.value;
    else if (id === "ng-etapa") ng.etapa = e.target.value;
    else if (id === "ng-periodo") {
      ng.periodo = e.target.value;
      if (ng.periodo === "personalizado" && !ng.de) { const [a, b] = (() => { const h = new Date(); const f = new Date(h); f.setDate(f.getDate() + 30); return [iso(h), iso(f)]; })(); ng.de = a; ng.ate = b; }
    } else if (id === "ng-de") ng.de = e.target.value;
    else if (id === "ng-ate") ng.ate = e.target.value;
    else return;
    renderFiltros(); carregar();
  }

  /* --------------------------------------------------------------- cadastro / edição */
  const fm = { id: null, cliente: null, clienteSalvo: null, salvando: false, etapas: [], tarefas: [] };

  /* Tarefas da oportunidade (as mesmas da tela Tarefas, ligadas pelo campo "Oportunidade" da tarefa). */
  function renderTarefas(d) {
    fm.tarefas = d.tarefas || [];
    const ag = window.agenda;
    $("#ng-tarefas-n").textContent = d.tarefas_total ? `(${n(d.tarefas_total)})` : "";
    $("#ng-nova-tarefa").disabled = !fm.clienteSalvo;
    $("#ng-nova-tarefa").title = fm.clienteSalvo ? "Agendar uma tarefa ligada a esta oportunidade"
      : "Tarefas precisam de um cliente cadastrado: escolha o cliente e salve a oportunidade";
    $("#ng-tarefas").innerHTML = fm.tarefas.length ? `<ul class="ng-tarefas">${fm.tarefas.map((v) => `<li>
        <button type="button" class="link" data-ng-tarefa="${v.id}">${ag.tipoTag(v)} ${esc(v.tipo_rotulo || ag.rotuloTipo(v.tipo))}</button>
        <span class="muted">${esc(ag.dataBR(v.data))}${v.hora ? ` ${esc(v.hora)}` : ""} · ${esc(v.vendedor || "sem responsável")}</span>
        <span class="kb-etapa"><i class="kb-cor cor-${esc(v.etapa_cor || "cinza")}"></i>${esc(v.etapa_nome || v.status_rotulo)}</span>
        ${v.atrasada ? `<span class="vis-status st-atrasada">Atrasada</span>` : ""}</li>`).join("")}</ul>
        ${d.tarefas_total > fm.tarefas.length ? `<p class="help">Mostrando ${fm.tarefas.length} de ${n(d.tarefas_total)}.</p>` : ""}`
      : `<p class="muted">Nenhuma tarefa ligada. ${fm.clienteSalvo ? "Use “+ Nova tarefa” ou escolha esta oportunidade no campo “Oportunidade” de uma tarefa." : "Tarefas precisam de um cliente cadastrado."}</p>`;
  }

  async function tarefaSalva() {
    if (!fm.id || !$("#dlg-negocio").open) return;
    const id = fm.id;
    try { const d = await api(`/api/negocios/${id}`); if (fm.id === id) renderTarefas(d); } catch { /* lista é complementar */ }
  }

  function dialogo() {
    let dlg = $("#dlg-negocio");
    if (dlg) return dlg;
    dlg = document.createElement("dialog");
    dlg.id = "dlg-negocio";
    dlg.className = "modal modal-lg";
    dlg.innerHTML = `<form id="form-negocio" novalidate>
      <header class="modal-head"><h2 id="ng-titulo-dlg">Nova oportunidade</h2><button type="button" class="icon-btn" data-ng-fechar aria-label="Fechar">&times;</button></header>
      <div class="modal-body">
        <div class="form-error" id="ng-erro" hidden></div>
        <div class="form-grid vis-grade">
          <div class="field w2"><label for="ng-f-titulo">Nome da oportunidade *</label><input id="ng-f-titulo" maxlength="120" placeholder="Ex.: Plano anual, ampliação de contrato"><small class="err" id="ng-err-titulo"></small></div>
          <div class="field w2 vis-cliente-field"><label for="ng-f-busca">Cliente cadastrado</label>
            <div id="ng-cliente" class="vis-cliente"></div>
            <div id="ng-busca-box"><input id="ng-f-busca" type="search" autocomplete="off" placeholder="Digite o nome, código ou CNPJ (opcional)">
              <div id="ng-resultados" class="vis-resultados"></div></div>
            <small class="err" id="ng-err-cliente_id"></small></div>
          <div class="field w2" id="ng-empresa-box"><label for="ng-f-empresa">Empresa (sem cadastro)</label><input id="ng-f-empresa" maxlength="150" placeholder="Para oportunidades com empresas que ainda não são clientes"><small class="err" id="ng-err-empresa"></small></div>
          <div class="field w2"><label for="ng-f-contato">Pessoa de contato</label><input id="ng-f-contato" maxlength="120"><small class="err" id="ng-err-contato"></small></div>
          <div class="field"><label for="ng-f-valor">Valor estimado (R$)</label><input id="ng-f-valor" inputmode="decimal" placeholder="0,00"><small class="err" id="ng-err-valor"></small></div>
          <div class="field"><label for="ng-f-previsao">Previsão de fechamento</label><input id="ng-f-previsao" type="date"><small class="err" id="ng-err-previsao_fechamento"></small></div>
          <div class="field w2"><label for="ng-f-vendedor">Vendedor responsável</label><input id="ng-f-vendedor" list="ng-vendedores" maxlength="100"><datalist id="ng-vendedores"></datalist><small class="err" id="ng-err-vendedor"></small></div>
          <div class="field w2"><label for="ng-f-etapa">Etapa do funil</label><select id="ng-f-etapa"></select><small class="err" id="ng-err-etapa"></small></div>
          <div class="field w4"><label for="ng-f-obs">Observações</label><textarea id="ng-f-obs" rows="3" maxlength="2000"></textarea><small class="err" id="ng-err-observacoes"></small></div>
        </div>
        <div id="ng-tarefas-box" hidden><div class="ng-tarefas-cab"><h3 class="agenda-sub">Tarefas desta oportunidade <span class="muted" id="ng-tarefas-n"></span></h3>
            <button type="button" class="btn btn-sm" id="ng-nova-tarefa">+ Nova tarefa</button></div>
          <div id="ng-tarefas"></div></div>
        <div id="ng-hist-box" hidden><h3 class="agenda-sub">Histórico de etapas</h3><ul class="vis-hist" id="ng-hist"></ul></div>
      </div>
      <footer class="modal-foot">
        <button type="button" class="btn btn-quiet-danger" id="ng-excluir" hidden>Excluir</button>
        <span class="muted foot-hint">* obrigatório · informe um cliente ou a empresa</span>
        <span class="spacer"></span>
        <button type="button" class="btn" data-ng-fechar>Cancelar</button>
        <button type="submit" class="btn btn-primary" id="ng-salvar">Salvar</button>
      </footer></form>`;
    document.body.appendChild(dlg);
    dlg.addEventListener("click", (e) => {
      if (e.target.closest("[data-ng-fechar]")) { dlg.close(); return; }
      const res = e.target.closest(".vis-res");
      if (res) { fm.cliente = { id: +res.dataset.id, nome: res.dataset.nome, codigo: res.dataset.codigo }; $("#ng-resultados").innerHTML = ""; $("#ng-f-busca").value = ""; renderCliente(); return; }
      if (e.target.closest("[data-ng-trocar]")) { fm.cliente = null; renderCliente(); $("#ng-f-busca").focus(); return; }
      if (e.target.closest(".ng-abrir-cliente")) { dlg.close(); return; }          // o link leva ao cadastro do cliente
      const t = e.target.closest("[data-ng-tarefa]");
      if (t) { const v = fm.tarefas.find((x) => x.id === +t.dataset.ngTarefa); if (v) window.agenda.editarVisita(v.id, tarefaSalva, v); }
    });
    $("#ng-nova-tarefa").addEventListener("click", () => {
      if (!fm.id || !fm.clienteSalvo) return;
      window.agenda.abrirVisita({ cliente: { ...fm.clienteSalvo, vendedor: $("#ng-f-vendedor").value || "" },
        negocio: { id: fm.id, titulo: $("#ng-f-titulo").value }, tipo: "whatsapp", aoSalvar: tarefaSalva });
    });
    $("#ng-f-busca").addEventListener("input", (e) => buscarClientes(e.target.value));
    $("#form-negocio").addEventListener("submit", salvar);
    $("#ng-excluir").addEventListener("click", excluir);
    return dlg;
  }

  const buscarClientes = debounce(async (texto) => {
    if (texto.trim().length < 2) { $("#ng-resultados").innerHTML = ""; return; }
    try {
      const d = await api(`/api/clientes?${new URLSearchParams({ q: texto, por_pagina: 8, ordem: "nome" })}`);
      $("#ng-resultados").innerHTML = d.clientes.length ? d.clientes.map((c) =>
        `<button type="button" class="vis-res" data-id="${c.id}" data-nome="${esc(c.nome)}" data-codigo="${esc(c.codigo)}">
          <b>${esc(c.nome)}</b> <span class="muted">${esc(c.codigo)}${c.cidade ? ` · ${esc(c.cidade)}` : ""}</span> ${c.classificacao ? badge(c.classificacao) : ""}</button>`).join("")
        : `<p class="muted">Nenhum cliente encontrado. Use o campo Empresa para oportunidades sem cadastro.</p>`;
    } catch (err) { toast(err.message, "error"); }
  }, 250);

  function renderCliente() {
    $("#ng-cliente").innerHTML = fm.cliente ? `<b>${esc(fm.cliente.nome)}</b> <span class="muted">${esc(fm.cliente.codigo || "")}</span>
      <a class="link ng-abrir-cliente" href="#cliente/${fm.cliente.id}">Abrir cadastro do cliente</a>
      <button type="button" class="link" data-ng-trocar>Trocar</button>` : "";
    $("#ng-busca-box").hidden = !!fm.cliente;
    $("#ng-empresa-box").hidden = !!fm.cliente;
  }

  function limparErros() {
    $$("#form-negocio small.err").forEach((s) => { s.textContent = ""; });
    $("#ng-erro").hidden = true;
  }

  async function etapasAtuais() {
    if (ng.dados) return ng.dados.colunas;
    try { return (await api("/api/configuracoes/negocios", { cache: 60000 })).colunas; } catch { return []; }
  }

  async function novo(padrao = {}) {
    const dlg = dialogo();
    limparErros();
    Object.assign(fm, { id: null, cliente: padrao.cliente || null, salvando: false });
    fm.etapas = await etapasAtuais();
    $("#ng-titulo-dlg").textContent = "Nova oportunidade";
    preencher({ etapa: (fm.etapas.find((c) => c.tipo === "aberta") || {}).id, vendedor: padrao.vendedor || "" });
    $("#ng-hist-box").hidden = true;
    $("#ng-tarefas-box").hidden = true;
    fm.clienteSalvo = null; fm.tarefas = [];
    $("#ng-excluir").hidden = true;
    dlg.showModal();
    $("#ng-f-titulo").focus();
  }

  async function editar(id) {
    const conhecido = negocio(id);
    const dlg = dialogo();
    limparErros();
    fm.etapas = await etapasAtuais();
    Object.assign(fm, { id, salvando: false });
    const aplicar = (x) => {
      fm.cliente = x.cliente_id ? { id: x.cliente_id, nome: x.cliente_nome || x.nome_empresa, codigo: x.codigo } : null;
      fm.clienteSalvo = fm.cliente ? { ...fm.cliente } : null;
      $("#ng-titulo-dlg").textContent = "Editar oportunidade";
      preencher(x);
    };
    if (conhecido) aplicar(conhecido);
    $("#ng-excluir").hidden = false;
    $("#ng-hist-box").hidden = false;
    $("#ng-hist").innerHTML = `<li class="muted">Carregando…</li>`;
    $("#ng-tarefas-box").hidden = false;
    $("#ng-tarefas").innerHTML = `<p class="muted">Carregando…</p>`;
    $("#ng-nova-tarefa").disabled = true;
    if (!dlg.open) dlg.showModal();
    try {
      const d = await api(`/api/negocios/${id}`);
      if (fm.id !== id) return;
      if (!conhecido) aplicar(d.negocio);
      renderTarefas(d);
      $("#ng-hist").innerHTML = d.historico.length ? d.historico.map((h) => `<li><b>${esc(h.etapa_anterior ? `${h.etapa_anterior} → ${h.etapa_nova}` : `Cadastrado em ${h.etapa_nova}`)}</b>
        <span class="muted">${esc(dataBR(h.alterado_em))} ${esc((h.alterado_em || "").slice(11, 16))} · ${esc(h.usuario || "usuário não identificado")}</span></li>`).join("")
        : `<li class="muted">Sem mudanças registradas.</li>`;
    } catch (err) { $("#ng-hist").innerHTML = `<li class="muted">${esc(err.message)}</li>`; }
  }

  function preencher(x) {
    $("#ng-f-titulo").value = x.titulo || "";
    $("#ng-f-empresa").value = x.cliente_id ? "" : (x.empresa || "");
    $("#ng-f-contato").value = x.contato || "";
    $("#ng-f-valor").value = x.valor_centavos != null ? (x.valor_centavos / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2 }) : "";
    $("#ng-f-previsao").value = x.previsao_fechamento || "";
    $("#ng-f-vendedor").value = x.vendedor || "";
    $("#ng-vendedores").innerHTML = vendedores().map((v) => `<option value="${esc(v)}">`).join("");
    $("#ng-f-obs").value = x.observacoes || "";
    $("#ng-f-etapa").innerHTML = fm.etapas.map((c) => `<option value="${esc(c.id)}"${c.id === x.etapa ? " selected" : ""}>${esc(c.nome)}</option>`).join("");
    $("#ng-f-busca").value = "";
    $("#ng-resultados").innerHTML = "";
    renderCliente();
  }

  async function salvar(e) {
    e.preventDefault();
    if (fm.salvando) return;                    // Enter + clique: uma gravação só
    limparErros();
    const corpo = {
      titulo: $("#ng-f-titulo").value, cliente_id: fm.cliente ? fm.cliente.id : null,
      empresa: fm.cliente ? null : $("#ng-f-empresa").value, contato: $("#ng-f-contato").value,
      valor: $("#ng-f-valor").value, previsao_fechamento: $("#ng-f-previsao").value || null,
      vendedor: $("#ng-f-vendedor").value, etapa: $("#ng-f-etapa").value, observacoes: $("#ng-f-obs").value,
    };
    const btn = $("#ng-salvar");
    fm.salvando = true; btn.disabled = true; btn.textContent = "Salvando…";
    try {
      const d = await api(fm.id ? `/api/negocios/${fm.id}` : "/api/negocios", { method: fm.id ? "PUT" : "POST", json: corpo });
      $("#dlg-negocio").close();
      toast(d.mensagem || "Oportunidade salva.");
      vencerCache((u) => u.startsWith("/api/negocios"));
      document.dispatchEvent(new CustomEvent("negocio-salvo", { detail: d.negocio }));
      if ($("#ng-corpo")) carregar();
    } catch (err) {
      for (const [k, m] of Object.entries(err.fields || {})) { const s = $(`#ng-err-${k}`); if (s) s.textContent = m; }
      $("#ng-erro").textContent = err.message; $("#ng-erro").hidden = false;
    } finally { fm.salvando = false; btn.disabled = false; btn.textContent = "Salvar"; }
  }

  function excluir() {
    const id = fm.id;
    const titulo = $("#ng-f-titulo").value;
    $("#dlg-negocio").close();
    confirmDialog({
      title: "Excluir oportunidade",
      html: `<p>Excluir a oportunidade <b>${esc(titulo)}</b>? O histórico de etapas dela também será apagado.
        Cliente, tarefas e contratos não são alterados.</p>`,
      label: "Excluir",
      action: async () => {
        await api(`/api/negocios/${id}`, { method: "DELETE" });
        toast("Oportunidade excluída.");
        vencerCache((u) => u.startsWith("/api/negocios"));
        document.dispatchEvent(new CustomEvent("negocio-salvo", { detail: null }));
        if ($("#ng-corpo")) carregar();
      },
    });
  }

  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-ng-novo]")) novo();
    if (e.target.closest("[data-ng-etapas]")) window.etapas.negocios(() => { vencerCache((u) => u.startsWith("/api/negocios")); if ($("#ng-corpo")) carregar(); });
  });
  document.addEventListener("meta-carregada", () => { if ($("#ng-filtros")) renderFiltros(); });

  window.abrirNegocios = abrirNegocios;
  window.negocios = { novo, editar };
})();
