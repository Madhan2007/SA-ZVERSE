-- ============================================================================
-- READ-ONLY Schema Inspection Queries for Teammate's Supabase Project
-- Target Project Ref: avjezfukuimxmjibcwaw
--
-- SAFE: SELECT-only queries against information_schema / pg_catalog.
-- Run these in the Supabase SQL Editor (do NOT run old schema.sql).
-- Share ONLY the schema structure output (NEVER share keys or user data).
-- ============================================================================

-- 1. List all public tables and their exact columns, types, nullability, defaults
SELECT
    c.table_name,
    c.ordinal_position,
    c.column_name,
    c.data_type,
    c.udt_name,
    c.is_nullable,
    c.column_default
FROM information_schema.columns AS c
JOIN information_schema.tables AS t
    ON t.table_schema = c.table_schema
   AND t.table_name = c.table_name
WHERE c.table_schema = 'public'
  AND t.table_type = 'BASE TABLE'
ORDER BY c.table_name, c.ordinal_position;

-- 2. List primary keys, unique constraints, and foreign-key relationships
SELECT
    tc.table_name,
    tc.constraint_type,
    tc.constraint_name,
    kcu.column_name,
    ccu.table_name AS referenced_table,
    ccu.column_name AS referenced_column
FROM information_schema.table_constraints AS tc
JOIN information_schema.key_column_usage AS kcu
    ON tc.constraint_name = kcu.constraint_name
   AND tc.table_schema = kcu.table_schema
LEFT JOIN information_schema.constraint_column_usage AS ccu
    ON ccu.constraint_name = tc.constraint_name
   AND ccu.table_schema = tc.table_schema
WHERE tc.table_schema = 'public'
ORDER BY tc.table_name, tc.constraint_type, tc.constraint_name, kcu.ordinal_position;

-- 3. Check enum values and CHECK constraints (roles, statuses, member_role, etc.)
SELECT
    t.typname AS enum_name,
    e.enumlabel AS enum_value,
    e.enumsortorder
FROM pg_type AS t
JOIN pg_enum AS e ON e.enumtypid = t.oid
JOIN pg_namespace AS n ON n.oid = t.typnamespace
WHERE n.nspname = 'public'
ORDER BY t.typname, e.enumsortorder;

SELECT
    conrelid::regclass AS table_name,
    conname AS constraint_name,
    pg_get_constraintdef(oid) AS definition
FROM pg_constraint
WHERE contype = 'c'
  AND connamespace = 'public'::regnamespace
ORDER BY table_name, constraint_name;

-- 4. Inspect Row Level Security status and policies (without modifying RLS)
SELECT
    schemaname,
    tablename,
    rowsecurity
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;

SELECT
    tablename,
    policyname,
    permissive,
    roles,
    cmd,
    qual,
    with_check
FROM pg_policies
WHERE schemaname = 'public'
ORDER BY tablename, policyname;

-- 5. List existing SQL triggers/functions on auth.users or public tables
SELECT
    event_object_schema,
    event_object_table,
    trigger_name,
    event_manipulation,
    action_timing,
    action_statement
FROM information_schema.triggers
WHERE event_object_schema IN ('public', 'auth')
ORDER BY event_object_schema, event_object_table, trigger_name;

-- 6. Inspect current non-sensitive reference counts / enum setups (no PII)
SELECT 'hackathons' AS table_name, count(*) AS row_count FROM public.hackathons
UNION ALL SELECT 'rubric_versions', count(*) FROM public.rubric_versions
UNION ALL SELECT 'evaluation_criteria', count(*) FROM public.evaluation_criteria
UNION ALL SELECT 'user_roles', count(*) FROM public.user_roles;
