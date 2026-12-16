"""Rodada 29 — Google Agenda (OAuth por usuário, sincronização sem duplicar) e links do Waze.

O Google é simulado (FakeGoogle): nenhuma chamada real sai dos testes. O que se verifica:
  - conectar (state + PKCE), preferências, desconectar (revoga e apaga os tokens);
  - tokens gravados CIFRADOS (o texto do token nunca aparece no banco nem nas respostas);
  - criar / alterar / cancelar / excluir / trocar responsável -> evento criado, atualizado ou cancelado;
  - repetir a sincronização não duplica; falha vira "erro" e a nova tentativa resolve;
  - token vencido é renovado; acesso revogado pede reconexão;
  - lembretes escolhidos vão no evento; nenhum convidado é adicionado;
  - endereço completo / incompleto / coordenadas -> link do Waze correto ou aviso.
"""
import base64
import json
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

from clientes import google_agenda, visitas

HOJE = date(2026, 12, 8)
USUARIO = "vendedora@empresa.com"


@pytest.fixture(autouse=True)
def dia_fixo(monkeypatch):
    monkeypatch.setattr(visitas, "hoje", lambda: HOJE)


class FakeGoogle:
    def __init__(self):
        self.eventos = {}            # id -> corpo (status confirmed/cancelled)
        self.chamadas = []
        self.falhar = 0              # próximas N chamadas de evento respondem 503
        self.token_valido = "tok-1"
        self.revogado = False
        self.refresh_emitido = "refresh-SEGREDO-123"

    def __call__(self, metodo, url, cabecalhos=None, corpo=None):
        self.chamadas.append((metodo, url))
        if url.startswith(google_agenda.TOKEN_URL):
            dados = parse_qs(corpo.decode())
            if dados["grant_type"][0] == "authorization_code":
                payload = base64.urlsafe_b64encode(json.dumps({"email": "Vendedora@Gmail.com"}).encode()).decode().rstrip("=")
                return 200, {"access_token": self.token_valido, "refresh_token": self.refresh_emitido,
                             "expires_in": 3600, "id_token": f"x.{payload}.y",
                             "scope": "openid https://www.googleapis.com/auth/calendar.events email"}
            if self.revogado:
                return 400, {"error": "invalid_grant"}
            assert dados["refresh_token"][0] == self.refresh_emitido
            self.token_valido = "tok-renovado"
            return 200, {"access_token": self.token_valido, "expires_in": 3600}
        if url.startswith(google_agenda.REVOKE_URL):
            self.revogado = True
            return 200, {}
        assert url.startswith(google_agenda.EVENTOS_URL)
        if cabecalhos.get("Authorization") != f"Bearer {self.token_valido}":
            return 401, {"error": {"message": "Invalid Credentials"}}
        if self.falhar:
            self.falhar -= 1
            return 503, {"error": {"message": "Backend Error"}}
        caminho = urlsplit(url).path
        ev_id = caminho.rsplit("/", 1)[-1] if caminho != urlsplit(google_agenda.EVENTOS_URL).path else None
        if metodo == "POST":
            ev = json.loads(corpo)
            if ev["id"] in self.eventos:
                return 409, {"error": {"message": "The requested identifier already exists."}}
            self.eventos[ev["id"]] = ev
            return 200, ev
        if metodo == "PUT":
            if ev_id not in self.eventos:
                return 404, {"error": {"message": "Not Found"}}
            self.eventos[ev_id] = json.loads(corpo)
            return 200, self.eventos[ev_id]
        if metodo == "DELETE":
            if ev_id not in self.eventos or self.eventos[ev_id].get("status") == "cancelled":
                return 410, {}
            self.eventos[ev_id]["status"] = "cancelled"
            return 204, {}
        raise AssertionError(metodo)

    def ativos(self):
        return {k: v for k, v in self.eventos.items() if v.get("status") != "cancelled"}


@pytest.fixture()
def google(monkeypatch, app):
    fake = FakeGoogle()
    monkeypatch.setattr(google_agenda, "_http", fake)
    app.config.update(GOOGLE_CLIENT_ID="cliente.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET="segredo-cliente",
                      GOOGLE_TOKEN_KEY=base64.urlsafe_b64encode(b"k" * 32).decode(), USUARIO_LOCAL=USUARIO)
    return fake


def _cliente(client, codigo="1", **extra):
    dados = {"codigo": codigo, "razao_social": f"Empresa {codigo}", "cep": "01310-100", "vendedor": "Ana",
             "endereco": "Avenida Paulista", "numero": "1000", "bairro": "Bela Vista", "cidade": "São Paulo",
             "estado": "SP", **extra}
    r = client.post("/api/clientes", json=dados)
    assert r.status_code == 201, r.json
    return r.json["id"]


def _tarefa(client, cid, data="2026-12-10", hora="09:30", vendedor="Ana", **extra):
    r = client.post("/api/visitas", json={"cliente_id": cid, "data": data, "hora": hora, "tipo": "presencial",
                                          "vendedor": vendedor, **extra})
    assert r.status_code == 201, r.json
    return r.json["visita"]


def _conectar(client, vendedor="Ana", lembretes=(1440, 30)):
    r = client.get("/integracoes/google/conectar")
    assert r.status_code == 302
    destino = urlsplit(r.headers["Location"])
    q = parse_qs(destino.query)
    assert destino.netloc == "accounts.google.com"
    assert q["scope"][0] == google_agenda.ESCOPOS and q["access_type"][0] == "offline"
    assert q["code_challenge_method"][0] == "S256" and q["redirect_uri"][0].endswith("/integracoes/google/retorno")
    r = client.get(f"/integracoes/google/retorno?code=abc&state={q['state'][0]}")
    assert r.headers["Location"].endswith("google=conectado"), r.headers["Location"]
    r = client.put("/api/integracoes/google", json={"vendedor": vendedor, "lembretes": list(lembretes), "duracao": 60})
    assert r.status_code == 200, r.json
    return r.json


def _sync(client, **body):
    r = client.post("/api/integracoes/google/sincronizar", json=body)
    assert r.status_code == 200, r.json
    return r.json


def test_conectar_guarda_tokens_cifrados_e_mostra_conta(client, app, google, consulta):
    estado = _conectar(client)
    assert estado["configurado"] and estado["conta"]["google_email"] == "vendedora@gmail.com"
    assert estado["conta"]["vendedor"] == "Ana" and estado["conta"]["lembretes"] == [1440, 30]
    linha = consulta("SELECT refresh_token, access_token FROM google_contas")[0]
    assert "SEGREDO" not in json.dumps(dict(linha)) and linha["refresh_token"].startswith("v1:")
    with app.app_context():
        assert google_agenda.decifrar(linha["refresh_token"]) == google.refresh_emitido
    assert "SEGREDO" not in json.dumps(client.get("/api/integracoes/google").json)


def test_state_invalido_nao_conecta(client, google, consulta):
    client.get("/integracoes/google/conectar")
    r = client.get("/integracoes/google/retorno?code=abc&state=outro")
    assert r.headers["Location"].endswith("google=erro")
    assert consulta("SELECT count(*) FROM google_contas")[0][0] == 0
    r = client.get("/integracoes/google/retorno?error=access_denied")
    assert r.headers["Location"].endswith("google=negado")


def test_sem_configuracao_nao_conecta_nem_chama_google(client, app, google):
    app.config.update(GOOGLE_CLIENT_SECRET=None)
    assert client.get("/api/integracoes/google").json["configurado"] is False
    assert client.get("/integracoes/google/conectar").headers["Location"].endswith("google=nao-configurado")
    assert _sync(client)["configurado"] is False and google.chamadas == []


def test_criar_alterar_cancelar_sem_duplicar(client, google, consulta):
    _conectar(client)
    cid = _cliente(client)
    v = _tarefa(client, cid, observacoes="Levar proposta")
    assert v["google"]["estado"] == "pendente"
    assert _sync(client)["feitos"] == 1
    assert len(google.ativos()) == 1
    ev = next(iter(google.ativos().values()))
    assert ev["summary"] == "Visita presencial: Empresa 1"
    assert ev["start"] == {"dateTime": "2026-12-10T09:30:00", "timeZone": "America/Sao_Paulo"}
    assert ev["end"]["dateTime"] == "2026-12-10T10:30:00"
    assert ev["location"] == "Avenida Paulista, 1000, Bela Vista, São Paulo - SP, 01310-100"
    assert "Levar proposta" in ev["description"] and "Responsável: Ana" in ev["description"]
    assert f"/#cliente/{cid}" in ev["description"] and "waze.com/ul" in ev["description"]
    assert ev["reminders"] == {"useDefault": False, "overrides": [{"method": "popup", "minutes": 1440},
                                                                   {"method": "popup", "minutes": 30}]}
    assert "attendees" not in ev                                   # cliente nunca é convidado
    linha = consulta("SELECT evento_id, estado FROM google_eventos")[0]
    assert linha["estado"] == "sincronizado" and linha["evento_id"] == ev["id"]
    # repetir não faz nada; nada duplica
    assert _sync(client)["feitos"] == 0 and len(google.eventos) == 1
    assert client.get("/api/visitas?de=2026-12-10&ate=2026-12-10").json["visitas"][0]["google"]["estado"] == "sincronizado"
    # alterar data e horário -> mesmo evento atualizado
    r = client.put(f"/api/visitas/{v['id']}", json={"data": "2026-12-11", "hora": "14:00"})
    assert r.status_code == 200, r.json
    assert r.json["visita"]["google"]["estado"] == "pendente"
    assert _sync(client)["feitos"] == 1 and len(google.eventos) == 1
    assert google.eventos[ev["id"]]["start"]["dateTime"] == "2026-12-11T14:00:00"
    # cancelar -> evento cancelado
    client.post(f"/api/visitas/{v['id']}/mover", json={"etapa": "cancelada"})
    assert _sync(client)["feitos"] == 1
    assert google.ativos() == {} and consulta("SELECT estado FROM google_eventos")[0][0] == "cancelado"
    assert _sync(client)["feitos"] == 0


def test_criacao_repetida_depois_de_falha_nao_duplica(client, google, consulta):
    """O evento foi criado no Google mas a resposta se perdeu: a nova tentativa encontra o mesmo id e só atualiza."""
    _conectar(client)
    _tarefa(client, _cliente(client))
    _sync(client)
    consulta("DELETE FROM google_eventos")                          # o sistema "não soube" do sucesso
    assert _sync(client)["feitos"] == 1
    assert len(google.eventos) == 1 and consulta("SELECT estado FROM google_eventos")[0][0] == "sincronizado"


def test_falha_vira_erro_e_nova_tentativa_resolve(client, google, consulta):
    _conectar(client)
    v = _tarefa(client, _cliente(client))
    google.falhar = 10
    r = _sync(client)
    assert r["erros"] == 1 and google.ativos() == {}
    linha = consulta("SELECT estado, erro, tentativas FROM google_eventos")[0]
    assert linha["estado"] == "erro" and "não respondeu" in linha["erro"] and linha["tentativas"] == 1
    assert client.get("/api/visitas?de=2026-12-10&ate=2026-12-10").json["visitas"][0]["google"]["estado"] == "erro"
    assert client.get("/api/visitas?de=2026-12-10&ate=2026-12-10").status_code == 200   # a tarefa continua no sistema
    google.falhar = 0
    assert _sync(client, forcar=True)["feitos"] == 1
    assert len(google.ativos()) == 1 and consulta("SELECT estado, tentativas FROM google_eventos")[0]["tentativas"] == 0
    assert v["id"]


def test_erros_param_apos_cinco_tentativas_ate_tentar_de_novo(client, google, consulta):
    _conectar(client)
    _tarefa(client, _cliente(client))
    google.falhar = 100
    for _ in range(7):
        _sync(client)
    assert consulta("SELECT tentativas FROM google_eventos")[0][0] == google_agenda.MAX_TENTATIVAS
    google.falhar = 0
    assert _sync(client)["feitos"] == 0                             # parou sozinho
    assert _sync(client, forcar=True)["feitos"] == 1                # "Tentar de novo"


def test_token_vencido_renova_e_revogado_pede_reconexao(client, google, consulta):
    _conectar(client)
    _tarefa(client, _cliente(client))
    consulta("UPDATE google_contas SET access_expira = now() - interval '1 minute'")
    assert _sync(client)["feitos"] == 1 and google.token_valido == "tok-renovado"
    _tarefa(client, _cliente(client, "2"), data="2026-12-12")
    consulta("UPDATE google_contas SET access_expira = now() - interval '1 minute'")
    google.revogado = True
    r = _sync(client)
    assert r["feitos"] == 0
    conta = client.get("/api/integracoes/google").json["conta"]
    assert conta["status"] == "reconectar" and "Conecte" in conta["ultimo_erro"]


def test_responsavel_trocado_ou_tarefa_excluida_cancela_evento(client, google, consulta):
    _conectar(client)
    cid = _cliente(client)
    v1 = _tarefa(client, cid)
    v2 = _tarefa(client, cid, data="2026-12-15")
    _sync(client)
    assert len(google.ativos()) == 2
    client.put(f"/api/visitas/{v1['id']}", json={"vendedor": "Bruno"})       # Bruno não tem conta ligada
    consulta("DELETE FROM visitas WHERE id = %s", (v2["id"],))
    _sync(client)
    assert google.ativos() == {}


def test_tarefas_passadas_sem_responsavel_ou_de_outro_nao_sao_enviadas(client, google):
    _conectar(client)
    cid = _cliente(client)
    _tarefa(client, cid, data="2026-12-01")                          # passada
    _tarefa(client, cid, data="2026-12-20", vendedor="")             # sem responsável
    _tarefa(client, cid, data="2026-12-21", vendedor="Bruno")        # de outro
    _tarefa(client, cid, data="2026-12-22", vendedor="ana")          # mesmo responsável (maiúsculas não importam)
    assert _sync(client)["feitos"] == 1 and len(google.ativos()) == 1


def test_sem_horario_vira_evento_de_dia_inteiro_e_lembretes_escolhidos(client, google):
    _conectar(client, lembretes=(60,))
    _tarefa(client, _cliente(client), hora="")
    _sync(client)
    ev = next(iter(google.ativos().values()))
    assert ev["start"] == {"date": "2026-12-10"} and ev["end"] == {"date": "2026-12-11"}
    assert ev["reminders"]["overrides"] == [{"method": "popup", "minutes": 60}]
    # mudar os lembretes atualiza os eventos já criados
    client.put("/api/integracoes/google", json={"vendedor": "Ana", "lembretes": [1440], "duracao": 30})
    assert _sync(client)["feitos"] == 1
    assert next(iter(google.ativos().values()))["reminders"]["overrides"] == [{"method": "popup", "minutes": 1440}]


def test_preferencias_validas_e_responsavel_unico(client, app, google, consulta):
    _conectar(client)
    r = client.put("/api/integracoes/google", json={"vendedor": "Ana", "lembretes": [7], "duracao": 60})
    assert r.status_code == 400 and "lembretes" in r.json["campos"]
    consulta("INSERT INTO google_contas (usuario_email, refresh_token, vendedor) VALUES ('outro@x.com', 'v1:x', 'Bruno')")
    r = client.put("/api/integracoes/google", json={"vendedor": "bruno", "lembretes": [30], "duracao": 60})
    assert r.status_code == 400 and "vendedor" in r.json["campos"]


def test_desconectar_revoga_e_apaga_tokens(client, google, consulta):
    _conectar(client)
    _tarefa(client, _cliente(client))
    _sync(client)
    r = client.delete("/api/integracoes/google")
    assert r.status_code == 200 and r.json["conta"] is None
    assert google.revogado
    assert consulta("SELECT count(*) FROM google_contas")[0][0] == 0
    assert consulta("SELECT count(*) FROM google_eventos")[0][0] == 0
    assert client.get("/api/visitas?de=2026-12-10&ate=2026-12-10").json["visitas"][0]["google"] is None


def test_waze_endereco_coordenadas_e_incompleto(client, consulta):
    c1 = _cliente(client, "1", complemento="Sala 5")
    c2 = _cliente(client, "2", numero="")
    c3 = _cliente(client, "3")
    consulta("UPDATE clientes SET latitude = -23.561414, longitude = -46.655881 WHERE id = %s", (c3,))
    for cid in (c1, c2, c3):
        _tarefa(client, cid)
    vs = {v["cliente_id"]: v for v in client.get("/api/visitas?de=2026-12-10&ate=2026-12-10").json["visitas"]}
    e1, e2, e3 = vs[c1]["endereco"], vs[c2]["endereco"], vs[c3]["endereco"]
    assert e1["completo"] and e1["waze"] == ("https://www.waze.com/ul?q=Avenida%20Paulista%2C%201000%2C%20Bela%20Vista"
                                             "%2C%20S%C3%A3o%20Paulo%20-%20SP%2C%2001310-100%2C%20Brasil&navigate=yes")
    assert not e2["completo"] and e2["faltando"] == ["número"] and e2["waze"] is None
    assert e3["coordenadas"] and e3["waze"] == "https://www.waze.com/ul?ll=-23.561414%2C-46.655881&navigate=yes"


def test_coordenadas_invalidas_usam_endereco():
    base = {"endereco": "Rua A", "numero": "1", "bairro": "", "cidade": "Campinas", "estado": "sp", "cep": ""}
    assert "q=" in google_agenda.endereco({**base, "latitude": 0.0, "longitude": 0.0})["waze"]
    assert "q=" in google_agenda.endereco({**base, "latitude": 48.85, "longitude": 2.35})["waze"]   # fora do Brasil
    assert google_agenda.endereco({**base, "estado": "XX"})["waze"] is None


def test_cifra_detecta_alteracao(app):
    with app.app_context():
        app.config["GOOGLE_TOKEN_KEY"] = base64.urlsafe_b64encode(b"z" * 32).decode()
        c = google_agenda.cifrar("abc")
        assert google_agenda.decifrar(c) == "abc" and google_agenda.cifrar("abc") != c
        adulterado = c[:-2] + ("A" if c[-2] != "A" else "B") + c[-1]
        with pytest.raises(google_agenda.IntegracaoErro):
            google_agenda.decifrar(adulterado)


def test_token_ilegivel_vira_erro_e_pede_reconexao(client, google, consulta):
    _conectar(client)
    _tarefa(client, _cliente(client))
    consulta("UPDATE google_contas SET refresh_token = 'v1:falso', access_token = NULL")
    r = _sync(client, forcar=True)
    assert r["erros"] == 1 and google.ativos() == {}
    assert consulta("SELECT estado FROM google_eventos")[0][0] == "erro"
    conta = client.get("/api/integracoes/google").json["conta"]
    assert conta["status"] == "reconectar"


def test_falha_inesperada_num_item_nao_para_os_outros(client, google, monkeypatch, consulta):
    _conectar(client)
    cid = _cliente(client)
    v1 = _tarefa(client, cid)
    _tarefa(client, cid, data="2026-12-11")
    original = google_agenda._corpo_evento

    def quebra(r, *a, **k):
        if r["id"] == v1["id"]:
            raise RuntimeError("defeito")
        return original(r, *a, **k)
    monkeypatch.setattr(google_agenda, "_corpo_evento", quebra)
    r = _sync(client)
    assert r == {**r, "feitos": 1, "erros": 1}
    estados = dict(consulta("SELECT visita_id, estado FROM google_eventos").__iter__() and
                   [(x["visita_id"], x["estado"]) for x in consulta("SELECT visita_id, estado FROM google_eventos")])
    assert estados[v1["id"]] == "erro" and len(google.ativos()) == 1
