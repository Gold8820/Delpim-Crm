-- Banco do Supabase para o Cloudflare Workers (Hyperdrive). Idempotente: pode rodar mais de uma vez.
-- Nada é apagado: só cria o que falta, concede permissões e liga o RLS.
--
-- Separação de permissões:
--   * migração (este script e scripts/migrar_schema.py): usuário "postgres" do Supabase (tem DDL);
--   * aplicação (Worker, via Hyperdrive): usuário "app_clientes", só SELECT/INSERT/UPDATE/DELETE,
--     sem DDL, sem BYPASSRLS, sem acesso a outros schemas do Supabase (auth, storage, vault...).
--
-- A senha do app_clientes NÃO fica aqui. Defina-a à parte (SQL Editor do Supabase):
--     ALTER ROLE app_clientes PASSWORD '<senha forte>';
-- e use a mesma senha só na configuração do Hyperdrive.

-- 1) Tabela que a versão atual da aplicação usa para guardar planilhas entre as etapas da importação
--    (no Cloudflare não há disco). Igual à de clientes/db.py.
CREATE TABLE IF NOT EXISTS public.arquivos_importacao (
    token TEXT PRIMARY KEY,
    extensao TEXT NOT NULL,
    conteudo BYTEA NOT NULL,
    criado_em TEXT NOT NULL
);

-- 2) Usuário da aplicação (criado sem senha utilizável; a senha é definida à parte, ver acima).
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_clientes') THEN
        CREATE ROLE app_clientes LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
            CONNECTION LIMIT 40;
    END IF;
END $$;
-- unaccent() (ordenação/busca sem acento) fica no schema "extensions" do Supabase.
ALTER ROLE app_clientes SET search_path = public, extensions;
ALTER ROLE app_clientes SET statement_timeout = '30s';
ALTER ROLE app_clientes SET idle_in_transaction_session_timeout = '60s';

GRANT USAGE ON SCHEMA public TO app_clientes;
GRANT USAGE ON SCHEMA extensions TO app_clientes;
GRANT SELECT, INSERT, UPDATE, DELETE ON
    public.clientes, public.pagamentos_mensais, public.importacoes, public.contratos,
    public.contrato_valores, public.configuracoes_importacao, public.curvas_abc,
    public.arquivos_importacao, public.identificadores_externos
    TO app_clientes;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_clientes;

-- 3) API pública do Supabase (anon/authenticated) sem nenhum acesso às tabelas do sistema.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated;

-- 4) RLS ligado em todas as tabelas. Única política: o usuário da aplicação.
--    (O usuário "postgres", usado em migrações e pelo backend antigo, ignora RLS e continua funcionando.)
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['clientes', 'pagamentos_mensais', 'importacoes', 'contratos', 'contrato_valores',
                             'configuracoes_importacao', 'curvas_abc', 'arquivos_importacao',
                             'identificadores_externos']
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
        IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = t
                       AND policyname = 'app_clientes_acesso') THEN
            EXECUTE format('CREATE POLICY app_clientes_acesso ON public.%I FOR ALL TO app_clientes '
                           'USING (true) WITH CHECK (true)', t);
        END IF;
    END LOOP;
END $$;

-- 5) Login (Supabase Auth): lista de usuários autorizados pela empresa.
--    O login é validado no backend do Worker; o JWT do usuário NÃO chega ao PostgreSQL (o Worker conecta
--    pelo Hyperdrive como app_clientes), por isso o controle é feito na aplicação + nesta lista.
--    A aplicação só LÊ a lista (SELECT). Quem cadastra/desativa é o administrador, no SQL Editor:
--      INSERT INTO public.usuarios_autorizados (email, nome) VALUES ('pessoa@empresa.com.br', 'Nome');
--      UPDATE public.usuarios_autorizados SET ativo = false WHERE email = 'pessoa@empresa.com.br';
CREATE TABLE IF NOT EXISTS public.usuarios_autorizados (
    email TEXT PRIMARY KEY CHECK (email = lower(btrim(email)) AND email LIKE '%_@_%'),
    nome TEXT,
    ativo BOOLEAN NOT NULL DEFAULT true,
    criado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE public.usuarios_autorizados ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.usuarios_autorizados FROM anon, authenticated, app_clientes;
GRANT SELECT ON public.usuarios_autorizados TO app_clientes;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'usuarios_autorizados'
                   AND policyname = 'app_clientes_leitura') THEN
        CREATE POLICY app_clientes_leitura ON public.usuarios_autorizados FOR SELECT TO app_clientes USING (true);
    END IF;
END $$;

-- 6) Importação automática: dados adicionais das planilhas e configurações gerais (fonte do valor pago).
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS dados_extras JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.contratos ADD COLUMN IF NOT EXISTS dados_extras JSONB NOT NULL DEFAULT '{}'::jsonb;
CREATE TABLE IF NOT EXISTS public.configuracoes_sistema (
    chave TEXT PRIMARY KEY,
    valor JSONB NOT NULL,
    atualizado_em TEXT NOT NULL
);
ALTER TABLE public.configuracoes_sistema ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.configuracoes_sistema FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.configuracoes_sistema TO app_clientes;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'configuracoes_sistema'
                   AND policyname = 'app_clientes_acesso') THEN
        CREATE POLICY app_clientes_acesso ON public.configuracoes_sistema FOR ALL TO app_clientes
            USING (true) WITH CHECK (true);
    END IF;
END $$;

-- 6b) Perfil comercial do cliente (classificação automática, editável). Só adiciona colunas.
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS tipo_cadastro TEXT;
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS escritorio_contabil TEXT;
-- (situacao_contabil e segmento_nome, criadas por versões anteriores, não são mais usadas; ficam no banco sem uso)
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS regiao1 TEXT;
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS regiao2 TEXT;
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS perfil_auto JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS perfil_manual JSONB NOT NULL DEFAULT '[]'::jsonb;

-- 6c) Agenda de visitas e tarefas (rodadas 20 e 21). Só adições: tabela nova e uma coluna nova em clientes.
ALTER TABLE public.clientes ADD COLUMN IF NOT EXISTS ultima_visita_realizada TEXT;
CREATE TABLE IF NOT EXISTS public.visitas (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    cliente_id BIGINT NOT NULL REFERENCES public.clientes (id) ON DELETE CASCADE,
    data TEXT NOT NULL CHECK (data ~ '^[0-9]{4}-[0-1][0-9]-[0-3][0-9]$'),
    hora TEXT CHECK (hora IS NULL OR hora ~ '^[0-2][0-9]:[0-5][0-9]$'),
    vendedor TEXT,
    observacoes TEXT,
    status TEXT NOT NULL DEFAULT 'agendada'
        CHECK (status IN ('agendada', 'realizada', 'cancelada', 'nao_realizada')),
    origem TEXT NOT NULL DEFAULT 'manual' CHECK (origem IN ('manual', 'automatica')),
    tipo TEXT NOT NULL DEFAULT 'presencial' CHECK (tipo IN ('presencial', 'whatsapp', 'homio')),
    realizada_em TEXT,
    competencia TEXT CHECK (competencia IS NULL OR competencia ~ '^[0-9]{4}-[0-1][0-9]$'),
    curva TEXT,
    regiao TEXT,
    ajustada BOOLEAN NOT NULL DEFAULT false,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    CHECK ((status = 'realizada') = (realizada_em IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_visitas_data ON public.visitas (data);
CREATE INDEX IF NOT EXISTS idx_visitas_cliente ON public.visitas (cliente_id, data);
CREATE UNIQUE INDEX IF NOT EXISTS uq_visitas_automatica_mes ON public.visitas (cliente_id, tipo, competencia)
    WHERE origem = 'automatica';
ALTER TABLE public.visitas ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.visitas FROM anon, authenticated;
-- DELETE só para tarefas automáticas ainda não tocadas (agendadas, não ajustadas), retiradas quando a curva, a região
-- ou a regra mudam. A política restritiva abaixo garante no banco que visita realizada, cancelada, não realizada,
-- ajustada ou lançada pelo usuário nunca é apagada pela aplicação (exclusão de cliente remove em cascata).
GRANT SELECT, INSERT, UPDATE, DELETE ON public.visitas TO app_clientes;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_clientes;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'visitas'
                   AND policyname = 'app_clientes_acesso') THEN
        CREATE POLICY app_clientes_acesso ON public.visitas FOR ALL TO app_clientes
            USING (true) WITH CHECK (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'visitas'
                   AND policyname = 'visitas_exclusao_so_automatica_pendente') THEN
        CREATE POLICY visitas_exclusao_so_automatica_pendente ON public.visitas AS RESTRICTIVE FOR DELETE
            TO app_clientes USING (origem = 'automatica' AND status = 'agendada' AND NOT ajustada);
    END IF;
END $$;

-- 6d) Quadro de tarefas (Kanban, rodada 24). Só adições: uma coluna em visitas e a tabela de histórico.
ALTER TABLE public.visitas ADD COLUMN IF NOT EXISTS etapa TEXT;
CREATE TABLE IF NOT EXISTS public.visitas_historico (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    visita_id BIGINT NOT NULL REFERENCES public.visitas (id) ON DELETE CASCADE,
    etapa_anterior TEXT,
    etapa_nova TEXT,
    status_anterior TEXT,
    status_novo TEXT NOT NULL,
    usuario TEXT,
    alterado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_visitas_historico ON public.visitas_historico (visita_id, alterado_em);
ALTER TABLE public.visitas_historico ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.visitas_historico FROM anon, authenticated;
-- histórico: a aplicação só lê e inclui (sem UPDATE/DELETE)
GRANT SELECT, INSERT ON public.visitas_historico TO app_clientes;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_clientes;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'visitas_historico'
                   AND policyname = 'app_clientes_leitura') THEN
        CREATE POLICY app_clientes_leitura ON public.visitas_historico FOR SELECT TO app_clientes USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'visitas_historico'
                   AND policyname = 'app_clientes_inclusao') THEN
        CREATE POLICY app_clientes_inclusao ON public.visitas_historico FOR INSERT TO app_clientes WITH CHECK (true);
    END IF;
END $$;

-- 6f) Finalização de tarefas (rodada 31). Só adições: momento real da finalização (horário do servidor, com fuso)
--     e o usuário que finalizou. A data agendada (data/hora) nunca é alterada ao finalizar.
ALTER TABLE public.visitas ADD COLUMN IF NOT EXISTS finalizada_em TEXT;
ALTER TABLE public.visitas ADD COLUMN IF NOT EXISTS finalizada_por TEXT;

-- 6e) Google Agenda (rodada 29). Só adições: contas Google por usuário (tokens cifrados pelo Worker com
--     GOOGLE_TOKEN_KEY; o banco guarda só o texto cifrado) e o controle de sincronização das tarefas.
CREATE TABLE IF NOT EXISTS public.google_contas (
    usuario_email TEXT PRIMARY KEY,
    google_email TEXT,
    vendedor TEXT,
    refresh_token TEXT NOT NULL,
    access_token TEXT,
    access_expira TIMESTAMPTZ,
    lembretes TEXT NOT NULL DEFAULT '[1440, 30]',
    duracao INTEGER NOT NULL DEFAULT 60 CHECK (duracao BETWEEN 5 AND 480),
    app_url TEXT,
    status TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('ativo', 'reconectar')),
    ultimo_erro TEXT,
    conectado_em TIMESTAMPTZ NOT NULL DEFAULT now(),
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_google_contas_vendedor ON public.google_contas (lower(vendedor)) WHERE vendedor IS NOT NULL;
CREATE TABLE IF NOT EXISTS public.google_eventos (
    visita_id BIGINT NOT NULL,
    usuario_email TEXT NOT NULL,
    evento_id TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('pendente', 'sincronizado', 'erro', 'cancelado')),
    versao TEXT,
    tentativas INTEGER NOT NULL DEFAULT 0,
    erro TEXT,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (visita_id, usuario_email)
);
CREATE INDEX IF NOT EXISTS idx_google_eventos_estado ON public.google_eventos (usuario_email, estado);
ALTER TABLE public.google_contas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.google_eventos ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.google_contas, public.google_eventos FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.google_contas, public.google_eventos TO app_clientes;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'google_contas'
                   AND policyname = 'app_clientes_acesso') THEN
        CREATE POLICY app_clientes_acesso ON public.google_contas FOR ALL TO app_clientes USING (true) WITH CHECK (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'google_eventos'
                   AND policyname = 'app_clientes_acesso') THEN
        CREATE POLICY app_clientes_acesso ON public.google_eventos FOR ALL TO app_clientes USING (true) WITH CHECK (true);
    END IF;
END $$;

-- 6g) Negócios (funil de oportunidades, rodadas 33-34). Só adições: duas tabelas novas e uma coluna vazia em visitas
--     (tarefa ligada a um negócio); nenhum dado existente muda.
CREATE TABLE IF NOT EXISTS public.negocios (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    titulo TEXT NOT NULL,
    cliente_id BIGINT REFERENCES public.clientes (id) ON DELETE SET NULL,
    empresa TEXT,
    contato TEXT,
    valor_centavos BIGINT CHECK (valor_centavos >= 0),
    vendedor TEXT,
    etapa TEXT NOT NULL,
    previsao_fechamento TEXT,
    observacoes TEXT,
    fechado_em TEXT,
    ordem DOUBLE PRECISION NOT NULL DEFAULT 0,
    criado_por TEXT,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
ALTER TABLE public.negocios ADD COLUMN IF NOT EXISTS ordem DOUBLE PRECISION NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_negocios_etapa ON public.negocios (etapa);
CREATE INDEX IF NOT EXISTS idx_negocios_cliente ON public.negocios (cliente_id);
CREATE TABLE IF NOT EXISTS public.negocios_historico (
    id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    negocio_id BIGINT NOT NULL REFERENCES public.negocios (id) ON DELETE CASCADE,
    etapa_anterior TEXT,
    etapa_nova TEXT NOT NULL,
    usuario TEXT,
    alterado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_negocios_historico ON public.negocios_historico (negocio_id, alterado_em);
-- tarefa ligada a uma oportunidade (opcional). Excluir o negócio só desfaz o vínculo: a tarefa continua.
ALTER TABLE public.visitas ADD COLUMN IF NOT EXISTS negocio_id BIGINT REFERENCES public.negocios (id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_visitas_negocio ON public.visitas (negocio_id) WHERE negocio_id IS NOT NULL;
ALTER TABLE public.negocios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.negocios_historico ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.negocios, public.negocios_historico FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.negocios TO app_clientes;
-- histórico: a aplicação só lê e inclui (as linhas somem junto com o negócio, em cascata)
GRANT SELECT, INSERT ON public.negocios_historico TO app_clientes;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_clientes;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'negocios'
                   AND policyname = 'app_clientes_acesso') THEN
        CREATE POLICY app_clientes_acesso ON public.negocios FOR ALL TO app_clientes USING (true) WITH CHECK (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'negocios_historico'
                   AND policyname = 'app_clientes_leitura') THEN
        CREATE POLICY app_clientes_leitura ON public.negocios_historico FOR SELECT TO app_clientes USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'negocios_historico'
                   AND policyname = 'app_clientes_inclusao') THEN
        CREATE POLICY app_clientes_inclusao ON public.negocios_historico FOR INSERT TO app_clientes WITH CHECK (true);
    END IF;
END $$;

-- 6h) Tarefas: quem criou a atividade (rodada 35). Só adição: coluna vazia; as tarefas antigas ficam sem o dado
--     e as automáticas aparecem como "Sistema".
ALTER TABLE public.visitas ADD COLUMN IF NOT EXISTS criado_por TEXT;

-- 7) Conferência: RLS ligado, política presente, nenhum privilégio para anon/authenticated.
SELECT c.relname AS tabela,
       c.relrowsecurity AS rls_ativo,
       EXISTS (SELECT 1 FROM pg_policies p WHERE p.schemaname = 'public' AND p.tablename = c.relname
               AND p.policyname = 'app_clientes_acesso') AS politica_app,
       has_table_privilege('anon', c.oid, 'SELECT') AS anon_le,
       has_table_privilege('app_clientes', c.oid, 'SELECT') AS app_le
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY 1;
