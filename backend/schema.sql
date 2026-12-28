-- ============================================================================
-- SA-ZVERSE-AI · Supabase (PostgreSQL) Database Schema
-- Run this script in the Supabase SQL Editor.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ----------------------------------------------------------------------------
-- 1. users
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.users (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email           text NOT NULL UNIQUE,
    username        text UNIQUE,
    password_hash   text NOT NULL,
    full_name       text NOT NULL,
    role            text NOT NULL DEFAULT 'participant'
                    CHECK (role IN ('participant', 'evaluator', 'admin')),
    accepted_terms  boolean NOT NULL DEFAULT false,
    accepted_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_users_email ON public.users (lower(email));
CREATE INDEX IF NOT EXISTS idx_users_username ON public.users (lower(username));
CREATE INDEX IF NOT EXISTS idx_users_role ON public.users (role);

-- ----------------------------------------------------------------------------
-- 2. domains
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.domains (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL UNIQUE,
    description text NOT NULL DEFAULT ''
);

-- ----------------------------------------------------------------------------
-- 3. teams
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.teams (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_name         text NOT NULL,
    leader_id         uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    domain_id         uuid NOT NULL REFERENCES public.domains(id) ON DELETE RESTRICT,
    stage_status      text NOT NULL DEFAULT 'pending'
                      CHECK (stage_status IN ('pending', 'in_progress', 'completed')),
    team_size         integer NOT NULL DEFAULT 1 CHECK (team_size BETWEEN 1 AND 2),
    college_name      text NOT NULL DEFAULT '',
    department        text NOT NULL DEFAULT '',
    leader_name       text NOT NULL DEFAULT '',
    leader_email      text NOT NULL DEFAULT '',
    leader_phone      text NOT NULL DEFAULT '',
    registration_code text UNIQUE,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_teams_leader_id ON public.teams (leader_id);
CREATE INDEX IF NOT EXISTS idx_teams_domain_id ON public.teams (domain_id);
CREATE INDEX IF NOT EXISTS idx_teams_stage_status ON public.teams (stage_status);

-- ----------------------------------------------------------------------------
-- 4. team_members
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.team_members (
    id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id uuid NOT NULL REFERENCES public.teams(id) ON DELETE CASCADE,
    name    text NOT NULL,
    email   text NOT NULL,
    phone   text NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_team_members_team_id ON public.team_members (team_id);

-- ----------------------------------------------------------------------------
-- 5. projects
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.projects (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id            uuid NOT NULL UNIQUE REFERENCES public.teams(id) ON DELETE CASCADE,
    project_title      text NOT NULL,
    problem_statement  text NOT NULL,
    objectives         text NOT NULL DEFAULT '',
    technologies       text NOT NULL DEFAULT '',
    github_url         text NOT NULL DEFAULT '',
    demo_video_url     text,
    drive_file_id      text,
    architecture_image jsonb NOT NULL DEFAULT '[]'::jsonb,
    documentation      jsonb NOT NULL DEFAULT '[]'::jsonb,
    supporting_files   jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_projects_team_id ON public.projects (team_id);
CREATE INDEX IF NOT EXISTS idx_projects_drive_file_id ON public.projects (drive_file_id);

-- ----------------------------------------------------------------------------
-- 6. evaluations
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.evaluations (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id           uuid NOT NULL UNIQUE REFERENCES public.teams(id) ON DELETE CASCADE,
    evaluator_id      uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    scores            jsonb NOT NULL DEFAULT '{}'::jsonb,
    total_score       numeric(6, 2) NOT NULL DEFAULT 0,
    status            text NOT NULL DEFAULT 'draft'
                      CHECK (status IN ('draft', 'finalized', 'correction_requested')),
    comments          text NOT NULL DEFAULT '',
    correction_reason text,
    updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_evaluations_team_id ON public.evaluations (team_id);
CREATE INDEX IF NOT EXISTS idx_evaluations_evaluator_id ON public.evaluations (evaluator_id);
CREATE INDEX IF NOT EXISTS idx_evaluations_status ON public.evaluations (status);

-- ----------------------------------------------------------------------------
-- 7. rankings
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.rankings (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    team_id                  uuid NOT NULL UNIQUE REFERENCES public.teams(id) ON DELETE CASCADE,
    provisional_rank         integer NOT NULL CHECK (provisional_rank >= 1),
    final_rank               integer CHECK (final_rank >= 1),
    manual_adjustment_reason text,
    submitted_to_admin       boolean NOT NULL DEFAULT false,
    submission_note          text,
    updated_at               timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_rankings_team_id ON public.rankings (team_id);
CREATE INDEX IF NOT EXISTS idx_rankings_provisional_rank ON public.rankings (provisional_rank);

-- ----------------------------------------------------------------------------
-- Row Level Security (backend connects with Supabase Service Role Key)
-- ----------------------------------------------------------------------------
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.domains ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.teams ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.team_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rankings ENABLE ROW LEVEL SECURITY;

-- Allow public read of project domains if queried via anon key, while keeping
-- all mutations and private tables restricted to the FastAPI backend service role.
DROP POLICY IF EXISTS "Allow public read of domains" ON public.domains;
CREATE POLICY "Allow public read of domains"
    ON public.domains
    FOR SELECT
    USING (true);

-- ----------------------------------------------------------------------------
-- Seed default SA-ZVERSE-AI project domains
-- ----------------------------------------------------------------------------
INSERT INTO public.domains (name, description) VALUES
    ('Smart Agriculture', 'Autonomous crop advisory, irrigation planning, and precision farming AI agents.'),
    ('Healthcare AI', 'Clinical intake, triage support, medical RAG, and patient safety workflows.'),
    ('Education Technology', 'Adaptive tutoring, regional-language learning, and curriculum assessment agents.'),
    ('Sustainable Cities', 'Municipal routing, urban climate intelligence, and campus/city microgrid optimization.'),
    ('FinTech & Security', 'Fraud triage, compliance auditing, and autonomous LLM security testing.'),
    ('Accessible AI', 'Voice-first, assistive, and inclusive AI interfaces for public services.')
ON CONFLICT (name) DO NOTHING;
