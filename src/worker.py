"""Entrada do Cloudflare Worker (Python Workers + WSGI).

A mesma aplicação Flask do `python run.py`, criada no modo Cloudflare:
  - banco pelo binding HYPERDRIVE (uma conexão por requisição, fechada no fim dela);
  - sem alteração de esquema na inicialização (migrações: scripts/migrar_schema.py);
  - login com Supabase Auth (e-mail e senha), validado no backend; só usuários autorizados
    (variáveis SUPABASE_URL e SUPABASE_PUBLISHABLE_KEY; nenhuma chave secreta no Worker);
  - CSS/JS pelo Workers Static Assets.
"""
# Importados aqui, no início, para entrarem no "memory snapshot" que a Cloudflare grava no deploy.
# Sem isso, cada nova instância importaria esses módulos na primeira requisição (CPU cobrada nela,
# o que estoura o limite de CPU do plano gratuito, especialmente na importação de planilhas).
import pg8000.dbapi  # noqa: F401  driver PostgreSQL usado com o Hyperdrive
import openpyxl  # noqa: F401  leitura de .xlsx
import defusedxml.ElementTree  # noqa: F401  leitura segura de .xls (XML)
from workers import wsgi

from clientes import create_app
from clientes.db import get_db
from clientes import autenticacao, cloudflare, configs, contracts, importer  # noqa: F401

app = create_app(cloudflare=True)

class Default(wsgi.entrypoint(app)):
    """Requisições (fetch) pela aplicação Flask; o agendamento (Cron Trigger) envia ao Google Agenda as tarefas
    que mudaram — sem depender de alguém abrir o sistema. Sem a integração configurada, não faz chamadas."""

    async def scheduled(self, controller, env, ctx):
        from clientes import google_agenda
        with app.test_request_context("/__agendamento", environ_overrides={"workers.env": env}):
            try:
                resultado = google_agenda.sincronizar(get_db())
                print(f"google_agenda: {resultado}")      # só contagens (nunca tokens)
            except Exception as exc:  # noqa: BLE001 - o agendamento não pode derrubar o Worker
                print(f"google_agenda: falha {type(exc).__name__}")
