# Google Agenda e Waze — o que configurar

O **Waze não precisa de configuração**: cada visita presencial mostra **Abrir no Waze** com o link oficial
(`https://www.waze.com/ul?...&navigate=yes`), que abre o aplicativo quando instalado ou o site do Waze.

O **Google Agenda** precisa de um projeto no Google Cloud e de 3 segredos no Cloudflare. Nada disso fica no código.
Enquanto não estiver configurado, a tela **Configurações > Integrações** mostra o aviso
"ainda não foi configurada" e o sistema não faz nenhuma chamada ao Google.

## 1. Google Cloud (https://console.cloud.google.com)

1. **Projeto**: crie um projeto (ex.: "Inteligência Comercial") ou use um existente.
2. **Ativar a API**: *APIs e serviços > Biblioteca* > **Google Calendar API** > **Ativar**.
3. **Tela de consentimento OAuth** (*Google Auth Platform > Branding / Público*):
   - **Tipo de usuário**:
     - **Interno**: se os vendedores usam contas do Google Workspace da empresa (ex.: `@delpim.com.br`).
       Não precisa de verificação do Google e o acesso não expira. **Recomendado.**
     - **Externo**: se usam contas `@gmail.com`. Em modo *Teste*, cadastre cada vendedor em *Usuários de teste*
       (até 100) — **nesse modo o Google invalida o acesso a cada 7 dias** e o vendedor precisa reconectar.
       Para não expirar, é preciso *Publicar* o app e passar pela verificação do Google (o escopo da agenda é
       "sensível"), o que exige página inicial e política de privacidade publicadas.
   - Nome do app, e-mail de suporte e e-mail do desenvolvedor.
   - **Escopos** (*Acesso a dados*): adicione somente
     - `openid`
     - `.../auth/userinfo.email` (aparece como "email")
     - `https://www.googleapis.com/auth/calendar.events` (ver e editar eventos)
4. **Credencial OAuth** (*Google Auth Platform > Clientes > Criar cliente*):
   - Tipo: **Aplicativo da Web**.
   - **URIs de redirecionamento autorizados** (exatamente assim, sem barra no final):
     - `https://sistema-clientes-dev.pedrorozauro.workers.dev/integracoes/google/retorno` (validação)
     - `https://sistema-clientes.pedrorozauro.workers.dev/integracoes/google/retorno` (produção, quando publicar)
     - opcional, só para teste no computador: `http://localhost:5000/integracoes/google/retorno`
   - Não é preciso preencher "Origens JavaScript autorizadas" (o navegador não fala com o Google).
   - Guarde o **ID do cliente** e a **Chave secreta do cliente**.

## 2. Segredos no Cloudflare (Worker)

Três segredos, em cada Worker que usar a integração (primeiro o de validação, `--env dev`).
No PowerShell, dentro de `D:\sistema\sistema-clientes\cloudflare`:

```powershell
npx wrangler secret put GOOGLE_CLIENT_ID --env dev
```
```powershell
npx wrangler secret put GOOGLE_CLIENT_SECRET --env dev
```
```powershell
npx wrangler secret put GOOGLE_TOKEN_KEY --env dev
```

Cada comando pede o valor (digitado, não fica no histórico nem no código):

| Segredo | Valor |
|---|---|
| `GOOGLE_CLIENT_ID` | ID do cliente OAuth (termina em `.apps.googleusercontent.com`) |
| `GOOGLE_CLIENT_SECRET` | Chave secreta do cliente OAuth |
| `GOOGLE_TOKEN_KEY` | Chave aleatória para cifrar os tokens no banco. Gere com o comando abaixo e **guarde uma cópia em local seguro**: se ela mudar, todos os vendedores precisam reconectar. Use **a mesma** chave no Worker de validação e no de produção (o banco é o mesmo). |

Gerar a `GOOGLE_TOKEN_KEY` (32 bytes aleatórios):

```powershell
python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Para a produção, repita os três comandos sem `--env dev`, quando a publicação for autorizada.

## 3. Agendamento (já configurado no código)

O Worker de validação tem um *Cron Trigger* a cada 15 minutos (`wrangler.jsonc`, `env.dev.triggers`) que envia ao
Google as tarefas alteradas — inclusive as geradas automaticamente pela tabela de frequência. É gratuito.
O Worker de produção ainda não tem o agendamento (entra junto com a publicação).

## 4. Como cada vendedor conecta

1. Entra no sistema com o próprio usuário > **Configurações > Integrações > Conectar Google Agenda**.
2. Escolhe a conta Google e autoriza o acesso à agenda.
3. De volta ao sistema, escolhe **Sou o responsável** (o nome usado no campo Responsável das tarefas),
   os lembretes (padrão: 1 dia antes e 30 minutos antes) e a duração do evento, e salva.
4. As tarefas desse responsável, de hoje até 6 meses à frente, vão para a agenda principal dele.

**Desconectar** revoga o acesso no Google e apaga os tokens do sistema; os eventos já criados ficam na agenda.

## O que é guardado e onde

- `google_contas`: e-mail Google conectado, responsável escolhido, lembretes, duração e os tokens **cifrados**
  (o banco não tem a chave; só o Worker). Tokens nunca vão para o navegador nem para os logs.
- `google_eventos`: por tarefa, o id do evento no Google e o estado (*pendente, sincronizado, erro, cancelado*).
- O id do evento é derivado da tarefa: repetir um envio nunca cria evento duplicado.
- Nenhum cliente é convidado para os eventos (o evento é só do vendedor).
