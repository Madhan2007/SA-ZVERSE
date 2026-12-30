begin;
create table if not exists public.participant_deletion_log (
  id uuid primary key default gen_random_uuid(),
  actor uuid not null, participant uuid not null, team uuid not null,
  removed_team boolean not null, pending_files text[] not null,
  deleted_at timestamptz not null default now()
);
alter table public.participant_deletion_log enable row level security;
revoke all on public.participant_deletion_log from public, anon, authenticated;
grant select, update(pending_files) on public.participant_deletion_log to service_role;

create or replace function public.admin_delete_participant(
  actor uuid, tid uuid, pid uuid, confirmation text default null, revision text default null
) returns jsonb language plpgsql security definer set search_path='' as $$
declare
  uid uuid;
  mail text;
  label text;
  team_label text;
  roster jsonb;
  projects uuid[];
  files text[] := '{}';
  preview jsonb;
  reason text;
  solo boolean;
  receipt uuid;
begin
  perform 1 from public.user_roles where user_id=actor and role='admin' for share;
  if not found then raise insufficient_privilege; end if;
  select team_name into strict team_label from public.teams where id=tid for update;
  perform 1 from public.team_members where team_id=tid for update;
  select profile_id into strict uid from public.participants where id=pid for update;
  select email into strict mail from auth.users where id=uid for update;
  select full_name into strict label from public.profiles where id=uid for update;
  perform 1 from public.user_roles where user_id=uid for update;
  if uid=actor or coalesce(mail,'')='' or
    not exists(select from public.team_members where team_id=tid and participant_id=pid) or
    exists(select from public.team_members where team_id<>tid and participant_id=pid) or
    exists(select from public.evaluators where profile_id=uid) or
    not exists(select from public.user_roles where user_id=uid and role='participant') or
    exists(select from public.user_roles where user_id=uid and role is distinct from 'participant')
  then raise insufficient_privilege; end if;
  select jsonb_agg(jsonb_build_array(participant_id,member_role) order by participant_id)
    into roster from public.team_members where team_id=tid;
  solo := jsonb_array_length(roster)=1;
  if not solo and exists(select from public.team_members where participant_id=pid and member_role='leader')
    then reason := 'Transfer team leadership before deleting this account.'; end if;
  perform 1 from public.projects where team_id=tid for update;
  select array_agg(id order by id) into projects from public.projects where team_id=tid;
  perform 1 from public.evaluator_assignments where project_id=any(projects) for update;
  perform 1 from public.project_documents where project_id=any(projects) for update;
  perform 1 from public.project_submissions where project_id=any(projects) for update;
  if exists(select from public.evaluator_assignments a where a.project_id=any(projects)
    and (a.assignment_status is distinct from 'assigned' or exists(select from public.evaluations e where e.assignment_id=a.id)))
    or exists(select from public.rankings where project_id=any(projects))
    or exists(select from public.ranking_audit_history where project_id=any(projects))
    then reason := 'Evaluation or ranking records are protected. Deletion is blocked.'; end if;
  preview := jsonb_build_object('id',pid,'email',mail,'name',label,'team',team_label,'solo',solo,
    'blocked',reason,'projects',coalesce((select jsonb_agg(project_title order by id) from public.projects where team_id=tid),'[]'::jsonb),
    'documents',(select count(*) from public.project_documents where project_id=any(projects)),
    'submissions',(select count(*) from public.project_submissions where project_id=any(projects)),
    'assignments',(select count(*) from public.evaluator_assignments where project_id=any(projects)));
  preview := preview || jsonb_build_object('revision',md5(jsonb_build_array(actor,uid,tid,preview,roster,projects,
    (select jsonb_agg(d order by id) from public.project_documents d where project_id=any(projects)),
    (select jsonb_agg(s order by id) from public.project_submissions s where project_id=any(projects)),
    (select jsonb_agg(a order by id) from public.evaluator_assignments a where project_id=any(projects)))::text));
  if confirmation is null then return preview; end if;
  if reason is not null or confirmation<>mail or revision is distinct from (preview->>'revision')
    then raise exception 'Review the participant again'; end if;
  if solo then
    select coalesce(array_agg(distinct substr(d.document_url,length('/api/participant/files/')+1)),'{}')
      into files from public.project_documents d where d.project_id=any(projects)
      and d.document_url ~ '^/api/participant/files/sb-[0-9a-f]{32}_[[:alnum:]_.-]{1,255}$'
      and not exists(select from public.project_documents x where x.document_url=d.document_url
        and not (x.project_id=any(projects)));
    delete from public.evaluator_assignments where project_id=any(projects);
    delete from public.project_versions where submission_id in
      (select id from public.project_submissions where project_id=any(projects));
    delete from public.project_submissions where project_id=any(projects);
    delete from public.project_links where project_id=any(projects);
    delete from public.project_documents where project_id=any(projects);
    delete from public.projects where team_id=tid;
    delete from public.team_invitations where team_id=tid;
  end if;
  delete from public.team_invitations where participant_id=pid;
  delete from public.team_members where participant_id=pid and team_id=tid;
  if solo then delete from public.teams where id=tid; end if;
  delete from public.participant_registrations where participant_id=pid;
  delete from public.participants where id=pid;
  delete from public.notifications where user_id=uid;
  delete from public.user_roles where user_id=uid;
  delete from auth.users where id=uid;
  if not found or exists(select from public.profiles where id=uid) then raise exception 'Account cleanup failed'; end if;
  insert into public.participant_deletion_log(actor,participant,team,removed_team,pending_files)
    values(actor,pid,tid,solo,files) returning id into receipt;
  return jsonb_build_object('deleted',true,'receipt',receipt,'files',files);
end $$;
revoke all on function public.admin_delete_participant(uuid,uuid,uuid,text,text) from public,anon,authenticated;
grant execute on function public.admin_delete_participant(uuid,uuid,uuid,text,text) to service_role;
commit;
