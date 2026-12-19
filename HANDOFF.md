# HANDOFF — Sistema de Inteligência Geográfica Comercial (continuar a programação)

Documento para outro Claude (ou desenvolvedor) continuar de onde parou. Idioma do sistema: **português brasileiro**. Valores em R$. Interface SaaS limpa e simples. **Não antecipar módulos futuros.**

## 1. O que é o projeto
Sistema web interno de clientes (Flask + Gunicorn no Render + PostgreSQL/Supabase + HTML/JS puro, sem dependências externas no front). Rodar: `pip install -r requirements.txt && python run.py` → http://127.0.0.1:5000. Dados em `data/clientes.db` (variável `CLIENTES_DATA_DIR` muda a pasta). Testes: `python -m pytest -q`.

Fora de escopo (futuro, NÃO fazer agora): mapas, geolocalização, rotas, integração com CRM (Agendor), relatórios. (Calendário de visitas: feito na rodada 20, a pedido do usuário.)

## 2. Etapa 1 (CONCLUÍDA e entregue)
Tela "Clientes": tabela (código, cliente, CNPJ, cidade, estado, segmento, vendedor, valor do mês, classificação), busca por nome/código/CNPJ (sem acento), filtros (classificação, segmento, mês), ordenação, paginação; cadastro manual/edição/exclusão com confirmação; importação de uma planilha (xlsx/CSV) com mapeamento de colunas, prévia, duplicidades (por código ou CNPJ), tudo-ou-nada.
Classificação pelo valor do mês: A+ ≥ R$1.000 · A 400–999,99 · B 180–399,99 · C ≤ 179,99. Valor não informado = **sem classificação** (nunca vira C). Valores guardados em centavos, um por cliente/mês (histórico); novo total do mesmo mês **substitui**, nunca soma. Células vazias na planilha **preservam** dados (salvo opção "substituir vazios").

## 3. Etapa 2 (IMPLEMENTADA e validada com as planilhas reais) — pedido do usuário
Melhorar o módulo de importação SEM reconstruir o app, preservando cadastros/banco:
1. Importar **duas planilhas separadas** (clientes + contratos), cada uma xlsx ou CSV.
2. Relacionar automaticamente por **CNPJ** (preferencial; ou código), ignorando pontos/barras/traços. Um cliente → vários contratos; sem duplicar clientes. Sem correspondência → **relatório de inconsistências**.
3. **"Definir como padrão"** na tela de associação de colunas: salva o mapeamento permanentemente. Tela de **Configurações de importação**: ver mapeamentos, qual é o padrão (separado para clientes e contratos), editar, mudar o padrão, excluir.
4. Próximas importações: reconhecer colunas e aplicar o padrão automaticamente (usuário só escolhe os 2 arquivos e avança). Se o cabeçalho mudou, destacar **somente** os campos a corrigir, mantendo o resto. Associação **por nome do cabeçalho**, não por posição.
5. Prévia com resumo: total de clientes, de contratos, contratos relacionados, clientes sem correspondência, duplicados, inválidos. Só grava após confirmar.
6. Atualizar sem duplicar; não apagar dado por célula vazia; contrato identificado por **número do contrato** (não duplicar em importações semanais); **"Valor Parcela Futuro" NUNCA é usado automaticamente como valor mensal** — o usuário escolhe qual coluna é o valor mensal.

## 4. ESTADO ATUAL

### Rodada 36 — "Negócios" passa a se chamar "Oportunidades" (só na interface)
- Menu, título, botões, diálogos, mensagens, Configurações, perfil do cliente, cartão e diálogo da tarefa, CSV de
  atividades (coluna "Oportunidade"). Endereço exibido `#oportunidades`; `#negocios` continua valendo (lerHash).
- NADA mudou no banco nem na API: tabelas `negocios`/`negocios_historico`, `/api/negocios`, `negocio_id`, chave
  `funil_negocios`, nomes internos (negocios.js, view-deals). Primeira etapa padrão: "Nova oportunidade" (id `novo`);
  o Supabase não tinha etapas salvas, então aparece o nome novo. Etapas salvas mantêm o nome que o usuário deu.

### Rodada 36 — Carteira = clientes com contrato
- Tela Clientes: "Clientes na carteira" = clientes com ≥1 contrato (antes contava todos os cadastrados);
  "Contratos na carteira" = contratos um a um; "Sem contrato" = fora da carteira. `/api/perfil/diagnostico` ganhou
  `carteira` {clientes, contratos, fora_da_carteira, contratos_sem_cliente, numeros_duplicados}.
- Supabase (19/12/2026): 1.279 cadastrados, 485 na carteira, 794 sem contrato, 515 contratos, 25 clientes com mais de
  um (máx. 5), 0 contrato sem cliente, 0 número duplicado (nem normalizado), 0 CPF/CNPJ repetido.
- Relatórios: subtítulo diz "cadastrado(s)" (era "na carteira"); Início continua com "Contratos na carteira".

### Rodada 37 — Listagem de atividades ajustada à referência do Agendor
- "+ Adicionar atividade" (com seta de tipo) no fim da barra de filtros; linha de baixo: "Ordenado por: … · N
  atividades" à esquerda; pesquisa, Etapa e Responsável à direita (o botão "Etapas" saiu daqui: fica em Configurações).
- Cartão: ícone em círculo + nome + "Criada em dd/mm/aaaa às hh:mm"; à direita "Prazo: dd/mm/aaaa às hh:mm" e
  Finalizar; rodapé: criada por, responsáveis, etapa, Waze, Google, editar e excluir. Excluir sempre aparece; quando
  não pode, fica apagado e explica o motivo ao clicar (histórico / automática → Cancelada).

### Rodada 35 — Tarefas · Listagem em cartões de atividade (referência: Agendor)
- Cabeçalho "Atividades" (Listagem e Calendário): Importar, Exportar, Listagem | Calendário, "Integrar com Google Agenda"
  (abre Configurações → Integrações).
- Barra: tipo por ícones (presencial, WhatsApp, HOMIO; clicar de novo limpa), Todas | Pendentes | Finalizadas (status
  agendada / realizada; só filtram), "Agendadas para / Criadas em / Finalizadas em" + período (`campo` = data, criado,
  realizada em `visitas._filtro_lista`).
- Linha: "+ Adicionar atividade" com menu de tipo, pesquisa, ordem (padrão "mais urgentes primeiro" =
  `ORDENS["urgentes"]`: pendentes por prazo, depois encerradas), total, Etapa, Responsável, Etapas.
- Cartão (`cartaoTarefa` em calendario.js): topo cliente + negócio; tipo, "Criada dd/mmm hh:mm", etapa, Google; prazo
  (amarelo, azul hoje, vermelho atrasado) e caixa Finalizar (mesma regra de antes: horário real no servidor);
  observações; rodapé Criada por / Responsáveis (iniciais), etapa, editar, excluir.
- Nova coluna `visitas.criado_por` (seção 6h do SQL). Antigas: "—"; automáticas: "Sistema". `criado_br` = criado_em
  convertido para Brasília (criado_em segue o relógio do servidor, UTC no Worker).
- Excluir (`DELETE /api/visitas/<id>`): só manual e pendente; realizada/cancelada/não realizada = histórico (409);
  automática → usar a etapa Cancelada (409). O Google cancela o evento na reconciliação.
- Exportar: `GET /api/visitas/exportar.csv` com os filtros da lista (até 20.000).
- Importar: planilha lida no navegador (planilhas.js) → `POST /api/visitas/importar` confere (cliente por CPF/CNPJ ou
  código, data, hora, tipo) e só grava com `confirmar` e zero erros; repetidas (cliente+data+hora+tipo) ignoradas;
  até 2.000 linhas; gravação em lote (jsonb_to_recordset). Modelo: `/api/visitas/importacao/modelo.csv`.
- Testes: tests/test_atividades.py; test_visitas ajustado (excluir realizada → 409 em vez de 405).

### Rodada 34 — Calendário dentro de Tarefas, ordem dos cartões, tarefas ligadas a negócios
- Menu com 7 itens (Calendário saiu): `#calendario` continua existindo, mas é a visualização "Calendário" de Tarefas (título "Tarefas", menu Tarefas aceso). Calendário ganhou a vista **Semana** (domingo a sábado, todas as tarefas do dia, sem "+ mais").
- Lista de tarefas: **Ordenar** (data ↑/↓, cliente, responsável, tipo) — `GET /api/visitas?ordem=` (`visitas.ORDENS`; chave desconhecida = data).
- **Tarefa ↔ negócio:** coluna nova `visitas.negocio_id` (FK negocios ON DELETE SET NULL, índice parcial `idx_visitas_negocio`). Opcional; o negócio precisa ser do MESMO cliente da tarefa (`visitas._negocio`). Ligar uma tarefa automática a um negócio a marca como ajustada. Não muda a etapa do negócio nem cria negócio. Diálogo da tarefa tem o campo "Oportunidade (Negócios)"; cartão da lista mostra "Negócio: …" (abre o negócio). Diálogo do negócio lista as tarefas dele (`GET /api/negocios/<id>` traz `tarefas`/`tarefas_total`) e tem "+ Nova tarefa" (precisa de cliente cadastrado) e "Abrir cadastro do cliente".
- **Ordem dos cartões** em Negócios: `negocios.ordem` (float). Novo/entrou na etapa pelo diálogo = topo. `POST /api/negocios/<id>/mover {etapa, antes_de}` (`negocios.mover`) renumera a etapa inteira (0,1,2…) numa consulta; só reordenar não vai para o histórico. Arrastar mostra uma linha onde o cartão entra; um cartão em gravação não aceita outro movimento.
- Filtros do funil: responsável, **período da previsão de fechamento** (vencida em aberto, este mês, 30 dias, próximo mês, personalizado) e **etapa** (as outras colunas ficam vazias). `GET /api/negocios?de=&ate=&vencidos=1&etapa=`.
- Supabase: a seção 6g do `scripts/supabase_cloudflare.sql` agora inclui `negocios.ordem` e `visitas.negocio_id` (+ índice). Ainda NÃO aplicada.

### Rodada 33 — Negócios (funil) separado de Tarefas (lista + calendário)
- **Negócios** (`#negocios`, menu entre Tarefas e Calendário): funil de OPORTUNIDADES comerciais em Kanban. Não é tarefa nem contrato: nada cria/converte tarefas ou contratos. Tabelas novas `negocios` (titulo, cliente_id opcional ON DELETE SET NULL, empresa — guarda o nome do cliente escolhido, contato, valor_centavos, vendedor, etapa, previsao_fechamento, observacoes, fechado_em, criado_por) e `negocios_historico` (só inclusão). Etapas em `configuracoes_sistema` (chave `funil_negocios`), tipos `aberta`/`ganho`/`perdido` (os três obrigatórios). Entrar em ganho/perdido grava `fechado_em` (Brasília); voltar para aberta apaga. Indicadores: total, em negociação (qtd/valor), ganhos, perdidos — com os filtros (responsável, pesquisa). API: `GET/POST /api/negocios`, `GET/PUT/DELETE /api/negocios/<id>`, `POST /api/negocios/<id>/mover`, `GET/PUT /api/configuracoes/negocios`. Código: `clientes/negocios.py`, `static/negocios.js`. Perfil do cliente tem a seção "Negócios" (+ Novo negócio já com o cliente).
- **Tarefas** deixou de ter o quadro: **Lista | Calendário** (rodada 34: o Calendário saiu do menu; é só a visualização de Tarefas). Lista com abas por etapa (Todas, Pendente, Em andamento, Em tratamento, Realizada, Não realizada, Cancelada — as etapas configuráveis de antes), pesquisa (cliente, responsável, observações; sem acento) e troca de etapa direto no cartão (`POST /api/visitas/<id>/mover`, mesmo histórico). `GET /api/visitas` aceita `etapa` e `q` e devolve `etapas` na consulta paginada. `/api/visitas/quadro` continua no servidor (sem uso na tela).
- Diálogo de etapas único (`static/etapas.js`) para tarefas e negócios; validação única no servidor (`quadro.normalizar_colunas`). Configurações → "Etapas de tarefas e negócios".
- Menu: abaixo de 1240 px some o nome do sistema; abaixo de 960 px só ícones (com dica).
- **Supabase:** seção 6g de `scripts/supabase_cloudflare.sql` (duas tabelas novas, RLS, `app_clientes` com CRUD em negocios e SELECT/INSERT no histórico). O dev só pode receber este código depois dessas tabelas existirem.

### Rodada 31 — Finalizar tarefas pelo calendário (horário real)
- Clique na tarefa no mês do calendário: painel pequeno (cliente, data/hora agendadas, responsável, endereço + Waze,
  Editar, FINALIZAR). Editar abre o diálogo de sempre. No celular o painel fica embaixo da tela.
- visitas.finalizada_em (TEXT ISO com fuso, ex. 2026-12-16T14:35:12-03:00) e finalizada_por (e-mail do login):
  gerados no servidor (visitas.momento_finalizacao) — o navegador não manda horário. Supabase: migração 6f aplicada
  (só ADD COLUMN; tarefas antigas ficam com NULL e o painel mostra a data da realização).
- Finalizar vale antes, no dia ou depois da data agendada (o quadro também deixou de recusar tarefa futura). A data e
  a hora agendadas nunca mudam. realizada_em (e a última visita do cliente) = dia REAL da finalização, salvo se a
  pessoa informar outra data no diálogo. Criar uma tarefa já como realizada (registro de visita passada) continua
  usando a data da tarefa. Reabrir pelo quadro limpa finalizada_em/por.
- visitas.hoje()/agora() no horário de Brasília (UTC-3 fixo): no Worker (UTC) date.today() virava o dia seguinte às 21h.

### Rodada 30 — Auditoria de desempenho (salvar tarefas, consultas por requisição)
- Causa principal: cada consulta SQL é uma ida e volta Worker→Hyperdrive→Supabase (us-east-2). Salvar uma tarefa
  fazia 28 consultas (mover no quadro: 30), lendo a mesma tarefa 7× e a mesma configuração 7×, e devolvia o histórico
  inteiro do cliente. Agora 9 (mover: 11) e a resposta tem ~0,9 KB (era ~8,7 KB).
- `db.Conexao` (get_db): memória por requisição de leituras repetidas — `lembrar(db, chave, tabela, calcular)`.
  Apagada por INSERT/UPDATE que cite a tabela; DELETE, DDL, cursor() e rollback apagam tudo. Devolve cópia.
  Usada em visitas.load_config, quadro.load, repository.latest_month, curvas_atuais (≤50 ids), _valores_distintos.
- Respostas de salvar tarefa: só `visita`; `cliente` (resumo + histórico) só com `?resumo=1` (ficha do cliente).
- /api/meta: 6 consultas DISTINCT viraram 1 (UNION ALL) — eram as mais caras no pg_stat_statements do Supabase.
  Início: alertas(listas=False) (sem listas que a tela não mostra). Contagens de alertas numa consulta só.
- Tela Tarefas: editar fecha o diálogo na hora, o cartão fica "salvando" (sem clique) até o servidor confirmar; falha
  → cartão volta e o diálogo reabre com o que foi digitado e o erro. Clique duplo/Enter: uma gravação só. Depois de
  gravar, a tarefa entra no lugar no quadro/lista guardados e só a visualização aberta confere com o banco.
  Antes: o quadro redesenhava a versão VELHA por ~1 ida e volta e buscava quadro + lista + Google.
- Envio ao Google após gravar só quando /api/meta diz `google_agenda: true` (integração configurada).
- Sem a integração configurada, as listas e a tela Integrações não tocam nas tabelas google_* (o código pode ir para
  o dev antes da migração 6e). PUT/DELETE /api/integracoes/google → 409 sem configuração.
- Testes: tests/test_desempenho.py (orçamento de consultas ao salvar, resposta do mover, memória da requisição).

### Rodada 29 — Waze e Google Agenda
- **Waze** (`google_agenda.endereco`): link oficial `https://www.waze.com/ul` — coordenadas válidas (dentro do Brasil,
  não 0,0) com `ll=`; senão endereço completo (logradouro, número, bairro, cidade, UF, CEP) com `q=`. Falta
  logradouro/número/cidade/UF → sem link, aviso "Endereço incompleto · corrigir cadastro". Só visita presencial.
  Toda visita serializada traz `endereco` {texto, completo, faltando, coordenadas, waze} e `google` {estado, erro}.
- **Calendário > Dia** virou roteiro: ordem por horário, endereço, Waze em cada visita, faixa "Próxima visita"
  (primeira presencial agendada), Finalizar/Editar. Cartões da lista de Tarefas ganharam Waze + indicador Google.
- **Google Agenda** (`clientes/google_agenda.py`, `static/integracoes.js`, Configurações > Integrações):
  OAuth 2.0 por usuário (state + PKCE, `access_type=offline`, escopos `openid email calendar.events`); tokens
  cifrados (HMAC-SHA256 CTR + tag, chave `GOOGLE_TOKEN_KEY`); tabelas `google_contas` e `google_eventos`
  (sem FK: tarefa apagada ainda cancela o evento). Reconciliação: compara a impressão digital (`_VERSAO`, md5 do
  conteúdo) com o enviado; id de evento determinístico `sc<ns>v<id>` (ns sorteado por banco em
  configuracoes_sistema `google_integracao`) → PUT; 404 → POST; 409 → PUT. Nunca duplica.
  Envia: agendadas de hoje até +180 dias do responsável ligado; atualiza até 30 dias para trás; cancelada,
  excluída ou trocada de responsável → DELETE. Erro → `erro` (até 5 tentativas automáticas; "Tentar de novo"
  zera). Token revogado/ilegível → conta `reconectar`. Dispara: após gravar tarefa/cliente (tela, em segundo
  plano, `manterCache`), botão "Sincronizar agora", Cron do Worker dev a cada 15 min (`scheduled` em
  src/worker.py). Sem segredos configurados: não chama o Google.
- Configuração manual: ver **GOOGLE_AGENDA.md**. DDL: scripts/supabase_cloudflare.sql seção 6e.
- Testes: tests/test_google_agenda.py (Google simulado).

### Rodada 28 — Tarefas sem travar + celular
- **Bloqueio/tela errada:** resposta atrasada da Lista desenhava por cima do Quadro (e vice-versa) — o desenho agora confere a
  visualização escolhida. Redesenho no meio de um arrasto (atualização em segundo plano) trocava o HTML e deixava o arrasto
  preso: agora espera o fim do arrasto (`limparArrasto`, `dragend` no documento, arrasto abandonado expira em 60 s).
  Trocar de tela fecha qualquer `dialog` aberto (o fundo escuro do modal bloqueia a página). A barra de carregamento de uma
  área só é tirada pela última busca dela (`box._carga`). `salvando` sempre sai do cartão (`finally`).
- **Celular (≤760 px):** quadro mostra uma coluna por vez, com abas roláveis (nome + total) e troca deslizando o dedo;
  "Mover para" em cada cartão. Filtros de Tarefas recolhidos no botão "Filtros (n)".
- **Toque:** sem `draggable` em telas só de toque; em tablet (várias colunas) segurar ~0,4 s e arrastar move a tarefa
  (`ligarToque`). Botões pequenos ganham ≥36 px em telas de toque/celular; ações das linhas sempre visíveis.
- Auditoria (375, 768, 1024 px): nenhuma tela com rolagem horizontal da página; diálogos dentro da tela.

### Rodada 27 — Tarefas: troca de visualização sem nova consulta
- Causa da demora: (1) qualquer gravação apagava TODO o cache (`cacheApi.clear()`), então a próxima troca de aba
  buscava tudo de novo com a tela em carregamento; (2) depois de cada arraste o quadro inteiro era buscado de novo;
  (3) abrir o quadro fazia 2× `/api/configuracoes/quadro` (7 consultas cada, com contagem por coluna) só para ter
  os nomes das colunas; (4) dados valiam só 15 s.
- Agora: gravações só *vencem* o cache (`vencerCache()`, entradas ficam com t=0): a tela mostra o que já tinha e
  confere em segundo plano. Mover cartão atualiza o cartão com a resposta do servidor e corrige o quadro guardado
  e as listas guardadas no lugar (`aplicarMovida`), sem buscar o quadro. As colunas vêm na própria resposta do
  quadro (config completa só no diálogo "Colunas do quadro"). A outra visualização é pré-carregada em segundo plano
  (`preCarregar`, chave `tarefas-pre`). Validade das tarefas: 60 s (`FRESCO_TAREFAS`). Quadro: 5 consultas (era 6).
- Medido (900 ms artificiais por requisição): abrir Tarefas 3 → 2 requisições; trocas Quadro/Lista 0 req. e < 10 ms;
  após arrastar, trocar para Lista: antes 3 req. e 6,4 s em carregamento, agora aparece na hora (1 conferência).

### Rodada 26 — Tarefas: um quadro só com o fluxo completo
- Sem os botões Todas/Pendentes/Finalizadas: a tela Tarefas abre no **Quadro** com todas as colunas sempre
  visíveis (mesmo vazias e mesmo com o filtro "Atrasadas"); a Lista continua como alternativa, também com todas.
  Atalhos do Início com `situacao=` são ignorados. As 6 colunas cabem lado a lado a partir de ~1280px.
- Pelo quadro qualquer tarefa vai para qualquer coluna, inclusive **reabrir uma realizada**
  (`visitas.atualizar(..., reabrir=True)`): `realizada_em` volta a nulo, a última visita do cliente é recalculada pelas
  visitas que continuam realizadas (mesma regra `_atualizar_ultima`) e a mudança fica em `visitas_historico`.
  Fora do quadro (PUT /api/visitas/<id>) a realizada continua travada. Data futura continua sem poder concluir.

### Rodada 25 — Clientes em cartões
- Botões *Tabela | Cartões* na lista de clientes. Os cartões usam a mesma resposta de `/api/clientes` (mesma
  pesquisa, filtros, ordem e paginação): classe, código, nome/razão social, tipo e regiões, cidade/UF, vendedor e
  valor no mês; clique abre o perfil, com botões Editar e Excluir. A escolha de colunas fica oculta nos cartões.
  A escolha da visualização fica só na memória da página (volta para Tabela ao recarregar). Só front-end.

### Rodada 24 — Tarefas em quadro Kanban (colunas personalizáveis)
- **Tela Tarefas:** botões *Lista | Quadro*. Os filtros (situação, responsável, tipo, período) valem para os dois.
  Quadro = uma coluna por etapa, 30 cartões por coluna + "Carregar mais". Arrastar o cartão grava no banco
  (`POST /api/visitas/<id>/mover {etapa}`); o cartão fica "salvando" e volta para a coluna original se a gravação
  falhar. Em telas < 760px as colunas empilham e cada cartão tem o seletor "Mover para".
- **Modelo:** `visitas.status` continua sendo o estado de negócio (agenda, alertas, relatórios e geração automática
  não mudaram). Nova coluna `visitas.etapa` (nula = coluna de *entrada* do tipo). Cada coluna tem um tipo:
  aberta→agendada, concluida→realizada, cancelada→cancelada, nao_realizada→nao_realizada (sem coluna desse tipo,
  as não realizadas aparecem na entrada das canceladas). Regras mantidas: realizada não volta (409), data futura não
  conclui (409), só presencial atualiza a última visita. Tarefa automática movida no quadro vira `ajustada`.
- **Colunas** em `configuracoes_sistema` (chave `quadro_tarefas`), editadas no botão "Colunas do quadro"
  (`GET/PUT /api/configuracoes/quadro`): renomear, criar, excluir, ordenar (arrastar ou setas), cor (paleta fixa),
  coluna de entrada. Obrigatório ao menos uma coluna Em aberto, Concluída e Cancelada; o tipo de uma coluna salva
  não muda (crie outra). Excluir coluna com tarefas → 409 com `campos.destinos`; o destino tem de ser do mesmo tipo.
- **Histórico:** tabela `visitas_historico` (só SELECT/INSERT para app_clientes, RLS), gravada em qualquer mudança
  de etapa/status (quadro, diálogo, Finalizar da lista, exclusão de coluna) com data e `g.usuario_email`.
  Aparece no diálogo da tarefa (`GET /api/visitas/<id>/historico`).
- **Supabase:** seção 6d de `scripts/supabase_cloudflare.sql` (só adições). Precisa ser aplicada antes do deploy.
- Testes: `tests/test_quadro.py` (13).

### Rodada 23 — Início, Tarefas, perfil do cliente, Relatórios e abertura sob demanda
- **Menu:** Início · Clientes · Tarefas · Calendário · Relatórios · Importação · Configurações. Endereços:
  `#inicio`, `#cliente/<id>`, `#tarefas?periodo=hoje&situacao=pendentes&tipo=presencial`,
  `#clientes?classificacao=A&regiao1=...` (atalhos aplicam o filtro e limpam o endereço). Tela padrão: Início.
- **Abertura sob demanda:** `GET /api/inicio?incluir=painel|clientes&meta=0|1` traz só o que a tela aberta usa.
  Tarefas, Calendário, Relatórios e perfil buscam os dados em paralelo com os metadados (evento `meta-carregada`
  completa as listas de filtros). Cada tela = 1 requisição na primeira visita, 0 ao voltar (cache de 15–30 s,
  apagado em qualquer gravação). `api(url, {chave})` cancela a requisição anterior da mesma tela (AbortController).
- **Início** (`clientes/painel.py::painel`, `GET /api/painel`): total, clientes por curva (mês mais recente),
  visitas de hoje, tarefas pendentes, visitas atrasadas, A+/A sem acompanhamento (mesma regra de
  `visitas.alertas`), agenda de hoje (Finalizar) e atividades recentes (tarefas manuais/concluídas + importações;
  as tarefas automáticas não entram). Indicadores levam à lista correspondente.
- **Tarefas:** aba própria (antes era uma vista do Calendário): cartões, Todas/Pendentes/Finalizadas, responsável,
  tipo, período (qualquer data, hoje, 7/30 dias, este mês, atrasadas, personalizado), Finalizar, 30 por página.
- **Perfil do cliente** (`#cliente/<id>`, clique na linha da lista): resumo (valor, contratos, última e próxima
  visita), dados cadastrais, informações comerciais + valores mensais, contratos, próximas visitas (Finalizar),
  frequência da tabela, histórico de visitas, observações; Editar usa o mesmo formulário de antes.
- **Relatórios** (`painel.relatorios`, `GET /api/relatorios`): mesmos filtros da lista (`repository._where`):
  curva, visitas realizadas/pendentes (6 meses), desempenho por vendedor, Região 1 e Região 2 em tabelas separadas,
  evolução comercial (12 meses) e clientes sem visita presencial há N dias. Linhas abrem a lista filtrada.
- A lista de clientes não envia mais `dados_extras` (só a ficha usa): resposta ~30% menor.
- **Mapa não foi feito:** as colunas `latitude/longitude` existem mas nenhum cliente tem coordenadas (não há
  geocodificação no sistema). Não foram inventadas.
- Testes: `tests/test_painel_relatorios.py`.

### Rodada 22 — Desempenho e padrão visual
- **Causa da demora:** cada requisição ao Worker custa ~0,4 s fixos (medido: `/api/meta` sem login 0,21–0,93 s,
  `/healthz` 0,42–0,55 s), e as telas faziam muitas requisições, algumas em sequência: abertura = 4 (sessão, meta,
  e só depois clientes + diagnóstico); Configurações = 6 a cada visita; Calendário = 2 a cada visita e só depois de
  esperar meta + clientes. As consultas em si são rápidas (40–80 ms localmente, ~40 ms disso é abrir a conexão).
- **Rotas agregadas** (mesmo conteúdo das rotas individuais, testado em `tests/test_desempenho.py`):
  `GET /api/inicio` (sessão + meta + diagnóstico + 1ª página de clientes), `GET /api/configuracoes/tela`
  (as 6 seções), `GET /api/visitas/tela` (tarefas + alertas + tipos; com `pagina`/`por_pagina` devolve `total`).
- **Cache de leitura no navegador** (`api(url, {cache: ms})` e `carregarSecao` em app.js): só em memória (nada em
  localStorage), prazo curto (15–30 s) e apagado inteiro em qualquer POST/PUT/DELETE bem-sucedido. Telas já vistas
  aparecem na hora e são conferidas em seguida; erro de atualização vira aviso (não esconde).
- Abertura não espera a lista para mostrar Calendário/Configurações; voltar à aba Calendário não reconstrói a tela.
- **Visual:** navegação superior (`.appbar/.topnav`, ícone + nome, aba ativa sublinhada; em celular só ícones),
  menos sombras/bordas, indicadores numa faixa única, seletor "Ordenar" na lista de clientes, barra de carregamento
  discreta só na área que carrega (`.carregando`), erro com "Tentar de novo" na agenda.
- **Tarefas** (Calendário → aba "Tarefas"): cartões com tipo, cliente, prazo, responsável, observações; filtros
  Todas/Pendentes/Finalizadas, responsável, tipo e período (mês exibido, 7/30 dias, atrasadas, personalizado);
  botão **Finalizar** direto no cartão (mesma regra: só presencial atualiza a última visita); paginação de 30.

### Rodada 21 — Tabela oficial de frequência (Zona Leste) e tipos de tarefa
- Substitui a regra da rodada 20 ("última visita + intervalo em meses" e "visitas iniciais manuais"), a pedido do
  usuário. Agora: regras região × curva × tipo × meses em `configuracoes_sistema.agenda_visitas.regras`; sem regras
  salvas vale `visitas.REGRAS_OFICIAIS` (Zona Leste). Tipos: presencial ●, whatsapp ◆, homio ✉ (rótulo/descrição
  editáveis; HOMIO sem significado presumido).
- Decisões do usuário: tarefa no 1º dia útil do mês (configurável `dia_util`), horizonte de 12 meses
  (`horizonte_meses`), só visita presencial atualiza `ultima_visita_realizada`, regra antiga removida.
- Dia útil: seg–sex fora feriados nacionais fixos e Sexta-feira Santa (`FERIADOS_FIXOS`, `_pascoa`). Mês em curso com o
  dia já passado: tarefa nasce para hoje.
- Tabela `visitas`: colunas `tipo`, `competencia` (AAAA-MM da regra), `regiao`, `ajustada`; índice único
  `uq_visitas_automatica_mes (cliente_id, tipo, competencia) WHERE origem='automatica'`. `sincronizar()` cria,
  remarca (data/curva/região) e retira só automáticas futuras agendadas não ajustadas; tarefa do usuário no mesmo
  tipo/mês (qualquer status) substitui a automática. No Supabase: DELETE concedido + política RESTRICTIVE
  `visitas_exclusao_so_automatica_pendente`.
- Conferência no banco local (cópia da importação real, mês 2026-12): Zona Leste com curva = A+ 11, A 45, B 126, C 97
  clientes → 2.370 tarefas. A tabela enviada pelo usuário fala em A+ 9, A 23, B 79, C 102: contagens diferentes (base
  local pode estar desatualizada ou o critério de curva/região deles é outro) — confirmar com o usuário.
- **Supabase ainda sem a tabela `visitas`** (precisa de autorização do usuário). Testes: `tests/test_visitas.py` (23).

### Rodada 20 — Calendário de visitas e agendamento automático pela curva (regra de intervalo substituída na 21)
- **Análise do existente:** curva = `pagamentos_mensais` (curva atual = mês de referência mais recente, como a lista);
  vendedor = texto em `clientes.vendedor` (sem tabela própria; a visita guarda o nome); nenhuma frequência de visita
  existia → configuração nova em `configuracoes_sistema` (chave `agenda_visitas`), começando vazia (automação
  desligada até o usuário definir). Permissões: todas as rotas novas passam pelo `exigir_login` global.
- **Backend:** `clientes/visitas.py` (regras; sem commit) + rotas no fim de `routes.py`. Tabela `visitas` (status,
  origem manual/automatica, realizada_em, previsto, curva; CHECK realizada ⇔ realizada_em; índice único parcial de
  automática pendente por cliente) e coluna `clientes.ultima_visita_realizada`. `sincronizar()` é chamado ao
  criar/editar visita, salvar a frequência, salvar cliente, salvar a Curva ABC e depois da importação (fora da
  transação da importação; falha só vai para o log). Sem endpoint de exclusão.
- **Decisões:** concluir antes da data agendada é permitido (realização = hoje); data prevista no passado → visita
  automática para hoje; qualquer visita agendada (manual) bloqueia a criação automática; automática editada vira
  manual; cancelar a automática deixa-a no histórico e a sincronização repõe a próxima pela mesma regra.
- **Frontend:** `static/calendario.js` (mês/dia/lista, alertas, diálogo `dlg-visita`, bloco `visitas-box` na ficha,
  seção de frequência em Configurações), estilos `.cal-*`/`.vis-*` em `layout.css`.
- **Banco de produção/validação (Supabase):** precisa de `scripts/migrar_schema.py` + seção 6c de
  `scripts/supabase_cloudflare.sql` antes do deploy (o Worker não faz DDL). **Ainda não aplicado.**
- **Testes:** `tests/test_visitas.py` (20). Conferido no navegador (banco local `uiimport`, frequências de teste).

### Rodada 19 — importação com as duas planilhas obrigatórias, validação cruzada e tela própria
- **Tela própria** (menu Importação, `#importacao`, `static/importacao.js`): campo de clientes e campo de contratos,
  ambos obrigatórios; arquivo do tipo errado no campo é recusado (`/identificar`). Com os dois enviados, roda a prévia
  com os dois e mostra a validação; **Confirmar importação** só habilita com `resumo.pode_confirmar`. Resultado:
  clientes novos/atualizados, contratos novos/atualizados, erros, CSV e diagnóstico. "Importação avançada" (assistente
  antigo) continua, mas sem planilha única e só confirma com as duas planilhas e sem bloqueios. Cadastro manual intacto.
- **Servidor:** `routes._duas_planilhas` recusa a confirmação sem os dois tokens ou com o mesmo token; com bloqueios
  devolve 400 `{"erro", "bloqueios"}` e nada é gravado. `/previa` ainda aceita uma planilha (validação por arquivo).
- **Bloqueios** (`importer.bloqueios`, `contracts.BLOQUEANTES`): contratos sem_cliente, invalido (inclui CPF/CNPJ do
  cliente inválido, agora rejeitado antes da busca), conflito (contrato de outro cliente) e clientes/conflito; mais
  falta_clientes, falta_contratos, contratos_vazia, clientes_vazia. Ficam em `resumo.bloqueios` / `pode_confirmar`.
- **Cliente sem CPF/CNPJ e sem código** (decisão do usuário: "não bloquear, manter, cadastrar pelo nome"): código
  `SD-` + sha1(slug(nome))[:8]; reimportação acha pelo mesmo código; se existe cliente com documento e mesmo nome
  (banco ou planilha), a linha fica sem alteração. Incons. `sem_documento` (não bloqueia), `resumo.clientes_sem_documento`.
- **Planilhas reais (banco local de teste):** 1.377 linhas de clientes → 1.375 novos (102 sem CPF/CNPJ, pelo nome;
  1 duplicado); 514 contratos → 514 relacionados, 0 sem cliente. Reimportação: 0 novos, 0 atualizados.
- **Testes:** helper `tests/apoio_importacao.py` (contratos mínimos para testes de regras de clientes);
  `tests/test_regras_importacao.py` com as regras novas. Com contratos presentes, o valor da planilha de clientes é
  ignorado (já era assim): testes de valor vindo da planilha de clientes passaram a conferir a prévia.

### Rodada 18 — Região 2 = lista oficial de 58 nomes (substitui a subdivisão da rodada 17)
- **Fonte:** lista enviada pelo usuário (coluna REGIAO, 480 registros, 58 únicos). O arquivo `.md` não estava no disco;
  a mesma coluna está na "Planilha sem título.xlsx" (3ª coluna de região, 479 linhas + cabeçalho, 58 únicos) e foi
  usada. Constante `perfil.REGIOES2_OFICIAIS`, nomes exatamente como na lista.
- **Regra:** Região 2 = bairro reduzido da tabela de CEP (início de BAIRROS_ATENDIDOS, corte no "–" mesmo sem espaço)
  quando está na lista (`regiao2_oficial`, sem diferença de maiúsculas/acentos, devolve o nome da lista); senão vazia.
  Conferido: as 479 linhas da planilha batem pelo CEP nas duas regiões (teste lê a planilha quando ela existe).
  Região 1 inalterada. 31 bairros da tabela ficam fora da lista (BARUERI, OSASCO, BUTANTÃ, SANTO AMARO...).
- **Marca nova:** `perfil_auto.regioes_cep_v2` (`CHAVE_CEP`); quem tem só `regioes_cep` (rodada 17) aparece em
  "Classificar agora". Legado sem correspondência mantém valor do catálogo (normalizado para o nome da lista);
  "Centro 1" etc. saem. Banco real em 30/11: os 1.279 classificados pela rodada 17, nenhuma região manual.
- `regiao_por_cep` devolve também `subdivisao`; Configurações agrupa por Região 1 × bairro reduzido (90 linhas).

### Rodada 17 — Região 1 = Zona (46) e Região 2 = subdivisão (81), as duas pelo CEP
- **Estrutura correta (definida pelo usuário):** Região 1 = coluna **Zona** da planilha original (46 valores: Centro, Zona Leste/Norte/Oeste/Sul e os municípios); Região 2 = **terceira coluna** (subdivisões Centro 1…6, Zn Leste 1…12... e os municípios; 81 valores = `REGIAO_DA_PLANILHA` do CSV). Bairros atendidos e bairro reduzido são informação da tabela; o campo Bairro do cadastro não muda.
- **Zona derivada da subdivisão:** `perfil.zona_da_subdivisao()` ("Zn Leste 7" → "Zona Leste", "Centro 3" → "Centro", município igual). Conferido nas 479 linhas da "Planilha sem título.xlsx" (colunas Região/REGIAO/REGIAO): 479/479 iguais; dá exatamente os 46 valores. Bairro reduzido = início de BAIRROS_ATENDIDOS antes do " – " (478/479 iguais à 3ª coluna REGIAO; a diferença era só o " - SP" de Louveira, removido).
- **Classificação:** `identificar_regiao(cep)` → (Zona, subdivisão, prefixo); sem correspondência as duas ficam vazias. `perfil_auto.regioes_cep` guarda o prefixo usado (substitui `regiao1_cep`); edição manual de qualquer das duas só é trocada quando o CEP muda para outro prefixo da tabela. Cliente ainda não classificado pela regra nova e sem correspondência mantém o valor atual se for do catálogo do campo (ex.: "Zona Leste" antigo na Região 1); valor fora do catálogo (o bairro gravado na Região 2) sai.
- **Filtros/ficha:** opções = catálogo completo de cada campo (`regioes_ordenadas("regiao1"|"regiao2")`) + valores manuais fora do catálogo. Meta traz `regioes1_cep` e `regioes_cep`. Configurações: tabela Região 1 × Região 2 com prefixos, clientes, bairro reduzido e bairros atendidos (clique no total aplica o filtro do campo). `/api/regioes/cep` devolve regiao1, regiao2, bairro_reduzido, bairros_atendidos.
- **Banco real (28/11):** nenhuma edição manual de região; ninguém clicou em "Classificar agora" ainda. Após o deploy na validação, o aviso aparece para os 1.279 clientes; um clique grava Região 1 e 2 pelo CEP.

### Rodada 16 — filtros de Região usam a classificação da tabela de CEP — 372 testes
- **Causa:** as opções do filtro vinham dos valores gravados (`list_perfil_opcoes`), e o banco ainda tinha as zonas antigas porque a carteira não tinha sido reclassificada; a ficha mostrava a região nova só como informação calculada do CEP.
- **Opções:** Região 1 = as 81 regiões da tabela (`perfil.regioes_ordenadas()`: capital primeiro — Centro 1…6, Zn Leste 1…12, Zn Norte, Zn Oeste, Zn Sul — depois municípios) + valores digitados à mão fora da tabela; zonas antigas gravadas automaticamente não aparecem. A ficha usa a mesma lista. A consulta (`_where`) já filtrava pelo valor gravado, com E entre todos os filtros.
- **Reclassificação pendente:** `perfil.DESATUALIZADO` (perfil_auto vazio ou sem `regiao1_cep`) alimenta `nunca_classificados`: o aviso "Classificar agora" aparece enquanto a Região 1 gravada for da regra antiga. **No banco real (24/11 → 28/11) os 1.279 clientes ainda têm as zonas antigas: é preciso clicar em "Classificar agora" no Worker de validação.**
- **Testes:** todas as regiões no filtro; Centro 1, Zn Leste 7 e Guarulhos – SP só com os clientes gravados nelas; combinação com Ramo, vendedor e tipo; banco com zonas antigas → aviso e filtro corretos após reclassificar; região manual fora da tabela continua no filtro.

### Rodada 15 — Região 1 pela tabela oficial de regiões por CEP — 370 testes
- **Fonte:** `dados/base_cep_regioes_bairros_atendidos.csv` (8.479 prefixos, 81 regiões; exceção explícita no `.gitignore`, sem dado de cliente). `scripts/gerar_regioes_cep.py` gera `clientes/regioes_cep.py` (93 faixas; a linha "08200 a 08299" vale para os prefixos sem linha própria). Teste garante que o módulo confere com o CSV.
- **Regra:** `perfil.regiao_por_cep()` (5 primeiros dígitos, bisect). Região 1 = `REGIAO_DA_PLANILHA` exata; sem CEP válido ou sem correspondência → vazia/pendente. Região 2 continua o bairro. O mapeamento de bairros → zona (Configurações) e "(Zona X)" no bairro deixaram de existir; o registro `mapa_regioes` em `configuracoes_sistema` fica no banco, sem uso (nada apagado).
- **Manual:** `perfil_auto.regiao1_cep` guarda o prefixo usado; Região 1 manual só é trocada quando o CEP muda para outro prefixo da tabela (a troca da regra antiga não apaga manual; CEP sem correspondência não apaga manual).
- **API/tela:** `regiao_cep` {prefixo, regiao, bairros_atendidos} em cada cliente; `GET /api/regioes/cep?cep=`; `GET /api/configuracoes/regioes` = tabela (somente leitura; PUT removido → 405); `meta.perfil.regioes_cep` (sugestões da Região 1); diagnóstico `regiao1_cep` (sem CEP, fora da tabela, prefixos mais frequentes); CSV de pendentes com CEP. Ficha mostra a classificação do CEP e avisa ao trocar o CEP.
- **Planilhas reais:** Região 1 preenchida em 1.167 de 1.274 (antes 509 por zona); 26 sem CEP e 81 com CEP fora da tabela (outras cidades/estados).
- **Banco:** nenhuma alteração de estrutura. A classificação nova é gravada quando a carteira for reclassificada (botão ou importação).

### Rodada 14 — remoção de Atendimento contábil e de Segmento (fica só Ramo de atividade) — 368 testes
- **Atendimento contábil (`situacao_contabil`)** removido da ficha, API (`/api/meta`, filtros, serialização), diagnóstico e regras de `perfil.py`. "NÃO UTILIZA"/"SOLICITAR CONTATO" continuam reconhecidos só para não virarem nome de escritório; agora contam como contabilidade pendente.
- **Segmento (`segmento_nome`, duas palavras do nome fantasia)** removido do cálculo, ficha, filtros, pendências e diagnóstico. Fica **Ramo de atividade** (coluna `segmento`): filtro único e lista suspensa no cadastro (valores existentes + "Outro (digitar)…").
- **Banco:** nenhuma alteração. As colunas `situacao_contabil` e `segmento_nome` dos bancos existentes ficam sem uso (nada é apagado); saíram de `db.py`/`supabase_cloudflare.sql` para instalações novas.
- **Publicado:** só no Worker de validação. Produção intocada.

### Rodada 13 — reformulação visual (sem mudar regras) — 374 testes
- **Arquivos:** `static/layout.css` (tokens, menu lateral, cabeçalho, indicadores, tabela adaptável/cartões, formulário em colunas, responsivo 1180/1024/760/420), `static/layout.js` (menu recolhível, seletor de colunas com `localStorage` só para preferência de exibição, ajuste automático de colunas por prioridade, painel de filtros com contador, indicadores via `/api/perfil/diagnostico`). `templates/index.html`: nova estrutura (topbar com `#sidebar-user`, `#kpis`, `.list-toolbar`, `#painel-filtros`, formulário `.form-cols`). `app.js`: `data-col`/`data-label` nas células, ganchos `aposTabela` e `carregarKpis`, título no cabeçalho, filtro de lista com resposta mais recente.
- **Medições (1366×768):** listagem antes 1.915px de tabela em 1.093px (página 2.135px) → 1.093/1.093 com todas as colunas padrão; formulário antes 1.538px de altura em 600px → 695px em 618px. 1920×1080: todas as 11 colunas. Celular: cartões, menu lateral sobreposto, formulário em uma coluna, configurações sem rolagem lateral.
- **Não existem** telas separadas de Dashboard, Contratos ou Relatórios: os indicadores ficam no topo de Clientes, os contratos na ficha do cliente e os relatórios na importação/Configurações (diagnóstico).
- **Publicado:** só no Worker de validação. Produção intocada.

### Rodada 12 — regras definitivas do perfil + diagnóstico — 374 testes
- **Causa dos campos vazios:** a importação de 25/11 00:45 UTC rodou na versão anterior do Worker de validação (publicada 00:39); a versão com o perfil só foi publicada às 01:39. Depois disso não houve importação nem reclassificação, então as 1.279 linhas ficaram com `perfil_auto = '{}'`. Agora: aviso na tela + botão "Classificar agora" quando houver clientes nunca classificados; teste de regressão (reimportação idêntica preenche clientes antigos).
- **Regras:** sem Lead; tipo = Ex-cliente / Fornecedor / Revenda / Contabilidade / Cliente (padrão); situação contratual "Contratado" / "Cliente sem contrato"; Região 2 = Bairro do cadastro; mapa de regiões com 3 colunas (Cidade; Bairro; Região 1; a 4ª coluna antiga é ignorada).
- **Diagnóstico:** `perfil.diagnostico()` (também em `reclassificar()`), `GET /api/perfil/diagnostico`, `GET /api/perfil/pendentes.csv`, filtro `pendente=algum|tipo_cadastro|segmento_nome|contabilidade|regiao1|regiao2`, `meta.perfil.nunca_classificados`.
- **Publicado:** só no Worker de validação. Produção intocada. Banco: nenhuma coluna nova nesta rodada.

### Rodada 11 — perfil comercial (tipo, contabilidade, segmento, regiões, vendedor) e filtros — 365 testes
- **Regras:** `clientes/perfil.py` (`identificar`, `reclassificar`, `mesclar`, `salvar_manual`, mapa de regiões). Testes com os exemplos reais em `tests/test_perfil.py` e de ponta a ponta em `tests/test_perfil_integracao.py`; `test_planilhas_reais.py` confere exemplos reais.
- **Banco (produção, 24/11/2026, só adição, sem alterar dados):** `clientes.tipo_cadastro, escritorio_contabil, situacao_contabil, segmento_nome, regiao1, regiao2, perfil_auto (jsonb), perfil_manual (jsonb)`. Mapa de regiões em `configuracoes_sistema` (chave `mapa_regioes`; sem registro = padrão do código). Situação contratual = EXISTS em contratos.
- **Quando roda:** no fim de `importer.apply` (mesma transação, carteira inteira, ~0,13 ms/cliente no CPython), ao salvar um cliente (só ele), ao salvar o mapa de regiões e em `POST /api/perfil/reclassificar` (botão "Reclassificar carteira agora").
- **API:** filtros novos em `/api/clientes` (`tipo_cadastro, escritorio_contabil, situacao_contabil, segmento_nome, regiao1, regiao2, vendedor` — `__vazio__` = sem classificação; `contrato=sim|nao`); `POST /api/clientes/vendedor-em-lote` (exige filtro); `GET/PUT /api/configuracoes/regioes`; `/api/meta` traz `perfil.opcoes`. PUT do cliente aceita `perfil: {campo: valor}` só com os campos alterados.
- **Tela:** `static/perfil.js` (filtros, ficha "Perfil comercial", diálogo de vendedor em lote, card de regiões); coluna "Tipo / Região"; respostas antigas da lista são descartadas (filtros trocados rápido).
- **Publicado:** só no Worker de validação. Produção intocada. A carteira de produção ainda não foi classificada (rodará na próxima importação ou no botão de reclassificar).

### Rodada 10 — botão Importar abre direto a seleção de arquivos + identificação automática — 299 testes
- **Tela:** `static/importacao.js` reescrito: o botão Importar chama `input[type=file][multiple]` (sem tela intermediária); os arquivos são lidos no navegador e enviados a `POST /api/importacao/identificar` (até 10 arquivos × 200 linhas, não grava nada). Problema (formato, não identificado, dois do mesmo tipo) → só mensagem, nada importado. Depois: etapa clientes → etapa contratos → resumo geral (fluxo da Rodada 9). Mês = `meta.mes_atual`.
- **Regra:** `importer.identificar_planilha` (contratos: Nº + Documento Cliente; clientes: Documento/código + Razão Social/Fantasia; os dois → margem ≥ 3 colunas reconhecidas; um só, mas com cara clara do outro tipo → não identificada, com a coluna que falta).
- **Arquivos reais:** clientes.xls → clientes; contratos.xls/.csv → contratos; "Planilha sem título.xlsx" (contratos sem Nº) → não identificada.
- **Publicado:** só no Worker de validação. Produção intocada.

### Rodada 9 — importação automática em duas etapas (clientes e contratos) — 296 testes
- **Tela:** `static/importacao.js` (diálogo `#dlg-auto`): dois arquivos + Importar; etapa 1 clientes, etapa 2 contratos (lotes → prévia → confirmação, cada uma com transação própria); cartões por etapa, resumo geral e CSV de inconsistências gerado no navegador. A importação detalhada antiga continua ("Importação avançada").
- **Reconhecimento:** aliases para todos os cabeçalhos reais (28/28 clientes, 25/25 contratos). "Referência" deixou de ser mês. Campos sem regra própria em `CLIENT_EXTRA_LABELS`/`CONTRACT_EXTRA_LABELS` → coluna `dados_extras` (JSONB) em clientes e contratos; mesclagem sem apagar por célula vazia; exibidos na ficha.
- **Documento:** `parse_cnpj`/`key_cnpj` aceitam CPF válido (forma canônica 11 dígitos; CNPJ 14). Na importação, e-mail/telefone inválidos viram `campo_ignorado` (cliente importado).
- **Mapeamento padrão:** salvo automaticamente na 1ª importação; `/api/importacao/lote` final devolve `colunas_desconhecidas`; campos novos (observacoes + dados adicionais) ausentes de mapeamentos antigos são preenchidos pelo reconhecimento (o da produção, de 17/11, não tinha Observações).
- **Fonte do valor pago:** tabela `configuracoes_sistema` (chave `fonte_valor_pago`: ativo, excluir_encerrados=true, excluir_atrasados=false); `GET/PUT /api/configuracoes/fonte-valor`; contrato excluído grava R$ 0,00 no mês.
- **Banco (produção, 23/11/2026, só adição):** `clientes.dados_extras`, `contratos.dados_extras`, `configuracoes_sistema` com RLS e grants do `app_clientes`.
- **Arquivos reais (banco de teste):** clientes 1.377 linhas → 1.274 cadastrados (119 PF por CPF), 103 erros (99 sem documento, 3 documento inválido, 1 duplicado), 16 contatos ignorados; contratos 514 → 514 relacionados. Reimportação: nada novo/atualizado. `tests/test_planilhas_reais.py` (pulado sem os arquivos).
- **Publicado:** só no Worker de validação. Produção intocada.

### Rodada 8 — login com Supabase Auth (sem Cloudflare Access) — 277 testes passando
- **Motivo:** o usuário não quer Cloudflare Zero Trust/Access (exige cartão). Removidos `clientes/acesso.py`, `tests/acesso_helper.py`, `CF_ACCESS_*` e o bloqueio 503.
- **Login:** `clientes/autenticacao.py` + `templates/login.html`. Backend chama o Supabase Auth (`/auth/v1/token?grant_type=password|refresh_token`, `/auth/v1/logout`) com a chave publicável; cookies `sc_sessao`/`sc_renovacao` (HttpOnly, Secure, SameSite=Lax). JWT ES256 validado em Python puro (P-256; conferido contra a biblioteca cryptography nos testes), JWKS do projeto com cache de 1 h, tokens validados em cache por instância. Autorização: e-mail ativo em `usuarios_autorizados` (cache 60 s). Verificação de `Origin` em POST/PUT/DELETE. Limite simples de 8 senhas erradas/10 min por e-mail (por instância).
- **Banco:** tabela `usuarios_autorizados` (aplicada em produção em 22/11/2026, só adição): RLS, `app_clientes` só SELECT, anon/authenticated sem acesso. Conferido: nenhuma tabela legível/gravável por `authenticated` pela API REST.
- **Publicado:** só o Worker de validação (`sistema-clientes-dev`), com `SUPABASE_URL` e a chave publicável em `wrangler.jsonc`. Produção (`sistema-clientes`) intocada.
- **Pendente (usuário):** desativar *Allow new users to sign up* no Supabase (está ativo), criar usuários (Auth > Users > Add user, Auto Confirm) e autorizá-los em `usuarios_autorizados`. Ainda não há nenhum usuário no Auth (login real com sucesso não testado em produção; testado com Supabase Auth simulado e, no real, o caminho de senha errada).


### Rodada 7 — sem login próprio (Cloudflare Access) + importação lida no navegador em lotes — 259 testes passando
- **Branch:** `dev/access-importacao-navegador` (a versão publicada em produção está no commit `05e92e1`, branch `cloudflare-workers`).
- **Acesso:** removidos o HTTP Basic, `ACCESS_PASSWORD`/`ACCESS_USER` e toda validação interna de usuário e senha. `clientes/acesso.py` confere o token do Cloudflare Access (RS256, `aud`, `iss`, `exp`/`nbf`; chaves em `https://<time>/cdn-cgi/access/certs`, cache de 1 h). `CF_ACCESS_TEAM_DOMAIN`/`CF_ACCESS_AUD` obrigatórias no Cloudflare e no Render (503 sem elas; 403 sem token válido). Local sem as variáveis: abre direto. `/healthz` aberto.
- **Importação:** `static/planilhas.js` lê .xlsx/.xls(XML)/.csv no navegador com os mesmos valores do servidor (openpyxl/ElementTree/csv) e envia em lotes (`/api/importacao/lote`, até ~800 KB/4.000 linhas; guardado como JSON em `arquivos_importacao`, extensão `.json`). `importer.read_table` aceita `.json`. `/api/importacao/arquivo` continua (reserva).
- **CPU:** `importer.apply` grava em lote (`jsonb_to_recordset`, 1,73 s → 0,08 s de CPU local para 1.150 clientes + 513 contratos); `analyze` carrega pagamentos numa consulta só; a confirmação reaproveita o plano da prévia (`arquivos_importacao`, extensão `.plano`) se os parâmetros forem os mesmos e a impressão digital do banco não mudou. CSS/JS servidos direto pelo Static Assets (`run_worker_first: ["/*", "!/static/*"]`).
- **Testes novos:** `tests/test_planilhas_navegador.py` (equivalência JS x Python no Node + fluxo lotes→prévia→confirmação), `tests/acesso_helper.py` (chave RSA e JWT do Access sem rede); `test_implantacao.py` e `test_cloudflare.py` trocaram os testes de senha pelos do Access. `test_duas_planilhas::test_confirmacao_e_tudo_ou_nada` passou a injetar a falha em `importer.gravar_pagamentos` (a gravação agora é em lote).
- **Publicado:** só a validação, `https://sistema-clientes-dev.pedrorozauro.workers.dev` (503 até o Access ser configurado). Produção (`sistema-clientes`) intocada.
- **Pendente (painel da Cloudflare):** ativar o Cloudflare Access nos dois Workers, gravar domínio/AUD (`configurar.py acesso`), validar e só então `deploy --producao`; remover o Secret `ACCESS_PASSWORD` da produção depois.


### Rodada 6 — Cloudflare Workers (Python Workers + WSGI) + Hyperdrive + Supabase — 227 testes passando
- **Base:** esta rodada partiu do `main` do GitHub (Rodada 5). A pasta local antiga (Rodada 4, 165 testes) foi copiada para `D:\sistema\backup-sistema-clientes-rodada4-local` antes de qualquer troca.
- **Worker:** `src/worker.py` (`Default = wsgi.entrypoint(app)` com `create_app(cloudflare=True)`). Configuração em `cloudflare/` (`wrangler.jsonc`, `pyproject.toml`, `build.mjs`, `configurar.py`). Worker novo, `sistema-clientes`; o Worker antigo `delpim-crm` (proxy JS para o Render) não foi alterado.
- **Banco:** `clientes/db.py` com dois drivers e a mesma interface: psycopg (local) e pg8000 (Worker, via binding HYPERDRIVE, conexão por requisição). Erros comuns `db.Error`/`db.IntegrityError`. `CLIENTES_DB_DRIVER=pg8000` roda a suíte com o driver do Worker (227/227).
- **Esquema:** o Worker não roda DDL. `scripts/migrar_schema.py` (usuário postgres) + `scripts/supabase_cloudflare.sql` (usuário `app_clientes`, grants, RLS, políticas). **Aplicado no Supabase de produção em 22/11/2026** (só adições: tabela `arquivos_importacao`, papel `app_clientes`, REVOKE de anon/authenticated, RLS + política). Dados intactos (1153 clientes, 513 contratos).
- **Estáticos:** Workers Static Assets (`../static`), `run_worker_first: true`; `/static/<arquivo>` passa pelo login (`clientes/cloudflare.py`).
- **Testes novos:** `tests/test_cloudflare.py` (32): Worker simulado com binding falso apontando para um usuário só-DML, login em todas as rotas, falha fechada, conexão fechada por requisição, transação desfeita em erro, importação de duas planilhas, observações, Curva ABC, mapeamento padrão, CSV. `tests/test_implantacao.py`: ignora pastas geradas (.venv, python_modules...). `.gitignore`: faltava `!tests/fixtures/etapa1.db` (o fixture não estava no GitHub; os testes de migração falhavam numa cópia limpa).
- **Runtime real:** `wrangler dev` (workerd + Pyodide) com Hyperdrive local → `scripts/verificar_worker.py` 26/26 OK, inclusive com o usuário restrito e RLS.
- **Publicado (22/11/2026):** https://sistema-clientes.pedrorozauro.workers.dev · Hyperdrive `sistema-clientes-supabase` (id 2a377c09a7ae4baaad3f27307f560f31), conexão Direct, usuário app_clientes, cache desligado · placement `aws:us-east-2` · Secret ACCESS_PASSWORD gravado (senha em `D:\sistema\credenciais-cloudflare.env`, fora do repositório). `scripts/verificar_worker.py` contra produção: todas as verificações OK (dados fictícios ZZTESTE-, removidos ao final).
- **CPU medido em produção (wrangler tail):** mediana 56 ms por requisição, máximo 504 ms com planilhas pequenas; 26 de 27 requisições acima de 10 ms, todas concluídas (o plano gratuito tolera picos). **Prévia de importação do tamanho real (1.150 clientes + 513 contratos, fictícios) foi interrompida: "exceeded CPU time limit" após ~1,3 s de CPU.** Importação real não cabe no plano gratuito sem reescrever a análise (leitura no navegador + lotes) ou sem o Workers Paid. Decisão pendente com o usuário.

### Rodada 5 — preparação para hospedagem no Render (aplicação) + Supabase (banco) — 195 testes passando
- **Servidor:** `gunicorn run:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120` (testado localmente com o mesmo comando). `run.py` expõe `app`. Pins em `requirements.txt` (Flask 3.1.3, openpyxl 3.1.5, psycopg 3.3.9, gunicorn 27.0.1, defusedxml 0.7.1). Python 3.13 (`.python-version`).
- **Armazenamento:** nada mais no disco do servidor. Arquivos enviados para importação vão para a tabela `arquivos_importacao` (BYTEA, expiram em 24 h, limpos no envio seguinte). `importer.read_table` recebe bytes. Testado com dois workers do Gunicorn: upload numa requisição, prévia em outras quatro, sem nenhum arquivo criado no projeto.
- **Acesso:** HTTP Basic com `ACCESS_USER`/`ACCESS_PASSWORD` (comparação em tempo constante). Fail-closed: com `RENDER=true` e sem `ACCESS_PASSWORD`, `create_app` lança erro e o Gunicorn não sobe (testado). `/healthz` é a única rota sem senha; retorna 503 se o banco cair.
- **Segurança do XML (.xls):** `defusedxml` recusa DTD e entidades (billion laughs e XXE). Coberto por testes.
- **Configuração:** `DATABASE_URL` (obrigatória), `ACCESS_PASSWORD`, `ACCESS_USER`. Removidos `UPLOAD_DIR` e `CLIENTES_DATA_DIR` (não são mais usados). `.env.example` documenta tudo; `render.yaml` define o Blueprint sem segredos e com `autoDeploy: false`.
- **Git:** `.gitignore` bloqueia `.env*` (exceto `.env.example`), chaves, `data/`, `uploads/`, `*.db`/`*.sqlite*`, `*.xlsx`/`*.xls`/`*.csv`. Exceção única: `tests/fixtures/etapa1.db` (fixture sintético com nomes fictícios, usado pelos testes de migração). Testes varrem o projeto procurando senhas escritas em arquivos e planilhas fora dos fixtures.
- **RLS:** `scripts/supabase_rls_revisao.sql` (REVOKE para anon/authenticated + ENABLE RLS em todas as tabelas, inclusive `arquivos_importacao`). **Não executado.** Precisa de revisão e execução manual.
- **Validado:** suíte (195), Gunicorn com autenticação, `/healthz`, 12 checks de navegador contra o Gunicorn com credenciais.
- **Não feito (por decisão):** nenhuma publicação no Render; nenhuma alteração no projeto Supabase além da criação de tabelas que a aplicação faz no primeiro boot (esperado no deploy, sem apagar dados).

### Rodada 4 — migração do SQLite para PostgreSQL/Supabase (165 testes passando, contra Postgres 16 local)
- **Banco:** `clientes/db.py` agora usa `psycopg` (driver PostgreSQL 3). Conexão por `DATABASE_URL`; nada de caminho de arquivo. `create_app(database_url=None, upload_dir=None, schema=None)`; `schema` é só para os testes.
- **Esquema:** mesmas tabelas e regras. `AUTOINCREMENT` → identidade (`BIGINT GENERATED BY DEFAULT AS IDENTITY`). `COLLATE NOCASE` → índices únicos sobre `lower(...)` (codigo, numero, nome da configuração). `GLOB` → regex (`~`). `SCHEMA` é uma lista de comandos (o driver executa um por vez).
- **Ordenação:** collation `PTBR` do SQLite → `unaccent(lower(x)) COLLATE "C"` (mesma ordem de antes). Textos sem regra especial usam `COLLATE "C"` para reproduzir a ordem binária do SQLite. Exige extensão `unaccent` no `search_path` (no Supabase: schema `extensions`).
- **Acesso:** placeholders `%s` e `%(nome)s`. `lastrowid` → `INSERT ... RETURNING id` (contratos, clientes, configurações). `sqlite3.Row` → `clientes/db.py::Row` (dict que também itera pelos valores e acessa por posição; ver a docstring). Erros: `psycopg.Error` / `psycopg.IntegrityError`.
- **Pooler do Supabase:** `prepare_threshold=None` (sem prepared statements no servidor), porque o modo transação do PgBouncer não os mantém.
- **Migração:** `scripts/migrar_sqlite_para_postgres.py` (ver README). Copia uma cópia do SQLite, preserva ids, ajusta sequências, recusa destino com dados (sem `--substituir`), confirma só se contagens e somas batem. Testado com `tests/fixtures/etapa1.db`.
- **Testes:** exigem `TEST_DATABASE_URL` (ou `DATABASE_URL`) apontando para um Postgres de TESTE. Cada teste cria e apaga um schema próprio (`tests/conftest.py`: `app`, `client`, `consulta`, `reabrir`). `tests/test_migracao.py` (7) substitui o antigo teste de migração por arquivo. Sem ajuste de regra de negócio: a única diferença funcional foi a correção de `Row` (iteração pelos valores, como no sqlite3).
- **Navegador:** checks do Playwright (Curva ABC, observações, reclassificação) repetidos com o servidor sobre Postgres local: 12/12 OK.
- **Não verificado aqui:** conexão ao projeto Supabase real (não tenho a senha; a validação foi em Postgres 16 local), comportamento do pooler em produção, RLS e permissões da extensão `unaccent` no projeto. Veja a seção de próximos passos.

### Rodada 3 — Curva ABC configurável e observações (159 testes passando, `python -m pytest -q`)
- **Curva ABC:** limites no banco (`curvas_abc`), editáveis na seção "Configuração da Curva ABC" (menu Configurações de importação). Validação de lacunas, sobreposição, classe faltando e A+ com máximo. Ao salvar, todos os pagamentos são reclassificados (`repository.save_faixas`). `classification.py` não tem mais regras fixas: `VALORES_INICIAIS` só alimenta o banco na primeira criação. Endpoints: `GET/PUT /api/configuracoes/curva-abc`.
- **Observações:** clientes (`clientes.observacoes`) e contratos (`contratos.observacoes`), separadas. Texto de até 4.000 caracteres, com quebras de linha. Edição manual na ficha e, para contratos, em `PUT /api/clientes/<id>/contratos/<cid>/observacoes`.
- **Importação:** regra de mesclagem em `validation.merge_note`. Célula vazia nunca apaga; texto diferente mantém o cadastrado e gera aviso na prévia.
- **Testes novos:** `tests/test_curva_observacoes.py` (41). Browser (Playwright, 1280px): edição da Curva com erro e salvamento, reclassificação do cliente, ficha com observação do cliente e do contrato. Sem erros de JavaScript.
- **Mudança em teste antigo:** `tests/test_app.py` chamava `classify(cents)`. Agora chama `classify(cents, FAIXAS_INICIAIS)` (mesmos valores e mesmas expectativas). É a única alteração nos 101 testes originais, necessária porque a classificação passou a ler as faixas.

### Atualização da rodada anterior (118 testes passando)
- **Reconhecimento:** "Nº" → número do contrato; "Documento Cliente" → CNPJ/chave; "Valor Atual" → sugestão de valor mensal (configurável). "Valor Contrato" e "Valor Parcela Futuro" não são sugeridos.
- **.xls:** aceito no formato XML do Excel 2003 (`clientes/importer.py::_read_xls`, só biblioteca padrão). Binário BIFF recusado com mensagem.
- **Cabeçalho:** automático = primeira linha com ≥ 2 células preenchidas; `linha_cabecalho` (campo na tela, por planilha) força a linha.
- **Planilha única:** `mixed` na análise quando clientes e contratos vêm do mesmo token. Linhas repetidas do mesmo cliente (outro contrato) não são duplicadas; sem coluna de número do contrato, só os clientes são importados (aviso).
- **Cliente novo sem código:** o CNPJ (só dígitos) vira o código, com aviso.
- **Frontend:** opção de planilha única, campo de linha do cabeçalho, aceita `.xls`. Testado no navegador (Playwright) em 1440px e 390px, sem erros de JavaScript.
- **Validação real:** `contratos.csv` (513) + clientes do xlsx → 481 clientes novos, 510 contratos relacionados, 3 contratos sem cliente no cadastro, 1 CNPJ inválido. Reimportação idêntica: 0 novos clientes, contratos ou valores.
- Testes novos: `tests/test_formatos_reais.py` (17). Os dados são sintéticos; os arquivos reais não foram copiados para o projeto.

### Backend — PRONTO e testado (101 testes passando, `python -m pytest -q`)
| Arquivo | Conteúdo |
|---|---|
| `clientes/db.py` | Schema + migração idempotente (`_migrate`). Novas tabelas: `contratos` (número UNIQUE NOCASE, FK cliente ON DELETE CASCADE, `valor_parcela_futuro_centavos` só informativo), `contrato_valores` (contrato × mês, UNIQUE), `configuracoes_importacao` (JSON `{campo: nome do cabeçalho}`, `chave_relacionamento`, `cabecalhos`, `padrao`; índice único parcial = 1 padrão por tipo). Colunas novas em `importacoes`. |
| `clientes/validation.py` | Validações (CNPJ incl. alfanumérico, CEP, e-mail, UF, moeda BR, mês). Novos: `CONTRACT_FIELDS/LABELS`, `key_cnpj` (normaliza documento, completa zeros do Excel), `key_codigo`, `parse_date`, `normalize_contract`, `format_money`, `month_label`. |
| `clientes/contracts.py` | `process(ctx)`: relaciona cada contrato ao cliente (planilha de clientes da importação → depois cadastro existente), detecta duplicados/conflitos/sem cliente, soma valores por cliente/mês, lista "cliente sem contrato". |
| `clientes/importer.py` | `read_table`, `suggest_mapping(header, tipo)`, `fuzzy_suggest`, `describe_table`, `analyze(db, table, mapping, contracts=, chave=)` (prévia, não grava; aceita só clientes, só contratos ou ambos), `apply(...)` (transação única), `inconsistencies_csv`, `template_csv`. |
| `clientes/configs.py` | CRUD de mapeamentos, `apply_to_header` (aplica por nome; devolve `pendencias` só dos campos cuja coluna sumiu, com sugestão), `names_from_indexes`. |
| `clientes/routes.py` | `/api/importacao/arquivo` (form: `arquivo`, `papel`=clientes\|contratos; devolve colunas, `mapeamento`, `pendencias`, `configuracao`, `configuracoes`, `chave`), `/planilha` (reler: troca de aba/config; `manual:true` = automático), `/previa`, `/confirmar`, `/inconsistencias.csv`, `/modelo.csv?tipo=`, `/configuracoes` (GET/POST), `/configuracoes/<id>` (PUT/DELETE), `/configuracoes/<id>/padrao`, `/configuracoes/do-arquivo` (salva a associação do assistente como padrão). `GET /api/clientes/<id>` agora traz `contratos`. Payload de prévia/confirmar: `{clientes:{token,planilha,mapeamento}, contratos:{...}, chave:"cnpj"|"codigo", mes_padrao, substituir_vazios, arquivo_clientes, arquivo_contratos}` (formato antigo de 1 planilha ainda aceito). |
| `tests/test_app.py` (65) + `tests/test_duas_planilhas.py` (36) | Cobrem tudo acima, incluindo migração de banco real da etapa 1 (`tests/fixtures/etapa1.db`). |

### Frontend — CONCLUÍDO e testado no navegador (Playwright)
`static/app.js` (assistente de 2 planilhas, tela de configurações, contratos no formulário do cliente), `static/style.css` e `templates/index.html` estão integrados. Fluxos verificados ponta a ponta: duas planilhas sem padrão → mapear → "Definir como padrão" → prévia (cartões, abas Clientes/Contratos/Valores do mês/Inconsistências, CSV) → confirmar; 2ª semana com colunas em outra ordem vai direto à revisão; cabeçalho renomeado destaca só o campo afetado (com sugestão); configurações (ver, editar, trocar padrão, excluir); contratos no formulário do cliente; layout celular. Sem erros de console.

### O que ainda falta / próximos passos
1. **Planilha única real sem número de contrato** ("Planilha sem título.xlsx"): só clientes são importados. Se a planilha tiver o número do contrato em alguma coluna, associe-a em "Nº" e o sistema cria os contratos.
2. **Valor mensal da planilha única:** a associação de valor do cliente não sugere "Valor Contrato". Se quiser usá-lo como valor mensal, escolha-o manualmente e confirme que é pagamento recebido.
3. **CNPJ inválido** em uma linha da planilha de clientes real: reportado na prévia; corrigir na origem.
4. Sem login; sem teste automatizado de navegador versionado (o roteiro Playwright usado fica fácil de recriar: seletores `input[data-file=clientes|contratos]`, `#to-next`, `#to-review`, `#confirm`, `#finish`, `[data-tab=...]`, `a[data-view=configuracoes]`).

5. **Conectar ao Supabase real:** definir `DATABASE_URL` (modo Transaction pooler, porta 6543) no ambiente do servidor, rodar `python scripts/migrar_sqlite_para_postgres.py data/clientes.db` se houver dados antigos, e conferir a tela de contagem.
6. **Validar a extensão `unaccent`** no projeto Supabase (`select * from pg_extension where extname='unaccent'`). Se ela estiver fora do `search_path`, a ordenação por nome falha: o caminho correto é o schema `extensions`.
7. **Segurança no Supabase:** ativar RLS em todas as tabelas, sem políticas para `anon`. Continua valendo o aviso de que não há login.
8. **Evolução possível:** trocar as datas de texto por `timestamptz` (exige cuidado com comparações e com a migração).

## 5. Decisões de projeto (manter, ou perguntar ao usuário antes de mudar)
- **Valor do mês do cliente = soma dos valores mensais dos seus contratos naquele mês** (`contrato_valores`); grava em `pagamentos_mensais` com origem `contratos`. Reimportar o mesmo contrato/mês **substitui**. Contratos do cliente que não estão na planilha da semana continuam somando (nada é apagado).
- Com planilha de contratos presente, `valor`/`mes` da planilha de clientes são **ignorados** (servidor e UI).
- `segmento`/`vendedor` podem vir na planilha de contratos, mas só preenchem o que a planilha de clientes não trouxe; vence a primeira linha não vazia.
- Contrato repetido no mesmo mês na planilha = duplicado (rejeitado); mesmo nº em outro mês = valor adicional do mesmo contrato; mesmo nº para outro cliente = conflito.
- Contrato sem cliente na planilha **nem** no cadastro → inconsistência `sem_cliente`. Cliente da planilha sem nenhum contrato → aviso `cliente_sem_contrato` (o cadastro é importado normalmente).
- Mapeamento salvo guarda **nome do cabeçalho** (comparação sem acento/maiúscula/pontuação). Coluna sumida → só aquele campo vira pendência (com sugestão por nome parecido/apelido; **nunca** sugere "parcela futuro" para valor mensal).
- `valor_mensal` nunca é adivinhado a partir de "Valor Parcela Futuro"; há aviso na prévia se o usuário escolher uma coluna com esse nome.
- Cliente **novo** sem código na planilha usa o **CNPJ (só dígitos) como código**, com aviso na prévia. Cliente já cadastrado continua sendo localizado pelo CNPJ.
- Planilha única (mesmo arquivo como clientes e contratos): sem coluna de número do contrato, só clientes são importados. Linhas repetidas do mesmo cliente são aceitas se os dados do cliente forem iguais; caso contrário, são duplicadas.
- Sem autenticação (rede interna). `.xls` binário (BIFF) não aceito; `.xls` no formato XML do Excel 2003 aceito. Limites: 25 MB, 50 mil linhas.
- "Valor Atual" é a sugestão de valor mensal (escolha configurável); "Valor Contrato" e "Valor Parcela Futuro" não são sugeridos.
- **Curva ABC:** faixas inclusivas, A+ sem máximo, C começando em R$ 0,00 e cada faixa terminando 1 centavo antes da próxima. Alterar limites reclassifica todo o histórico, inclusive meses anteriores. A classificação usa o valor efetivamente pago no mês.
- **Observações da planilha:** nunca apagam texto cadastrado. Texto diferente mantém o cadastrado e gera aviso. Para trocar, edite manualmente. Plural ("Observações") é sugerido para cliente; singular ("Observacao") só para contrato.
- **Observações de cliente e contrato:** independentes. Editar uma não altera a outra. Limite de 4.000 caracteres.
- **Banco (rodada 4):** PostgreSQL via `DATABASE_URL` (nunca no código). Datas em texto ISO e valores em centavos inteiros, como antes. Ordenação de nomes sem acento e sem caixa (`unaccent(lower(x)) COLLATE "C"`). Sem prepared statements no servidor (pooler). SQLite só é lido pelo script de migração, e o arquivo de origem não é alterado.
- **Migração:** o destino precisa estar vazio, salvo `--substituir` (destrutivo). Só confirma se contagens e somas batem.

## 6. Estrutura
```
run.py · requirements.txt (Flask, openpyxl) · README.md · HANDOFF.md
clientes/  __init__ routes db repository importer contracts configs validation classification
templates/index.html · static/app.js · static/style.css
tests/ conftest.py test_app.py test_duas_planilhas.py test_formatos_reais.py test_curva_observacoes.py test_migracao.py fixtures/etapa1.db
scripts/ migrar_sqlite_para_postgres.py
```
