begin;
alter table public.participant_deletion_log add column if not exists force_counts jsonb;

create or replace function public.admin_force_delete_participant(
  actor uuid, tid uuid, pid uuid, confirmation text default null,
  revision text default null, phrase text default null
) returns jsonb language plpgsql security definer set search_path='' as $$
declare
  view_data jsonb;
  project_ids uuid[];
  eval_ids uuid[];
  counts jsonb;
  outcome jsonb;
  fresh jsonb;
begin
  -- Reuse the normal role, identity, membership and team locks.
  view_data := public.admin_delete_participant(actor,tid,pid);
  if view_data->>'blocked' is null or view_data->>'solo' is distinct from 'true' then
    if confirmation is not null then raise exception 'Review team membership again'; end if;
    return view_data;
  end if;
  select array_agg(id) into project_ids from public.projects where team_id=tid;
  perform 1 from public.evaluations e join public.evaluator_assignments a on a.id=e.assignment_id
    where a.project_id=any(project_ids) for update of e;
  select array_agg(e.id) into eval_ids from public.evaluations e join public.evaluator_assignments a
    on a.id=e.assignment_id where a.project_id=any(project_ids);
  perform 1 from public.rankings where project_id=any(project_ids) for update;
  perform 1 from public.evaluation_scores where evaluation_id=any(eval_ids) for update;
  perform 1 from public.ranking_audit_history where project_id=any(project_ids) for update;
  if exists(select from public.rankings where project_id=any(project_ids)
    and (admin_review_status in ('approved','published') or published_at is not null)) then
    if confirmation is not null then raise exception 'Official results are protected'; end if;
    return view_data || jsonb_build_object('blocked','Approved or published results cannot be deleted.');
  end if;
  counts := jsonb_build_object(
    'evaluations',coalesce(cardinality(eval_ids),0),
    'scores',(select count(*) from public.evaluation_scores where evaluation_id=any(eval_ids)),
    'rankings',(select count(*) from public.rankings where project_id=any(project_ids)),
    'history',(select count(*) from public.ranking_audit_history where project_id=any(project_ids)));
  view_data := view_data || jsonb_build_object('force',counts,'revision',md5(jsonb_build_array(view_data,counts,
    (select jsonb_agg(e order by id) from public.evaluations e where id=any(eval_ids)),
    (select jsonb_agg(s order by id) from public.evaluation_scores s where evaluation_id=any(eval_ids)),
    (select jsonb_agg(r order by id) from public.rankings r where project_id=any(project_ids)))::text));
  if confirmation is null then return view_data; end if;
  if confirmation is distinct from (view_data->>'email') or phrase is distinct from 'FORCE DELETE'
    or revision is distinct from (view_data->>'revision') then raise exception 'Check both confirmations and refresh preview'; end if;

  -- Withdraw only this team's provisional entries. All protection triggers remain enabled.
  update public.rankings set submitted_to_admin=false, final_rank=null, manual_adjustment_reason=null
    where project_id=any(project_ids);
  delete from public.ranking_audit_history where project_id=any(project_ids);
  delete from public.rankings where project_id=any(project_ids);
  delete from public.evaluation_correction_history where evaluation_id=any(eval_ids);
  delete from public.evaluation_correction_requests where evaluation_id=any(eval_ids);
  delete from public.evaluation_history where evaluation_id=any(eval_ids);
  delete from public.evaluation_comments where evaluation_id=any(eval_ids);
  update public.evaluations set evaluation_status='draft', finalized_at=null
    where id=any(eval_ids) and evaluation_status='finalized';
  delete from public.evaluation_scores where evaluation_id=any(eval_ids);
  delete from public.evaluations where id=any(eval_ids);
  delete from public.evaluator_assignments where project_id=any(project_ids);
  fresh := public.admin_delete_participant(actor,tid,pid);
  if fresh->>'solo' is distinct from 'true' then raise exception 'Team changed'; end if;
  outcome := public.admin_delete_participant(actor,tid,pid,confirmation,fresh->>'revision');
  if outcome->>'deleted' is distinct from 'true' then raise exception 'Deletion failed'; end if;
  update public.participant_deletion_log set force_counts=counts where id=(outcome->>'receipt')::uuid;
  return outcome;
end $$;
revoke all on function public.admin_force_delete_participant(uuid,uuid,uuid,text,text,text) from public,anon,authenticated;
grant execute on function public.admin_force_delete_participant(uuid,uuid,uuid,text,text,text) to service_role;
commit;
