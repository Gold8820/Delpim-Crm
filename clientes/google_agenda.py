"""Integração com o Google Agenda (uma conta Google por usuário) e links do Waze.

Conexão (OAuth 2.0, Google Calendar API oficial):
  - cada usuário do sistema conecta a PRÓPRIA conta Google (nunca uma conta compartilhada) e informa qual
    "Responsável" das tarefas ele é; as tarefas desse responsável viram eventos na agenda principal dele;
  - escopos mínimos: `calendar.events` (criar/alterar/excluir eventos) + `openid email` (mostrar o e-mail conectado);
  - acesso offline: o refresh token fica no banco CIFRADO com a chave GOOGLE_TOKEN_KEY (segredo do Worker);
    client secret, access token e refresh token nunca vão para o navegador nem para os logs.

Sincronização (reconciliação, sem duplicar):
  - cada visita tem, por conta, uma linha em google_eventos (id do evento, estado, versão);
  - o id do evento é DETERMINÍSTICO (derivado da visita): repetir a criação devolve "já existe" e vira atualização,
    então tentativas repetidas nunca criam dois eventos;
  - a cada execução o sistema compara o que deveria existir (visitas agendadas/realizadas de hoje em diante do
    responsável) com o que foi enviado: cria, atualiza (versão mudou) ou cancela (visita cancelada, excluída ou
    passada para outro responsável). Falhas ficam em "erro" e são tentadas de novo (até 5 vezes sozinhas; o botão
    "Tentar de novo" zera a contagem). A visita nunca depende do Google para ser salva.
  - roda: logo depois de cada gravação de tarefa (chamada em segundo plano pela tela), pelo botão "Sincronizar
    agora" e pelo agendamento (Cron Trigger) do Worker.

Estados: pendente, sincronizado, erro, cancelado.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from flask import current_app

from . import visitas
from .db import worker_env

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
EVENTOS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
ESCOPOS = "openid email https://www.googleapis.com/auth/calendar.events"
FUSO = "America/Sao_Paulo"
CHAVE_CFG = "google_integracao"

LEMBRETES_PADRAO = [1440, 30]                       # 1 dia antes e 30 minutos antes
OPCOES_LEMBRETE = {10: "10 minutos antes", 30: "30 minutos antes", 60: "1 hora antes", 120: "2 horas antes",
                   1440: "1 dia antes", 2880: "2 dias antes"}
DURACAO_PADRAO = 60
DURACOES = (15, 30, 45, 60, 90, 120)
MAX_LEMBRETES = 5                                   # limite da API do Google
HORIZONTE_DIAS = 180                                # cria eventos até 6 meses à frente
ATUALIZA_PASSADO_DIAS = 30                          # alterações em tarefas de até 30 dias atrás ainda atualizam
LIMITE_EXECUCAO = 20                                # chamadas ao Google por execução (limite de subrequisições)
MAX_TENTATIVAS = 5
ESTADOS = ("pendente", "sincronizado", "erro", "cancelado")


class IntegracaoErro(Exception):
    def __init__(self, mensagem: str, status: int = 400):
        super().__init__(mensagem)
        self.status = status


# ============================================================================ configuração e segredos
def _cfg(nome: str) -> str | None:
    env = worker_env()
    valor = getattr(env, nome, None) if env is not None else None
    if valor is None:
        valor = current_app.config.get(nome) or os.environ.get(nome)
    valor = str(valor).strip() if valor is not None else ""
    return valor or None


def configurado() -> bool:
    """True quando o Google Cloud e a chave de cifragem foram configurados (segredos do Worker)."""
    return bool(_cfg("GOOGLE_CLIENT_ID") and _cfg("GOOGLE_CLIENT_SECRET") and _chave_bytes(silencioso=True))


def _chave_bytes(silencioso: bool = False) -> bytes | None:
    bruto = _cfg("GOOGLE_TOKEN_KEY")
    try:
        chave = base64.urlsafe_b64decode(bruto + "=" * (-len(bruto) % 4)) if bruto else b""
    except (ValueError, TypeError):
        chave = b""
    if len(chave) < 32:
        if silencioso:
            return None
        raise IntegracaoErro("Integração com o Google não configurada (GOOGLE_TOKEN_KEY ausente ou curta).", 503)
    return chave


# Cifragem autenticada só com a biblioteca padrão (funciona igual no Worker e no computador):
# fluxo HMAC-SHA256 em modo contador (cifra) + HMAC-SHA256 do conjunto (integridade). Chaves separadas por derivação.
def _subchaves() -> tuple[bytes, bytes]:
    k = _chave_bytes()
    return hmac.new(k, b"cifra", hashlib.sha256).digest(), hmac.new(k, b"autentica", hashlib.sha256).digest()


def _fluxo(chave: bytes, nonce: bytes, n: int) -> bytes:
    out = bytearray()
    contador = 0
    while len(out) < n:
        out += hmac.new(chave, nonce + contador.to_bytes(8, "big"), hashlib.sha256).digest()
        contador += 1
    return bytes(out[:n])


def cifrar(texto: str) -> str:
    kc, ka = _subchaves()
    nonce = secrets.token_bytes(16)
    dados = texto.encode()
    corpo = bytes(a ^ b for a, b in zip(dados, _fluxo(kc, nonce, len(dados))))
    tag = hmac.new(ka, b"v1" + nonce + corpo, hashlib.sha256).digest()
    return "v1:" + base64.urlsafe_b64encode(nonce + corpo + tag).decode().rstrip("=")


def decifrar(valor: str) -> str:
    if not valor or not valor.startswith("v1:"):
        raise IntegracaoErro("Token armazenado em formato inválido. Conecte a conta de novo.", 409)
    kc, ka = _subchaves()
    try:
        bruto = base64.urlsafe_b64decode(valor[3:] + "=" * (-len(valor[3:]) % 4))
    except ValueError:
        bruto = b""
    if len(bruto) < 48:
        raise IntegracaoErro("Não foi possível ler o token armazenado. Conecte a conta de novo.", 409)
    nonce, corpo, tag = bruto[:16], bruto[16:-32], bruto[-32:]
    if not hmac.compare_digest(tag, hmac.new(ka, b"v1" + nonce + corpo, hashlib.sha256).digest()):
        raise IntegracaoErro("Não foi possível ler o token armazenado (chave diferente). Conecte a conta de novo.", 409)
    return bytes(a ^ b for a, b in zip(corpo, _fluxo(kc, nonce, len(corpo)))).decode()


# ============================================================================ HTTP (Google)
def _http(metodo: str, url: str, cabecalhos: dict | None = None, corpo: bytes | None = None) -> tuple[int, dict]:
    """Chamada HTTPS ao Google. No Worker usa o fetch do runtime; fora dele, urllib. Nunca registra tokens."""
    cabecalhos = dict(cabecalhos or {})
    try:
        from js import Object, fetch  # Pyodide (Cloudflare Workers)
        from pyodide.ffi import run_sync, to_js
    except ImportError:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(url, data=corpo, method=metodo, headers=cabecalhos)
        try:
            with urllib.request.urlopen(req, timeout=20) as res:   # noqa: S310 (somente URLs fixas do Google)
                texto = res.read()
                return res.status, (json.loads(texto) if texto else {})
        except urllib.error.HTTPError as exc:
            texto = exc.read()
            try:
                return exc.code, json.loads(texto) if texto else {}
            except ValueError:
                return exc.code, {}
        except (urllib.error.URLError, TimeoutError, OSError):
            return 0, {"error": "sem_conexao"}
    opcoes = {"method": metodo, "headers": cabecalhos}
    if corpo is not None:
        opcoes["body"] = corpo.decode()
    try:
        resposta = run_sync(fetch(url, to_js(opcoes, dict_converter=Object.fromEntries)))
        texto = run_sync(resposta.text())
    except Exception:  # noqa: BLE001 - falha de rede no runtime
        return 0, {"error": "sem_conexao"}
    try:
        return resposta.status, (json.loads(texto) if texto else {})
    except ValueError:
        return resposta.status, {}


def _form(dados: dict) -> bytes:
    return urlencode(dados).encode()


def _erro_google(status: int, corpo: dict) -> str:
    """Mensagem curta e sem dados sensíveis para mostrar ao usuário."""
    if status == 0:
        return "Sem conexão com o Google. Tente de novo."
    err = corpo.get("error") if isinstance(corpo, dict) else None
    msg = err.get("message") if isinstance(err, dict) else (corpo.get("error_description") if isinstance(corpo, dict) else None)
    if status in (401, 403) and isinstance(err, dict) and "insufficient" in str(msg).lower():
        return "Permissão insuficiente na agenda. Conecte a conta de novo e autorize o acesso."
    if status == 429 or (status == 403 and "rate" in str(msg).lower()):
        return "Limite de uso do Google atingido. Uma nova tentativa será feita em seguida."
    if status >= 500:
        return "O Google não respondeu agora. Uma nova tentativa será feita em seguida."
    return f"Google respondeu {status}: {str(msg or err or 'erro')[:160]}"


# ============================================================================ OAuth (conectar / desconectar)
def _origem(base_url: str) -> str:
    return base_url.rstrip("/")


def url_retorno(base_url: str) -> str:
    return f"{_origem(base_url)}/integracoes/google/retorno"


def iniciar(base_url: str) -> tuple[str, str]:
    """(URL de autorização do Google, valor do cookie de verificação). PKCE + state contra falsificação."""
    if not configurado():
        raise IntegracaoErro("A integração com o Google Agenda ainda não foi configurada pelo administrador.", 503)
    state = secrets.token_urlsafe(24)
    verificador = secrets.token_urlsafe(48)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).decode().rstrip("=")
    params = {
        "client_id": _cfg("GOOGLE_CLIENT_ID"), "redirect_uri": url_retorno(base_url), "response_type": "code",
        "scope": ESCOPOS, "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true",
        "state": state, "code_challenge": desafio, "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(params)}", f"{state}.{verificador}"


def _email_do_id_token(id_token: str | None) -> str | None:
    """E-mail da conta Google. O id_token veio direto do endpoint de token do Google (HTTPS), então dispensa
    verificar a assinatura (OpenID Connect Core, 3.1.3.7)."""
    try:
        partes = (id_token or "").split(".")
        dados = json.loads(base64.urlsafe_b64decode(partes[1] + "=" * (-len(partes[1]) % 4)))
        return str(dados.get("email") or "").lower() or None
    except (ValueError, IndexError):
        return None


def concluir(db, usuario: str, base_url: str, code: str, state: str, cookie: str) -> dict:
    """Troca o código de autorização pelos tokens e registra a conta do usuário."""
    if not usuario:
        raise IntegracaoErro("Entre no sistema antes de conectar o Google Agenda.", 401)
    esperado, _, verificador = (cookie or "").partition(".")
    if not (state and esperado and verificador and hmac.compare_digest(state, esperado)):
        raise IntegracaoErro("A autorização expirou ou não foi iniciada por este navegador. Tente conectar de novo.")
    status, corpo = _http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, _form({
        "code": code, "client_id": _cfg("GOOGLE_CLIENT_ID"), "client_secret": _cfg("GOOGLE_CLIENT_SECRET"),
        "redirect_uri": url_retorno(base_url), "grant_type": "authorization_code", "code_verifier": verificador,
    }))
    if status != 200 or not corpo.get("access_token"):
        raise IntegracaoErro("O Google recusou a autorização. Tente conectar de novo.", 502)
    escopos = set(str(corpo.get("scope") or "").split())
    if "https://www.googleapis.com/auth/calendar.events" not in escopos:
        raise IntegracaoErro("A permissão de acesso à agenda não foi concedida. Conecte de novo e marque a opção da agenda.")
    refresh = corpo.get("refresh_token")
    atual = db.execute("SELECT refresh_token FROM google_contas WHERE usuario_email = %s", (usuario,)).fetchone()
    if not refresh and not atual:
        raise IntegracaoErro("O Google não enviou o acesso permanente. Remova o acesso do sistema na sua conta Google e conecte de novo.")
    google_email = _email_do_id_token(corpo.get("id_token"))
    expira = datetime.now(timezone.utc) + timedelta(seconds=int(corpo.get("expires_in") or 3600) - 60)
    db.execute(
        "INSERT INTO google_contas (usuario_email, google_email, refresh_token, access_token, access_expira, app_url, "
        "status, ultimo_erro, conectado_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, 'ativo', NULL, now(), now()) "
        "ON CONFLICT (usuario_email) DO UPDATE SET google_email = EXCLUDED.google_email, "
        "refresh_token = COALESCE(%s, google_contas.refresh_token), access_token = EXCLUDED.access_token, "
        "access_expira = EXCLUDED.access_expira, app_url = EXCLUDED.app_url, status = 'ativo', ultimo_erro = NULL, "
        "atualizado_em = now()",
        (usuario, google_email, cifrar(refresh) if refresh else atual["refresh_token"], cifrar(corpo["access_token"]),
         expira, _origem(base_url), cifrar(refresh) if refresh else None))
    return conta(db, usuario)


def desconectar(db, usuario: str) -> None:
    """Revoga o acesso no Google (melhor esforço) e apaga os tokens. Os eventos já criados ficam na agenda."""
    row = db.execute("SELECT refresh_token FROM google_contas WHERE usuario_email = %s", (usuario,)).fetchone()
    if not row:
        return
    try:
        _http("POST", REVOKE_URL, {"Content-Type": "application/x-www-form-urlencoded"},
              _form({"token": decifrar(row["refresh_token"])}))
    except IntegracaoErro:
        pass
    db.execute("DELETE FROM google_eventos WHERE usuario_email = %s", (usuario,))
    db.execute("DELETE FROM google_contas WHERE usuario_email = %s", (usuario,))


def _token(db, c: dict) -> str:
    """Access token válido da conta (renova com o refresh token quando venceu)."""
    if c.get("_token"):
        return c["_token"]
    if c.get("access_token") and c.get("access_expira") and c["access_expira"] > datetime.now(timezone.utc):
        c["_token"] = decifrar(c["access_token"])
        return c["_token"]
    try:
        refresh = decifrar(c["refresh_token"])
    except IntegracaoErro as exc:
        db.execute("UPDATE google_contas SET status = 'reconectar', ultimo_erro = %s, atualizado_em = now() "
                   "WHERE usuario_email = %s", (str(exc), c["usuario_email"]))
        raise
    status, corpo = _http("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"}, _form({
        "client_id": _cfg("GOOGLE_CLIENT_ID"), "client_secret": _cfg("GOOGLE_CLIENT_SECRET"),
        "refresh_token": refresh, "grant_type": "refresh_token"}))
    if status == 400 and corpo.get("error") in ("invalid_grant", "unauthorized_client"):
        db.execute("UPDATE google_contas SET status = 'reconectar', ultimo_erro = %s, atualizado_em = now() "
                   "WHERE usuario_email = %s",
                   ("O acesso à agenda foi revogado ou expirou. Conecte a conta Google de novo.", c["usuario_email"]))
        raise IntegracaoErro("O acesso à agenda foi revogado ou expirou. Conecte a conta Google de novo.", 409)
    if status != 200 or not corpo.get("access_token"):
        raise IntegracaoErro(_erro_google(status, corpo), 502)
    expira = datetime.now(timezone.utc) + timedelta(seconds=int(corpo.get("expires_in") or 3600) - 60)
    db.execute("UPDATE google_contas SET access_token = %s, access_expira = %s WHERE usuario_email = %s",
               (cifrar(corpo["access_token"]), expira, c["usuario_email"]))
    c["_token"] = corpo["access_token"]
    return c["_token"]


# ============================================================================ conta e preferências
def _lembretes(valor) -> list[int]:
    try:
        lista = json.loads(valor) if isinstance(valor, str) else list(valor or [])
    except ValueError:
        lista = []
    return sorted({int(m) for m in lista if int(m) in OPCOES_LEMBRETE}, reverse=True)[:MAX_LEMBRETES]


def conta(db, usuario: str | None) -> dict | None:
    if not usuario:
        return None
    r = db.execute("SELECT usuario_email, google_email, vendedor, lembretes, duracao, status, ultimo_erro, conectado_em "
                   "FROM google_contas WHERE usuario_email = %s", (usuario,)).fetchone()
    if not r:
        return None
    resumo = {e: 0 for e in ESTADOS}
    for e, n in db.execute("SELECT estado, count(*) FROM google_eventos WHERE usuario_email = %s GROUP BY estado",
                           (usuario,)).fetchall():
        resumo[e] = n
    resumo["pendente"] += pendentes(db, usuario)
    return {"google_email": r["google_email"], "vendedor": r["vendedor"], "lembretes": _lembretes(r["lembretes"]),
            "duracao": r["duracao"], "status": r["status"], "ultimo_erro": r["ultimo_erro"],
            "conectado_em": r["conectado_em"].isoformat() if hasattr(r["conectado_em"], "isoformat") else r["conectado_em"],
            "resumo": resumo}


def estado_tela(db, usuario: str | None) -> dict:
    if not configurado():           # sem os segredos não há conta a mostrar (nem consulta às tabelas do Google)
        return {"configurado": False, "usuario": usuario, "conta": None, "vendedores": [], "opcoes_lembrete": [],
                "lembretes_padrao": LEMBRETES_PADRAO, "duracoes": list(DURACOES), "max_lembretes": MAX_LEMBRETES}
    vendedores = [r[0] for r in db.execute(
        "SELECT DISTINCT vendedor FROM (SELECT vendedor FROM visitas UNION SELECT vendedor FROM clientes) x "
        "WHERE coalesce(btrim(vendedor), '') <> '' ORDER BY 1").fetchall()]
    ocupados = {r[0].lower(): r[1] for r in db.execute(
        "SELECT vendedor, usuario_email FROM google_contas WHERE vendedor IS NOT NULL").fetchall()}
    return {"configurado": configurado(), "usuario": usuario, "conta": conta(db, usuario),
            "vendedores": [{"nome": v, "ocupado": bool(ocupados.get(v.lower())) and ocupados.get(v.lower()) != usuario}
                           for v in vendedores],
            "opcoes_lembrete": [{"minutos": m, "rotulo": r} for m, r in OPCOES_LEMBRETE.items()],
            "lembretes_padrao": LEMBRETES_PADRAO, "duracoes": list(DURACOES), "max_lembretes": MAX_LEMBRETES}


def salvar_preferencias(db, usuario: str, body: dict) -> dict:
    if not db.execute("SELECT 1 FROM google_contas WHERE usuario_email = %s", (usuario,)).fetchone():
        raise IntegracaoErro("Conecte a conta Google antes de escolher as preferências.", 409)
    body = body or {}
    campos = {}
    vendedor = str(body.get("vendedor") or "").strip()[:visitas.MAX_VENDEDOR] or None
    if vendedor:
        dono = db.execute("SELECT usuario_email FROM google_contas WHERE lower(vendedor) = lower(%s) AND usuario_email <> %s",
                          (vendedor, usuario)).fetchone()
        if dono:
            campos["vendedor"] = "Este responsável já está ligado à conta de outro usuário."
    lembretes = body.get("lembretes", LEMBRETES_PADRAO)
    if not isinstance(lembretes, list) or any(not str(m).isdigit() or int(m) not in OPCOES_LEMBRETE for m in lembretes):
        campos["lembretes"] = "Escolha lembretes da lista."
    elif len(set(map(int, lembretes))) > MAX_LEMBRETES:
        campos["lembretes"] = f"No máximo {MAX_LEMBRETES} lembretes."
    try:
        duracao = int(body.get("duracao", DURACAO_PADRAO))
        if duracao not in DURACOES:
            raise ValueError
    except (TypeError, ValueError):
        campos["duracao"] = "Duração inválida."
        duracao = DURACAO_PADRAO
    if campos:
        err = IntegracaoErro("Corrija os campos destacados.")
        err.campos = campos
        raise err
    db.execute("UPDATE google_contas SET vendedor = %s, lembretes = %s, duracao = %s, atualizado_em = now() "
               "WHERE usuario_email = %s", (vendedor, json.dumps(_lembretes(lembretes)), duracao, usuario))
    return conta(db, usuario)


# ============================================================================ evento: conteúdo e identificador
def _namespace(db) -> str:
    """Prefixo do id dos eventos, sorteado uma vez por banco: ids de bancos diferentes (teste x real) nunca colidem."""
    row = db.execute("SELECT valor FROM configuracoes_sistema WHERE chave = %s", (CHAVE_CFG,)).fetchone()
    valor = row[0] if row else None
    if isinstance(valor, str):
        valor = json.loads(valor)
    ns = (valor or {}).get("namespace")
    if not ns:
        alfabeto = "0123456789abcdefghijklmnopqrstuv"            # base32hex, exigido pelo Google
        ns = "".join(secrets.choice(alfabeto) for _ in range(8))
        db.execute("INSERT INTO configuracoes_sistema (chave, valor, atualizado_em) VALUES (%s, %s::jsonb, %s) "
                   "ON CONFLICT (chave) DO NOTHING",
                   (CHAVE_CFG, json.dumps({"namespace": ns}), datetime.now().isoformat(timespec="seconds")))
        row = db.execute("SELECT valor FROM configuracoes_sistema WHERE chave = %s", (CHAVE_CFG,)).fetchone()
        valor = row[0] if isinstance(row[0], dict) else json.loads(row[0])
        ns = valor["namespace"]
    return ns


def evento_id(ns: str, visita_id: int) -> str:
    return f"sc{ns}v{int(visita_id)}"


UFS = {"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
       "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"}


def _limpo(v) -> str:
    return " ".join(str(v or "").split())


def endereco(r) -> dict:
    """Endereço do cadastro do cliente para navegação: texto completo, se está completo e o link do Waze."""
    logradouro, numero, bairro = _limpo(r.get("endereco")), _limpo(r.get("numero")), _limpo(r.get("bairro"))
    cidade, uf, cep = _limpo(r.get("cidade")), _limpo(r.get("estado")).upper(), _limpo(r.get("cep"))
    digitos = "".join(ch for ch in cep if ch.isdigit())
    if len(digitos) == 8:
        cep = f"{digitos[:5]}-{digitos[5:]}"
    faltando = [n for n, v in (("logradouro", logradouro), ("número", numero), ("cidade", cidade)) if not v]
    if uf not in UFS:
        faltando.append("UF")
    texto = ", ".join(x for x in (
        f"{logradouro}, {numero}" if logradouro and numero else logradouro,
        bairro, f"{cidade} - {uf}" if cidade and uf else cidade or uf, cep) if x)
    lat, lon = r.get("latitude"), r.get("longitude")
    coords_ok = (isinstance(lat, (int, float)) and isinstance(lon, (int, float))
                 and -34.0 <= lat <= 5.5 and -74.0 <= lon <= -28.5 and not (lat == 0 and lon == 0))
    if coords_ok:
        waze = f"https://www.waze.com/ul?ll={lat:.6f}%2C{lon:.6f}&navigate=yes"
    elif not faltando:
        waze = f"https://www.waze.com/ul?q={quote(texto + ', Brasil', safe='')}&navigate=yes"
    else:
        waze = None
    return {"texto": texto, "completo": not faltando, "faltando": faltando, "coordenadas": coords_ok, "waze": waze}


def _corpo_evento(r, c: dict, ns: str, tipos: dict | None = None) -> dict:
    end = endereco(r)
    status = r["status"]
    prefixo = {"realizada": "✓ ", "nao_realizada": "✗ Não realizada: "}.get(status, "")
    tipo = ((tipos or visitas.TIPOS_PADRAO).get(r["tipo"]) or {}).get("rotulo") or r["tipo"]
    cliente = r["cliente_nome"]
    link = f"{(c.get('app_url') or '').rstrip('/')}/#cliente/{r['cliente_id']}" if c.get("app_url") else None
    linhas = [f"Cliente: {cliente}" + (f" (código {r['codigo']})" if r.get("codigo") else ""),
              f"Tipo: {tipo}", f"Responsável: {r.get('vendedor') or '—'}",
              f"Situação: {visitas.STATUS.get(status, status)}",
              f"Endereço: {end['texto'] or 'não cadastrado'}" + ("" if end["completo"] else " (incompleto no cadastro)")]
    if r.get("observacoes"):
        linhas += ["", "Observações:", str(r["observacoes"])]
    if end["waze"] and r["tipo"] == "presencial":
        linhas += ["", f"Abrir no Waze: {end['waze']}"]
    if link:
        linhas += [f"Abrir o cliente no sistema: {link}"]
    if r.get("hora"):
        ini = datetime.fromisoformat(f"{r['data']}T{r['hora']}:00")
        fim = ini + timedelta(minutes=int(c.get("duracao") or DURACAO_PADRAO))
        inicio = {"dateTime": ini.isoformat(), "timeZone": FUSO}
        termino = {"dateTime": fim.isoformat(), "timeZone": FUSO}
    else:                                       # sem horário: evento de dia inteiro
        d = date.fromisoformat(r["data"])
        inicio, termino = {"date": d.isoformat()}, {"date": (d + timedelta(days=1)).isoformat()}
    return {
        "id": evento_id(ns, r["id"]),
        "summary": f"{prefixo}{tipo}: {cliente}"[:250],
        "location": end["texto"] or None,
        "description": "\n".join(linhas)[:7000],
        "start": inicio, "end": termino, "status": "confirmed",
        "reminders": {"useDefault": False,
                      "overrides": [{"method": "popup", "minutes": m} for m in _lembretes(c.get("lembretes"))]},
        "extendedProperties": {"private": {"sistema_visita": str(r["id"])}},
        # sem convidados: o evento é só do responsável (clientes não recebem convite)
    }


# ============================================================================ sincronização
# versão do que foi enviado: impressão digital do CONTEÚDO do evento (tarefa, cliente, endereço e preferências da
# conta). Não depende de horário de alteração, então duas mudanças no mesmo segundo nunca passam despercebidas.
_VERSAO = ("md5(concat_ws('|', v.data, v.hora, v.status, v.tipo, v.vendedor, v.observacoes, v.cliente_id::text, "
           "c.codigo, c.nome_fantasia, c.razao_social, c.endereco, c.numero, c.bairro, c.cidade, c.estado, c.cep, "
           "c.latitude::text, c.longitude::text, gc.lembretes, gc.duracao::text, gc.app_url))")

_CAMPOS = ("v.id, v.cliente_id, v.data, v.hora, v.vendedor, v.observacoes, v.status, v.tipo, c.codigo, "
           "coalesce(c.nome_fantasia, c.razao_social) AS cliente_nome, c.endereco, c.numero, c.bairro, c.cidade, "
           "c.estado, c.cep, c.latitude, c.longitude")


def _janela():
    h = visitas.hoje()
    return h.isoformat(), (h - timedelta(days=ATUALIZA_PASSADO_DIAS)).isoformat(), (h + timedelta(days=HORIZONTE_DIAS)).isoformat()


def _a_enviar_sql(forcar: bool) -> str:
    tentativa = "TRUE" if forcar else f"ge.tentativas < {MAX_TENTATIVAS}"
    return (
        "FROM visitas v JOIN clientes c ON c.id = v.cliente_id "
        "JOIN google_contas gc ON gc.status = 'ativo' AND gc.vendedor IS NOT NULL "
        "  AND lower(gc.vendedor) = lower(btrim(coalesce(v.vendedor, ''))) "
        "LEFT JOIN google_eventos ge ON ge.visita_id = v.id AND ge.usuario_email = gc.usuario_email "
        "WHERE v.status <> 'cancelada' AND v.data <= %(ate)s AND ("
        "  (ge.visita_id IS NULL AND v.data >= %(hoje)s AND v.status = 'agendada')"
        "  OR (ge.estado = 'cancelado' AND v.data >= %(hoje)s AND v.status = 'agendada')"
        f"  OR (ge.estado IN ('pendente', 'erro') AND v.data >= %(desde)s AND {tentativa})"
        f"  OR (ge.estado = 'sincronizado' AND v.data >= %(desde)s AND ge.versao IS DISTINCT FROM {_VERSAO}))")


_A_CANCELAR = (
    "FROM google_eventos ge JOIN google_contas gc ON gc.usuario_email = ge.usuario_email AND gc.status = 'ativo' "
    "LEFT JOIN visitas v ON v.id = ge.visita_id "
    "WHERE ge.estado <> 'cancelado' AND (v.id IS NULL OR v.status = 'cancelada' "
    "  OR gc.vendedor IS NULL OR lower(btrim(coalesce(v.vendedor, ''))) <> lower(gc.vendedor))")


def pendentes(db, usuario: str | None = None) -> int:
    """Quantas tarefas ainda precisam ir para o Google (criação ou alteração ainda não enviada; erros à parte)."""
    hoje, desde, ate = _janela()
    filtro = " AND gc.usuario_email = %(usuario)s" if usuario else ""
    p = {"hoje": hoje, "desde": desde, "ate": ate, "usuario": usuario}
    return int(db.execute("SELECT count(*) " + _a_enviar_sql(False) + filtro +
                          " AND (ge.estado IS NULL OR ge.estado <> 'erro')", p).fetchone()[0])


def _gravar(db, visita_id, usuario, ev_id, estado, versao=None, erro=None, somar_tentativa=False):
    db.execute(
        "INSERT INTO google_eventos (visita_id, usuario_email, evento_id, estado, versao, tentativas, erro, atualizado_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, now()) ON CONFLICT (visita_id, usuario_email) DO UPDATE SET "
        "evento_id = EXCLUDED.evento_id, estado = EXCLUDED.estado, "
        "versao = COALESCE(EXCLUDED.versao, google_eventos.versao), "
        "tentativas = CASE WHEN %s THEN google_eventos.tentativas + 1 ELSE 0 END, "
        "erro = EXCLUDED.erro, atualizado_em = now()",
        (visita_id, usuario, ev_id, estado, versao, 1 if somar_tentativa else 0, erro, somar_tentativa))


def _chamar(db, c: dict, metodo: str, url: str, corpo: dict | None = None) -> tuple[int, dict]:
    cab = {"Authorization": f"Bearer {_token(db, c)}"}
    dados = None
    if corpo is not None:
        cab["Content-Type"] = "application/json"
        dados = json.dumps(corpo, ensure_ascii=False).encode()
    status, resp = _http(metodo, url, cab, dados)
    if status == 401:                       # token venceu entre a leitura e a chamada: renova uma vez
        c.pop("_token", None)
        c["access_expira"] = None
        cab["Authorization"] = f"Bearer {_token(db, c)}"
        status, resp = _http(metodo, url, cab, dados)
    return status, resp


def _enviar(db, c: dict, r, ns: str, tipos: dict) -> None:
    """Cria ou atualiza o evento da visita. Id determinístico: nunca duplica."""
    corpo = _corpo_evento(r, c, ns, tipos)
    ev = corpo["id"]
    q = "?sendUpdates=none"
    status, resp = _chamar(db, c, "PUT", f"{EVENTOS_URL}/{ev}{q}", corpo)
    if status in (404, 410):                # ainda não existe: cria com o mesmo id
        status, resp = _chamar(db, c, "POST", f"{EVENTOS_URL}{q}", corpo)
        if status == 409:                   # criado por outra execução ao mesmo tempo: atualiza
            status, resp = _chamar(db, c, "PUT", f"{EVENTOS_URL}/{ev}{q}", corpo)
    if status not in (200, 201):
        raise IntegracaoErro(_erro_google(status, resp), 502)


def _fechar(db, exc: Exception) -> None:
    """Erro conhecido: grava o que já foi decidido (ex.: conta marcada para reconectar). Inesperado: desfaz."""
    if isinstance(exc, IntegracaoErro):
        db.commit()
    else:
        db.rollback()


def _texto(exc: Exception) -> str:
    return str(exc) if isinstance(exc, IntegracaoErro) else "Falha inesperada ao enviar ao Google. Tente de novo."


def _cancelar(db, c: dict, ev: str) -> None:
    status, resp = _chamar(db, c, "DELETE", f"{EVENTOS_URL}/{ev}?sendUpdates=none")
    if status not in (200, 204, 404, 410):
        raise IntegracaoErro(_erro_google(status, resp), 502)


def sincronizar(db, limite: int = LIMITE_EXECUCAO, forcar: bool = False, usuario: str | None = None,
                visita_id: int | None = None) -> dict:
    """Envia ao Google o que mudou. Cada item é gravado (commit) logo após a chamada: uma falha no meio não
    perde o que já foi feito, e repetir nunca duplica. Retorna o resumo da execução."""
    if not configurado():
        return {"feitos": 0, "erros": 0, "restantes": 0, "configurado": False}
    hoje, desde, ate = _janela()
    p = {"hoje": hoje, "desde": desde, "ate": ate, "usuario": usuario, "visita": visita_id}
    extra = (" AND gc.usuario_email = %(usuario)s" if usuario else "") + (" AND v.id = %(visita)s" if visita_id else "")
    extra_c = (" AND ge.usuario_email = %(usuario)s" if usuario else "") + (" AND ge.visita_id = %(visita)s" if visita_id else "")
    if forcar:                              # "Tentar de novo": erros voltam a valer, mesmo com 5 tentativas
        db.execute("UPDATE google_eventos ge SET tentativas = 0 WHERE estado = 'erro'" + extra_c, p)
    cancelar = db.execute("SELECT ge.visita_id, ge.usuario_email, ge.evento_id " + _A_CANCELAR + extra_c +
                          " ORDER BY ge.atualizado_em LIMIT %(lim)s", {**p, "lim": limite}).fetchall()
    enviar = db.execute(f"SELECT {_CAMPOS}, gc.usuario_email AS conta, {_VERSAO} AS versao_atual "
                        + _a_enviar_sql(forcar) + extra + " ORDER BY v.atualizado_em DESC LIMIT %(lim)s",
                        {**p, "lim": limite}).fetchall()
    db.commit()
    if not cancelar and not enviar:
        return {"feitos": 0, "erros": 0, "restantes": 0, "configurado": True}
    contas = {r["usuario_email"]: dict(r) for r in db.execute(
        "SELECT usuario_email, refresh_token, access_token, access_expira, lembretes, duracao, app_url "
        "FROM google_contas WHERE status = 'ativo'").fetchall()}
    ns = _namespace(db)
    tipos = visitas.load_config(db)["tipos"]
    db.commit()
    feitos = erros = 0
    bloqueadas = set()
    for r in cancelar:
        if feitos + erros >= limite:
            break
        c = contas.get(r["usuario_email"])
        if not c or r["usuario_email"] in bloqueadas:
            continue
        try:
            _cancelar(db, c, r["evento_id"])
            _gravar(db, r["visita_id"], r["usuario_email"], r["evento_id"], "cancelado")
            feitos += 1
        except Exception as exc:  # noqa: BLE001 - uma tarefa com problema não para as outras
            if not isinstance(exc, IntegracaoErro):
                current_app.logger.warning("Google Agenda: falha inesperada (%s)", type(exc).__name__)
            elif exc.status == 409:
                bloqueadas.add(r["usuario_email"])
            _fechar(db, exc)
            _gravar(db, r["visita_id"], r["usuario_email"], r["evento_id"], "erro", erro=_texto(exc), somar_tentativa=True)
            erros += 1
        db.commit()
    for r in enviar:
        if feitos + erros >= limite:
            break
        c = contas.get(r["conta"])
        if not c or r["conta"] in bloqueadas:
            continue
        ev = evento_id(ns, r["id"])
        try:
            _enviar(db, c, r, ns, tipos)
            _gravar(db, r["id"], r["conta"], ev, "sincronizado", versao=r["versao_atual"])
            feitos += 1
        except Exception as exc:  # noqa: BLE001 - uma tarefa com problema não para as outras
            if not isinstance(exc, IntegracaoErro):
                current_app.logger.warning("Google Agenda: falha inesperada (%s)", type(exc).__name__)
            elif exc.status == 409:
                bloqueadas.add(r["conta"])
            _fechar(db, exc)
            _gravar(db, r["id"], r["conta"], ev, "erro", erro=_texto(exc), somar_tentativa=True)
            erros += 1
        db.commit()
    return {"feitos": feitos, "erros": erros, "restantes": pendentes(db, usuario) if not visita_id else 0,
            "configurado": True}


# ============================================================================ estado por visita (telas)
def estados_visitas(db, ids) -> dict[int, dict]:
    """Situação no Google de cada tarefa (para o indicador nos cartões). Tarefa de responsável sem conta: ausente."""
    ids = [int(i) for i in ids]
    if not ids:
        return {}
    hoje, desde, ate = _janela()
    rows = db.execute(
        f"SELECT v.id, ge.estado, ge.erro, ({_VERSAO}) IS NOT DISTINCT FROM ge.versao AS em_dia, gc.google_email, "
        "gc.status AS conta_status, gc.ultimo_erro, v.status, v.data "
        "FROM visitas v JOIN clientes c ON c.id = v.cliente_id "
        "JOIN google_contas gc ON gc.vendedor IS NOT NULL "
        "  AND lower(gc.vendedor) = lower(btrim(coalesce(v.vendedor, ''))) "
        "LEFT JOIN google_eventos ge ON ge.visita_id = v.id AND ge.usuario_email = gc.usuario_email "
        "WHERE v.id = ANY(%s)", (ids,)).fetchall()
    out = {}
    for r in rows:
        estado, erro = r["estado"], r["erro"]
        if estado is None:
            if r["status"] != "agendada" or r["data"] < hoje or r["data"] > ate:
                continue                     # fora do que é enviado (passada, concluída antes de conectar etc.)
            estado = "pendente"
        elif estado == "sincronizado" and not r["em_dia"]:
            estado = "pendente"
        if r["conta_status"] != "ativo" and estado in ("pendente", "erro"):
            estado, erro = "erro", r["ultimo_erro"] or "Conecte a conta Google de novo."
        out[r["id"]] = {"estado": estado, "erro": erro if estado == "erro" else None, "conta": r["google_email"]}
    return out
