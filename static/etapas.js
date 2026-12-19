/* ==========================================================================
   Etapas personalizáveis — diálogo único para as etapas das TAREFAS e as etapas do funil de NEGÓCIOS.
   Adicionar, renomear, reordenar (arrastando ou com as setas), escolher a cor discreta e o que cada etapa
   representa. Etapa excluída que ainda tem registros pede para onde eles vão (só etapas do mesmo tipo).
   O servidor valida tudo (mesma regra para os dois módulos: quadro.normalizar_colunas).
   ========================================================================== */
(() => {
  const CORES = { cinza: "Cinza", azul: "Azul", verde: "Verde", amarelo: "Amarelo", laranja: "Laranja", vermelho: "Vermelho", roxo: "Roxo" };
  const st = { op: null, colunas: [], removidas: [], erros: {}, pendentes: {} };

  /* op: { titulo, url, tipos: {tipo: rótulo}, item: "tarefa(s)", ajuda (HTML), entrada (bool), aoSalvar(d) } */
  async function abrir(op) {
    let cfg;
    try { cfg = await api(op.url); } catch (err) { toast(err.message, "error"); return; }
    Object.assign(st, { op, colunas: cfg.colunas.map((c) => ({ ...c })), removidas: [], erros: {}, pendentes: {} });
    let dlg = $("#dlg-etapas");
    if (!dlg) {
      dlg = document.createElement("dialog");
      dlg.id = "dlg-etapas";
      dlg.className = "modal modal-lg";
      dlg.innerHTML = `<form method="dialog" id="form-etapas" novalidate>
        <header class="modal-head"><h2 id="et-titulo"></h2><button type="button" class="icon-btn" data-et-fechar aria-label="Fechar">&times;</button></header>
        <div class="modal-body"><p class="help" id="et-ajuda"></p>
          <div class="form-error" id="et-erro" hidden></div><ol class="qc-lista" id="et-lista"></ol>
          <button type="button" class="btn btn-sm" data-et-nova>+ Adicionar etapa</button>
          <div id="et-removidas"></div></div>
        <footer class="modal-foot"><span class="spacer"></span><button type="button" class="btn" data-et-fechar>Cancelar</button>
          <button type="submit" class="btn btn-primary" id="et-salvar">Salvar etapas</button></footer></form>`;
      document.body.appendChild(dlg);
      dlg.addEventListener("click", onClique);
      dlg.addEventListener("input", onCampo);
      dlg.addEventListener("change", onCampo);
      $("#form-etapas").addEventListener("submit", (e) => { e.preventDefault(); salvar(); });
      ligarOrdem($("#et-lista"));
    }
    $("#et-titulo").textContent = op.titulo;
    $("#et-ajuda").innerHTML = op.ajuda || "";
    render();
    dlg.showModal();
  }

  function render() {
    const op = st.op;
    const opt = (obj, atual) => Object.entries(obj).map(([k, r]) => `<option value="${k}"${k === atual ? " selected" : ""}>${r}</option>`).join("");
    $("#et-lista").innerHTML = st.colunas.map((c, i) => `<li class="qc-linha" draggable="true" data-i="${i}">
      <span class="qc-alca" title="Arraste para reordenar" aria-hidden="true">⋮⋮</span>
      <i class="kb-cor cor-${esc(c.cor || "cinza")}"></i>
      <input class="qc-nome" data-campo="nome" data-i="${i}" value="${esc(c.nome)}" maxlength="40" aria-label="Nome da etapa">
      <select data-campo="tipo" data-i="${i}" aria-label="O que a etapa representa"${c.id ? " disabled title=\"Para outro tipo, crie uma etapa nova\"" : ""}>${opt(op.tipos, c.tipo)}</select>
      <select data-campo="cor" data-i="${i}" aria-label="Cor">${opt(CORES, c.cor || "cinza")}</select>
      ${op.entrada ? `<label class="qc-entrada"><input type="radio" name="et-entrada-${esc(c.tipo)}" data-campo="entrada" data-i="${i}"${c.entrada ? " checked" : ""}> entrada</label>` : ""}
      <span class="muted qc-total">${c.id ? `${(c.total || 0).toLocaleString("pt-BR")} ${op.item}` : "nova"}</span>
      <span class="qc-acoes"><button type="button" class="icon-btn" data-et-mover="-1" data-i="${i}" aria-label="Subir"${i === 0 ? " disabled" : ""}>↑</button>
        <button type="button" class="icon-btn" data-et-mover="1" data-i="${i}" aria-label="Descer"${i === st.colunas.length - 1 ? " disabled" : ""}>↓</button>
        <button type="button" class="icon-btn qc-excluir" data-et-excluir="${i}" aria-label="Excluir etapa">&times;</button></span>
      ${st.erros[`coluna.${i}`] ? `<small class="err qc-err">${esc(st.erros[`coluna.${i}`])}</small>` : ""}</li>`).join("");
    $("#et-removidas").innerHTML = st.removidas.length ? `<h3 class="agenda-sub">Etapas excluídas</h3>${st.removidas.map((c, i) => {
      const opcoes = st.colunas.filter((x) => x.tipo === c.tipo && x.id);
      return `<div class="qc-removida${st.pendentes[c.id] ? " pendente" : ""}"><b>${esc(c.nome)}</b>
        ${c.total ? `<label>Mover ${c.total.toLocaleString("pt-BR")} ${op.item} para
          <select data-et-destino="${i}"><option value="">Escolha…</option>${opcoes.map((x) => `<option value="${esc(x.id)}"${x.id === c.destino ? " selected" : ""}>${esc(x.nome)}</option>`).join("")}</select></label>
          ${opcoes.length ? "" : `<small class="err">Não há outra etapa “${esc(op.tipos[c.tipo])}” salva para receber os registros.</small>`}`
        : `<span class="muted">vazia</span>`}
        <button type="button" class="link" data-et-desfazer="${i}">Desfazer</button></div>`;
    }).join("")}` : "";
    const erro = st.erros.colunas || st.erros.geral;
    $("#et-erro").hidden = !erro;
    $("#et-erro").textContent = erro || "";
  }

  function onCampo(e) {
    const el = e.target;
    if (el.dataset.etDestino !== undefined) { st.removidas[+el.dataset.etDestino].destino = el.value; return; }
    const i = el.dataset.i, campo = el.dataset.campo;
    if (i === undefined || !campo) return;
    const c = st.colunas[+i];
    if (campo === "entrada") st.colunas.forEach((x) => { if (x.tipo === c.tipo) x.entrada = x === c; });
    else c[campo] = el.value;
    if (e.type === "change" && (campo === "tipo" || campo === "cor")) render();
  }

  function onClique(e) {
    if (e.target.closest("[data-et-fechar]")) { $("#dlg-etapas").close(); return; }
    if (e.target.closest("[data-et-nova]")) {
      st.colunas.push({ nome: "", tipo: Object.keys(st.op.tipos)[0], cor: "cinza", entrada: false });
      render();
      $$("#et-lista .qc-nome").pop().focus();
      return;
    }
    const mv = e.target.closest("[data-et-mover]");
    if (mv) {
      const i = +mv.dataset.i, j = i + +mv.dataset.etMover;
      [st.colunas[i], st.colunas[j]] = [st.colunas[j], st.colunas[i]];
      st.erros = {};
      render();
      return;
    }
    const ex = e.target.closest("[data-et-excluir]");
    if (ex) {
      const [c] = st.colunas.splice(+ex.dataset.etExcluir, 1);
      if (c.id) st.removidas.push(c);          // etapa nova ainda não salva: só some
      if (c.entrada) { const outra = st.colunas.find((x) => x.tipo === c.tipo); if (outra) outra.entrada = true; }
      st.erros = {};
      render();
      return;
    }
    const des = e.target.closest("[data-et-desfazer]");
    if (des) {
      const [c] = st.removidas.splice(+des.dataset.etDesfazer, 1);
      delete c.destino;
      st.colunas.push(c);
      render();
    }
  }

  function ligarOrdem(lista) {
    let de = null;
    lista.addEventListener("dragstart", (e) => {
      const li = e.target.closest(".qc-linha");
      if (!li || e.target.closest("input, select")) { e.preventDefault(); return; }
      de = +li.dataset.i;
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", String(de));
      li.classList.add("arrastando");
    });
    lista.addEventListener("dragover", (e) => { if (de !== null) e.preventDefault(); });
    lista.addEventListener("drop", (e) => {
      const li = e.target.closest(".qc-linha");
      if (de === null || !li) return;
      e.preventDefault();
      const [c] = st.colunas.splice(de, 1);
      st.colunas.splice(+li.dataset.i, 0, c);
      de = null;
      st.erros = {};
      render();
    });
    lista.addEventListener("dragend", () => { de = null; $$(".qc-linha.arrastando").forEach((x) => x.classList.remove("arrastando")); });
  }

  async function salvar() {
    const destinos = Object.fromEntries(st.removidas.filter((c) => c.destino).map((c) => [c.id, c.destino]));
    const corpo = { colunas: st.colunas.map(({ id, nome, tipo, cor, entrada }) => ({ id, nome, tipo, cor, entrada })), destinos };
    const btn = $("#et-salvar");
    btn.disabled = true;
    try {
      const d = await api(st.op.url, { method: "PUT", json: corpo });
      $("#dlg-etapas").close();
      toast(d.mensagem || "Etapas salvas.");
      if (st.op.aoSalvar) st.op.aoSalvar(d);
    } catch (err) {
      st.erros = { ...(err.fields || {}) };
      st.pendentes = {};
      if (Array.isArray(st.erros.destinos)) {
        for (const p of st.erros.destinos) st.pendentes[p.id] = true;
        st.erros.geral = err.message;
        delete st.erros.destinos;
      } else if (!Object.keys(st.erros).length) st.erros.geral = err.message;
      render();
    } finally { btn.disabled = false; }
  }

  window.etapas = {
    abrir,
    // as duas configurações usadas no sistema
    tarefas: (aoSalvar) => abrir({
      titulo: "Etapas das tarefas", url: "/api/configuracoes/quadro", item: "tarefa(s)", entrada: true, aoSalvar,
      tipos: { aberta: "Em aberto", concluida: "Concluída", cancelada: "Cancelada", nao_realizada: "Não realizada" },
      ajuda: `Renomeie, reordene (arraste pela alça ou use as setas), escolha a cor e o que cada etapa representa.
        O tipo define o status gravado: <b>Em aberto</b> = agendada, <b>Concluída</b> = realizada (visita presencial atualiza a última visita),
        <b>Cancelada</b> e <b>Não realizada</b>. A etapa de <b>entrada</b> recebe as tarefas novas daquele tipo.`,
    }),
    negocios: (aoSalvar) => abrir({
      titulo: "Etapas do funil de oportunidades", url: "/api/configuracoes/negocios", item: "oportunidade(s)", entrada: false, aoSalvar,
      tipos: { aberta: "Em andamento", ganho: "Ganho", perdido: "Perdido" },
      ajuda: `Etapas do funil comercial. Renomeie, reordene (arraste pela alça ou use as setas) e escolha a cor.
        O tipo define os indicadores: <b>Em andamento</b> entra no valor em negociação; <b>Ganho</b> e <b>Perdido</b> fecham a oportunidade
        (com data e usuário no histórico). O funil precisa de pelo menos uma etapa de cada tipo.`,
    }),
  };
})();

/* Configurações → "Etapas de tarefas e negócios" */
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-cfg-etapas]");
  if (!b) return;
  const modulo = b.dataset.cfgEtapas;
  window.etapas[modulo](() => vencerCache((u) => u.startsWith(modulo === "tarefas" ? "/api/visitas" : "/api/negocios")));
});
