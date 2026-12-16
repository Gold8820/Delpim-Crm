/* Configurações > Integrações: Google Agenda (cada usuário conecta a própria conta) e Waze (sem configuração).
   Os tokens nunca chegam ao navegador: esta tela só mostra o e-mail conectado, o estado e as preferências. */
(() => {
  const URL_API = "/api/integracoes/google";
  let est = null;

  const n = (v) => (v || 0).toLocaleString("pt-BR");

  function aviso() {
    // volta do Google: #configuracoes?google=conectado|negado|erro|nao-configurado|sem-usuario
    const h = typeof lerHash === "function" ? lerHash() : { params: {} };
    const r = h.params && h.params.google;
    if (!r) return;
    history.replaceState(null, "", "#configuracoes");
    const msg = {
      conectado: ["Google Agenda conectado. Escolha qual responsável você é para começar a sincronizar.", "success"],
      negado: ["A conexão com o Google foi cancelada.", "error"],
      erro: ["Não foi possível concluir a conexão com o Google. Tente de novo.", "error"],
      "nao-configurado": ["A integração com o Google Agenda ainda não foi configurada pelo administrador.", "error"],
      "sem-usuario": ["Entre no sistema com o seu usuário para conectar a sua agenda.", "error"],
    }[r];
    if (msg) toast(msg[0], msg[1]);
  }

  async function carregar() {
    const box = $("#integracoes-body");
    if (!box) return;
    aviso();
    box.classList.add("carregando");
    try {
      est = await api(URL_API);
      render();
    } catch (err) {
      box.innerHTML = `<div class="notice erro">Não foi possível carregar as integrações: ${esc(err.message)}</div>`;
    } finally { box.classList.remove("carregando"); }
  }

  function render() {
    const box = $("#integracoes-body");
    const c = est.conta;
    const waze = `<div class="int-bloco"><h3>Waze</h3>
      <p class="muted">Não precisa configurar. Cada visita presencial mostra <b>Abrir no Waze</b> com o endereço do cadastro do
        cliente (ou as coordenadas, quando existem). Endereço incompleto mostra um aviso para corrigir o cadastro.</p></div>`;
    let google;
    if (!est.configurado) {
      google = `<div class="notice info">A conexão com o Google Agenda ainda não foi configurada pelo administrador
        (projeto no Google Cloud e segredos do Worker). Depois disso, o botão <b>Conectar Google Agenda</b> aparece aqui.</div>`;
    } else if (!est.usuario) {
      google = `<div class="notice info">Entre no sistema com o seu usuário para conectar a sua agenda.</div>`;
    } else if (!c) {
      google = `<p class="muted">Conecte a <b>sua</b> conta Google: as tarefas em que você é o responsável viram eventos na sua
          agenda, com lembretes. Cada vendedor conecta a própria conta; clientes não recebem convites.</p>
        <a class="btn btn-primary int-conectar" href="/integracoes/google/conectar">Conectar Google Agenda</a>`;
    } else {
      const r = c.resumo || {};
      const vend = est.vendedores.map((v) => `<option value="${esc(v.nome)}"${v.nome === c.vendedor ? " selected" : ""}${v.ocupado ? " disabled" : ""}>${esc(v.nome)}${v.ocupado ? " (outra conta)" : ""}</option>`).join("");
      google = `
        ${c.status === "reconectar" ? `<div class="notice erro">${esc(c.ultimo_erro || "O acesso à agenda expirou.")}
          <a class="btn btn-sm" href="/integracoes/google/conectar">Conectar de novo</a></div>` : ""}
        <p class="int-conta"><span class="g-sync g-${c.status === "ativo" ? "ok" : "erro"}">${c.status === "ativo" ? "Conectado" : "Reconectar"}</span>
          <b>${esc(c.google_email || "conta Google")}</b>
          <span class="muted">desde ${esc(dataHora(c.conectado_em))}</span></p>
        ${c.vendedor ? "" : `<div class="notice aviso">Escolha qual responsável você é: sem isso nenhuma tarefa é enviada.</div>`}
        <form id="int-form" class="int-form" novalidate>
          <label class="filter"><span>Sou o responsável</span><select name="vendedor"><option value="">— escolha —</option>${vend}</select>
            <small class="field-error" data-erro="vendedor"></small></label>
          <fieldset class="int-lembretes"><legend>Lembretes (até ${est.max_lembretes})</legend>
            ${est.opcoes_lembrete.map((o) => `<label><input type="checkbox" name="lembrete" value="${o.minutos}"${c.lembretes.includes(o.minutos) ? " checked" : ""}> ${esc(o.rotulo)}</label>`).join("")}
            <small class="field-error" data-erro="lembretes"></small></fieldset>
          <label class="filter"><span>Duração do evento</span><select name="duracao">
            ${est.duracoes.map((d) => `<option value="${d}"${d === c.duracao ? " selected" : ""}>${d} minutos</option>`).join("")}</select></label>
          <div class="int-acoes"><button type="submit" class="btn btn-primary">Salvar preferências</button></div>
        </form>
        <p class="help">Os lembretes aparecem conforme as notificações da sua agenda e do seu celular. Tarefa sem horário vira
          evento de dia inteiro. Só tarefas de hoje em diante (até 6 meses) são enviadas.</p>
        <div class="int-resumo">
          <span><b>${n(r.sincronizado)}</b> sincronizada(s)</span><span><b>${n(r.pendente)}</b> pendente(s)</span>
          <span class="${r.erro ? "int-erro" : ""}"><b>${n(r.erro)}</b> com erro</span><span><b>${n(r.cancelado)}</b> cancelada(s)</span>
        </div>
        <div class="int-acoes">
          <button type="button" class="btn" data-int="sincronizar">Sincronizar agora</button>
          ${r.erro ? `<button type="button" class="btn" data-int="tentar">Tentar de novo os erros</button>` : ""}
          <span class="spacer"></span>
          <button type="button" class="btn btn-danger-outline" data-int="desconectar">Desconectar</button>
        </div>`;
    }
    box.innerHTML = `<div class="int-bloco"><h3>Google Agenda</h3>${google}</div>${waze}`;
  }

  const dataHora = (s) => { try { return new Date(s).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }); } catch { return s || ""; } };

  async function salvar(form) {
    $$("[data-erro]", form).forEach((e) => { e.textContent = ""; });
    const corpo = {
      vendedor: form.vendedor.value,
      lembretes: $$("input[name=lembrete]:checked", form).map((i) => +i.value),
      duracao: +form.duracao.value,
    };
    const b = form.querySelector("[type=submit]");
    b.disabled = true;
    try {
      est = await api(URL_API, { method: "PUT", json: corpo });
      toast("Preferências salvas. As tarefas são enviadas à sua agenda em seguida.");
      render();
      sincronizar(false, true);
    } catch (err) {
      for (const [k, m] of Object.entries(err.fields || {})) { const el = form.querySelector(`[data-erro="${k}"]`); if (el) el.textContent = m; }
      toast(err.message, "error");
      b.disabled = false;
    }
  }

  async function sincronizar(forcar, silencioso = false) {
    const box = $("#integracoes-body");
    box.classList.add("carregando");
    try {
      let total = 0, erros = 0;
      for (let i = 0; i < 10; i++) {                 // lotes de até 20 chamadas ao Google
        const r = await api(`${URL_API}/sincronizar`, { method: "POST", json: { forcar: forcar && i === 0 }, manterCache: true });
        total += r.feitos; erros += r.erros;
        if (!r.restantes || !r.feitos) break;
      }
      if (total) document.dispatchEvent(new Event("google-sincronizado"));
      if (!silencioso || erros) toast(erros ? `${total} enviada(s); ${erros} com erro (veja a mensagem na tarefa).` : `${total} tarefa(s) enviada(s) ao Google Agenda.`, erros ? "error" : "success");
      est = await api(URL_API);
      render();
    } catch (err) { toast(err.message, "error"); } finally { box.classList.remove("carregando"); }
  }

  function desconectar() {
    confirmDialog({
      title: "Desconectar Google Agenda",
      html: "O sistema deixa de enviar tarefas para a sua agenda e o acesso é revogado no Google. <b>Os eventos já criados continuam na sua agenda</b> (apague-os por lá, se quiser).",
      label: "Desconectar",
      action: async () => { est = await api(URL_API, { method: "DELETE" }); toast("Google Agenda desconectado."); render(); },
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const box = $("#integracoes-body");
    if (!box) return;
    box.addEventListener("submit", (e) => { if (e.target.id === "int-form") { e.preventDefault(); salvar(e.target); } });
    box.addEventListener("click", (e) => {
      const b = e.target.closest("[data-int]");
      if (!b) return;
      if (b.dataset.int === "sincronizar") sincronizar(false);
      else if (b.dataset.int === "tentar") sincronizar(true);
      else if (b.dataset.int === "desconectar") desconectar();
    });
  });
  window.loadIntegracoes = carregar;
})();
