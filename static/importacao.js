"use strict";
/* ==========================================================================
   Tela de importação (separada do cadastro manual): planilha de CLIENTES + planilha de CONTRATOS.

   1. Os dois arquivos são obrigatórios. Cada um é lido no navegador, conferido pelos cabeçalhos (é mesmo a
      planilha de clientes / de contratos?) e enviado em lotes. Colunas: mapeamento padrão salvo ou
      reconhecimento automático.
   2. Com os dois enviados, a validação cruza os contratos com os clientes pelo CPF/CNPJ normalizado
      (/api/importacao/previa, nada é gravado) e mostra o resumo dos dois arquivos.
   3. "Confirmar importação" só fica disponível com os dois arquivos validados e sem bloqueios (contrato sem
      cliente, documento inválido, vínculo incorreto). A gravação é uma única transação: se falhar, nada fica
      gravado.
   4. Relatório: clientes novos/atualizados, contratos novos/atualizados e erros (CSV para Excel).
   Nenhum dado comercial é guardado no navegador (nada de localStorage).
   ========================================================================== */
(function () {
  const PAPEIS = {
    clientes: { titulo: "Planilha de clientes", desc: "Cadastro dos clientes: CPF/CNPJ, razão social, endereço, contato…" },
    contratos: { titulo: "Planilha de contratos", desc: "Contratos: número, documento do cliente, valores e situação." },
  };
  const OUTRO = { clientes: "contratos", contratos: "clientes" };
  const ACEITOS = [".xlsx", ".xls", ".csv"];
  const LINHAS_PARA_IDENTIFICAR = 200;
  const OBRIGATORIOS = {
    clientes: [[["cnpj", "codigo"], "Documento (CPF/CNPJ) ou código do cliente"], [["razao_social", "nome_fantasia"], "Razão social ou nome fantasia"]],
    contratos: [[["numero_contrato"], "Nº (número do contrato)"], [["chave_cliente"], "Documento Cliente"]],
  };
  const tela = { fase: "arquivos", mes: null, arquivos: {}, previa: null, validando: false, erroValidacao: "",
    resultado: null, gravando: false, erroGravacao: "" };

  const post = (url, json) => api(url, { method: "POST", json });
  const extensao = (nome) => (nome.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  const n = (v) => (v || 0).toLocaleString("pt-BR");
  const cartao = (rotulo, valor, cls = "") => `<div class="stat ${cls}"><b>${n(valor)}</b><span>${rotulo}</span></div>`;

  function reiniciar() {
    Object.assign(tela, { fase: "arquivos", mes: state.meta && state.meta.mes_atual, arquivos: {}, previa: null,
      validando: false, erroValidacao: "", resultado: null, gravando: false, erroGravacao: "" });
  }

  /* ---------------------------------------------------------------- 1. envio de cada arquivo */
  function escolher(papel) {
    const inp = Object.assign(document.createElement("input"), { type: "file", accept: ACEITOS.join(","), hidden: true });
    inp.addEventListener("change", () => { const f = inp.files[0]; inp.remove(); if (f) enviarArquivo(papel, f); });
    document.body.appendChild(inp);
    inp.click();
  }

  async function enviarArquivo(papel, arquivo) {
    if (tela.fase === "resultado") reiniciar();
    tela.previa = null; tela.erroValidacao = ""; tela.erroGravacao = "";
    const a = tela.arquivos[papel] = { estado: "lendo", nome: arquivo.name, texto: "Lendo o arquivo…" };
    desenhar();
    try {
      if (!ACEITOS.includes(extensao(arquivo.name))) throw new Error("Formato não aceito (use .xlsx, .xls ou .csv).");
      const lido = await Planilhas.ler(arquivo);
      a.texto = "Conferindo o tipo de planilha…"; desenhar();
      const id = (await post("/api/importacao/identificar", { arquivos: [{ nome: arquivo.name,
        linhas: (lido.abas[0] || []).slice(0, LINHAS_PARA_IDENTIFICAR) }] })).arquivos[0];
      if (id.papel === OUTRO[papel]) throw new Error(`Este arquivo parece ser a ${PAPEIS[OUTRO[papel]].titulo.toLowerCase()}. Envie-o no outro campo.`);
      if (id.papel !== papel) throw new Error(`Não foi possível confirmar que é a ${PAPEIS[papel].titulo.toLowerCase()}: ${id.motivo}`);
      const up = await Planilhas.enviar(post, lido, { papel }, (feitos, total) => {
        if (total > 1) { a.texto = `Enviando… ${Math.round((100 * feitos) / total)}%`; desenhar(); }
      });
      const faltando = OBRIGATORIOS[papel].filter(([campos]) => campos.every((k) => up.mapeamento[k] == null)).map(([, r]) => r);
      if (faltando.length) throw new Error(`Colunas obrigatórias não reconhecidas: ${faltando.join("; ")}. Ajuste o mapeamento em Configurações ou use a importação avançada.`);
      Object.assign(a, { estado: "ok", up, linhas: up.total_linhas, texto: "" });
    } catch (err) {
      Object.assign(a, { estado: "erro", texto: err.message || "Não foi possível ler o arquivo." });
    }
    desenhar();
    if (pronto("clientes") && pronto("contratos")) validar();
  }

  const pronto = (papel) => tela.arquivos[papel] && tela.arquivos[papel].estado === "ok";

  function corpo() {
    const c = tela.arquivos.clientes.up, k = tela.arquivos.contratos.up;
    return {
      clientes: { token: c.token, planilha: c.planilha, mapeamento: c.mapeamento },
      contratos: { token: k.token, planilha: k.planilha, mapeamento: k.mapeamento },
      chave: k.chave || "cnpj", mes_padrao: tela.mes, substituir_vazios: false,
      arquivo_clientes: tela.arquivos.clientes.nome, arquivo_contratos: tela.arquivos.contratos.nome,
    };
  }

  /* ---------------------------------------------------------------- 2. validação cruzada (não grava) */
  async function validar() {
    tela.validando = true; tela.previa = null; tela.erroValidacao = "";
    desenhar();
    try {
      tela.previa = await post("/api/importacao/previa", corpo());
    } catch (err) {
      tela.erroValidacao = err.message;
    }
    tela.validando = false;
    desenhar();
  }

  const podeConfirmar = () => pronto("clientes") && pronto("contratos") && tela.previa && !tela.validando
    && tela.previa.resumo.pode_confirmar && !tela.gravando;

  /* ---------------------------------------------------------------- 3. confirmação (uma transação) */
  async function confirmar() {
    if (!podeConfirmar()) return;
    tela.gravando = true; tela.erroGravacao = "";
    desenhar();
    try {
      const c = corpo();
      const feito = await post("/api/importacao/confirmar", c);
      for (const papel of ["clientes", "contratos"]) {   // primeira importação: guarda o reconhecimento como padrão
        const up = tela.arquivos[papel].up;
        if (!up.configuracao) {
          try {
            await post("/api/importacao/configuracoes/do-arquivo", { papel, token: up.token, planilha: up.planilha,
              mapeamento: up.mapeamento, chave: papel === "contratos" ? c.chave : null });
          } catch { /* o padrão pode ser salvo depois, em Configurações */ }
        }
      }
      tela.resultado = feito;
      tela.fase = "resultado";
      try { await refreshAll(); } catch { /* a lista atualiza na próxima abertura */ }
    } catch (err) {
      const msg = err.message || "Falha ao gravar.";
      tela.erroGravacao = /gravad|alterad/.test(msg) ? msg : `${msg} Nenhum dado foi gravado.`;
    }
    tela.gravando = false;
    desenhar();
  }

  /* ---------------------------------------------------------------- desenho */
  function slot(papel) {
    const p = PAPEIS[papel], a = tela.arquivos[papel];
    const bloqueado = tela.gravando || tela.fase === "resultado";
    let status = `<p class="muted">Nenhum arquivo enviado.</p>`;
    if (a && a.estado === "lendo") status = `<p><span class="spinner"></span> ${esc(a.texto)}</p>`;
    if (a && a.estado === "erro") status = `<div class="notice">${esc(a.texto)}</div>`;
    if (a && a.estado === "ok") status = `<p class="imp-ok">✓ Enviado e validado · ${n(a.linhas)} linha(s)</p>`;
    return `<section class="drop-card imp-slot ${a ? a.estado : "vazio"}" aria-label="${p.titulo}">
      <h3>${p.titulo} <span class="pill">obrigatória</span></h3>
      <p class="muted">${p.desc}</p>
      ${a && a.nome ? `<p class="imp-arquivo">${esc(a.nome)}</p>` : ""}
      ${status}
      <div class="drop-actions"><button type="button" class="btn ${a ? "" : "btn-primary"}" data-escolher="${papel}" ${bloqueado || (a && a.estado === "lendo") ? "disabled" : ""}>
        ${a ? "Trocar arquivo" : "Escolher arquivo"}</button></div>
    </section>`;
  }

  function validacaoHtml() {
    const faltam = ["clientes", "contratos"].filter((p) => !pronto(p));
    if (faltam.length) {
      return `<p class="muted">A validação começa quando os dois arquivos forem enviados. Falta: ${faltam.map((p) => PAPEIS[p].titulo.toLowerCase()).join(" e ")}.</p>`;
    }
    if (tela.validando) return `<p><span class="spinner"></span> Cruzando os contratos com os clientes pelo CPF/CNPJ…</p>`;
    if (tela.erroValidacao) return `<div class="notice">${esc(tela.erroValidacao)}</div>`;
    if (!tela.previa) return "";
    const r = tela.previa.resumo, inc = tela.previa.inconsistencias || [];
    const conta = (planilha, tipo) => inc.filter((i) => i.planilha === planilha && i.tipo === tipo).length;
    const bloq = r.bloqueios || [];
    return `${bloq.length ? `<div class="notice imp-bloqueio"><b>A importação não pode ser confirmada:</b><ul>${bloq.map((b) => `<li>${esc(b.mensagem)}</li>`).join("")}</ul>
        Corrija as planilhas e envie de novo. Os detalhes de cada linha estão no CSV de inconsistências.</div>`
      : `<div class="notice ok-box">Validação concluída: todos os ${n(r.contratos_relacionados)} contrato(s) encontraram o cliente pelo CPF/CNPJ. Nada foi gravado ainda.</div>`}
      <h3 class="imp-sub">Clientes</h3>
      <div class="cards">${cartao("Linhas lidas", r.clientes_lidos)}${cartao("Novos", r.clientes_novos, "new")}
        ${cartao("A atualizar", r.clientes_atualizados, "upd")}${cartao("Sem alteração", r.clientes_sem_alteracao)}
        ${cartao("Sem CPF/CNPJ (pelo nome)", conta("clientes", "sem_documento"), conta("clientes", "sem_documento") ? "warn" : "")}
        ${cartao("Duplicados", conta("clientes", "duplicado"), conta("clientes", "duplicado") ? "warn" : "")}
        ${cartao("Erros", conta("clientes", "invalido") + conta("clientes", "conflito"), conta("clientes", "invalido") + conta("clientes", "conflito") ? "rej" : "")}</div>
      <h3 class="imp-sub">Contratos</h3>
      <div class="cards">${cartao("Linhas lidas", r.contratos_lidos)}${cartao("Relacionados ao cliente", r.contratos_relacionados, "new")}
        ${cartao("Novos", r.contratos_novos, "new")}${cartao("A atualizar", r.contratos_atualizados, "upd")}
        ${cartao("Sem cliente", conta("contratos", "sem_cliente"), conta("contratos", "sem_cliente") ? "rej" : "")}
        ${cartao("Documento/dado inválido", conta("contratos", "invalido"), conta("contratos", "invalido") ? "rej" : "")}
        ${cartao("Vínculo incorreto", conta("contratos", "conflito"), conta("contratos", "conflito") ? "rej" : "")}
        ${cartao("Duplicados", conta("contratos", "duplicado"), conta("contratos", "duplicado") ? "warn" : "")}</div>
      ${(tela.previa.avisos || []).map((w) => `<div class="notice warn-box">${esc(w)}</div>`).join("")}
      ${inc.length ? `<p><button type="button" class="btn btn-sm" id="imp-csv">Baixar inconsistências (CSV para Excel)</button>
        <span class="muted">${n(inc.length)} item(ns)${tela.previa.truncado ? " (até 1.000 por lista)" : ""}.</span></p>` : `<p class="muted">Nenhuma inconsistência.</p>`}`;
  }

  function resultadoHtml() {
    const r = tela.resultado, inc = tela.previa ? tela.previa.inconsistencias || [] : [];
    const erros = inc.filter((i) => ["invalido", "conflito", "duplicado", "sem_cliente"].includes(i.tipo)).length;
    const perfil = r.perfil;
    return `<div class="notice ok-box">Importação concluída. Clientes e contratos foram gravados juntos.</div>
      <div class="cards">${cartao("Clientes novos", r.clientes_novos, "new")}${cartao("Clientes atualizados", r.clientes_atualizados, "upd")}
        ${cartao("Contratos novos", r.contratos_novos, "new")}${cartao("Contratos atualizados", r.contratos_atualizados, "upd")}
        ${cartao("Erros encontrados", erros, erros ? "rej" : "")}</div>
      <p class="muted">${n(r.clientes_sem_alteracao)} cliente(s) e ${n(r.contratos_sem_alteracao)} contrato(s) sem alteração.
        ${r.clientes_sem_documento ? `${n(r.clientes_sem_documento)} cliente(s) sem CPF/CNPJ identificados pelo nome.` : ""}
        ${r.pagamentos_gravados != null ? `Valores de ${esc(monthLabel(tela.mes))} gravados para ${n(r.pagamentos_gravados)} cliente(s).` : ""}</p>
      ${erros ? `<p class="muted">As linhas com erro não foram gravadas e estão no CSV.</p>` : ""}
      ${inc.length ? `<p><button type="button" class="btn btn-sm" id="imp-csv">Baixar relatório de erros e avisos (CSV para Excel)</button></p>` : ""}
      ${perfil && window.perfilDiagnosticoHtml ? `<h3 class="imp-sub">Diagnóstico da identificação</h3>${window.perfilDiagnosticoHtml(perfil.diagnostico)}` : ""}`;
  }

  function desenhar() {
    const box = $("#import-tela");
    if (!box) return;
    const fim = tela.fase === "resultado";
    box.innerHTML = `
      <p class="muted imp-mes">Valores dos contratos no mês de referência: <b>${esc(monthLabel(tela.mes))}</b>.</p>
      <div class="drops">${slot("clientes")}${slot("contratos")}</div>
      <section class="card imp-card"><h2>${fim ? "Resultado da importação" : "Validação dos dois arquivos"}</h2>
        ${fim ? resultadoHtml() : validacaoHtml()}
        ${tela.erroGravacao ? `<div class="notice">${esc(tela.erroGravacao)}</div>` : ""}
        <footer class="imp-foot">
          <button type="button" class="link" id="imp-avancada">Importação avançada (associar colunas manualmente)</button>
          <span class="spacer"></span>
          ${fim ? `<button type="button" class="btn" id="imp-nova">Nova importação</button>
                   <a class="btn btn-primary" href="#clientes">Ver clientes</a>`
                : `<span class="muted">${podeConfirmar() ? "Nada é gravado até você confirmar." : "Disponível depois que os dois arquivos forem validados sem bloqueios."}</span>
                   <button type="button" class="btn btn-primary" id="imp-confirmar" ${podeConfirmar() ? "" : "disabled"}>
                     ${tela.gravando ? `<span class="spinner"></span>Gravando…` : "Confirmar importação"}</button>`}
        </footer>
      </section>`;
  }

  /* CSV com ';' e BOM (abre direto no Excel em português). */
  function baixarCsv() {
    const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const linhas = [["Arquivo", "Planilha", "Linha", "Tipo", "Identificação", "Nome", "Motivo", "Conteúdo da linha"].map(q).join(";")];
    for (const i of (tela.previa && tela.previa.inconsistencias) || []) {
      const arq = (tela.arquivos[i.planilha] || {}).nome || "";
      linhas.push([arq, i.planilha === "contratos" ? "Contratos" : "Clientes", i.linha, i.tipo_rotulo || i.tipo,
        i.identificacao, i.nome, i.motivo, i.conteudo].map(q).join(";"));
    }
    const blob = new Blob(["﻿" + linhas.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: "inconsistencias-importacao.csv" });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function ligar() {
    const box = $("#import-tela");
    if (!box || box.dataset.ligado) return;
    box.dataset.ligado = "1";
    box.addEventListener("click", (e) => {
      const esc_ = e.target.closest("[data-escolher]");
      if (esc_) escolher(esc_.dataset.escolher);
      else if (e.target.closest("#imp-confirmar")) confirmar();
      else if (e.target.closest("#imp-csv")) baixarCsv();
      else if (e.target.closest("#imp-nova")) { reiniciar(); desenhar(); }
      else if (e.target.closest("#imp-avancada")) openImport();
    });
  }

  /* Chamado pela navegação ao abrir a tela de importação. */
  function abrirTela() {
    ligar();
    if (!tela.mes) reiniciar();
    desenhar();
  }

  /* ---------------------------------------------------------------- configuração: fonte do valor pago */
  async function carregarFonte() {
    const box = $("#fonte-body");
    if (!box) return;
    try {
      desenharFonte(await api("/api/configuracoes/fonte-valor", { cache: 30000 }));
    } catch (err) {
      box.innerHTML = `<div class="notice">${esc(err.message)}</div>`;
    }
  }

  function desenharFonte(f) {
    const box = $("#fonte-body");
    const op = (k, t, d) => `<label class="check"><input type="checkbox" data-fonte="${k}" ${f[k] ? "checked" : ""}>
      <span>${t}<small>${d}</small></span></label>`;
    box.innerHTML = `${op("ativo", "Atualizar os valores do mês pela planilha de contratos",
        "Desmarcado: a importação de contratos grava os contratos, mas não altera valores do mês nem classificações.")}
      ${op("excluir_encerrados", "Contrato encerrado conta R$ 0,00 no mês", "Usa a coluna “Encerrado” (Sim/Não).")}
      ${op("excluir_atrasados", "Contrato com parcelas em atraso conta R$ 0,00 no mês", "Usa a coluna “Atrasado” (quantidade de parcelas em atraso).")}
      <div class="curva-actions"><button type="button" class="btn btn-primary" id="fonte-salvar">Salvar fonte do valor pago</button></div>`;
    $("#fonte-salvar").onclick = async () => {
      const corpo = Object.fromEntries($$("[data-fonte]", box).map((c) => [c.dataset.fonte, c.checked]));
      $("#fonte-salvar").disabled = true;
      try {
        const r = await api("/api/configuracoes/fonte-valor", { method: "PUT", json: corpo });
        toast(r.mensagem);
        desenharFonte(r);
      } catch (err) {
        toast(err.message, "error");
        $("#fonte-salvar").disabled = false;
      }
    };
  }

  window.abrirTelaImportacao = abrirTela;
  window.openAutoImport = () => { location.hash = "#importacao"; };
  window.loadFonteValor = carregarFonte;
})();
