import { PGlite } from '@electric-sql/pglite'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
// Run with node and @electric-sql/pglite in an isolated test environment.
const db = new PGlite()
const sql=readFileSync(new URL('../../migrations/028_admin_delete_participant.sql',import.meta.url),'utf8')
const [a,t,p,u,j,d]=Array.from({length:6},()=>crypto.randomUUID())
await db.exec(`create schema auth; create role authenticated;create role anon;create role service_role;
create table auth.users(id uuid primary key,email text);
create table profiles(id uuid references auth.users on delete cascade primary key,full_name text);
create table participants(id uuid primary key,profile_id uuid references profiles);
create table user_roles(user_id uuid,role text);
create table teams(id uuid, team_name text);
create table team_members(team_id uuid, participant_id uuid,member_role text);
create table evaluators(profile_id uuid);
create table projects(id uuid,team_id uuid,project_title text);
create table project_documents(id uuid,project_id uuid,document_url text);
create table project_submissions(id uuid,project_id uuid);
create table evaluator_assignments(id uuid,project_id uuid,assignment_status text);
create table evaluations(assignment_id uuid);
create table rankings(project_id uuid);
create table ranking_audit_history(project_id uuid);
create table project_versions(submission_id uuid);
create table project_links(project_id uuid);
create table team_invitations(team_id uuid,participant_id uuid);
create table participant_registrations(participant_id uuid);
create table notifications(user_id uuid);
insert into auth.users values ('${u}','demo@test.invalid');
insert into profiles values ('${u}','Demo');
insert into user_roles values ('${a}','admin'),('${u}','participant');
insert into participants values ('${p}','${u}');
insert into teams values ('${t}','test');
insert into team_members values ('${t}','${p}','leader');
insert into projects values ('${j}','${t}','project');
insert into project_documents values ('${d}','${j}','/api/participant/files/sb-12345678123456781234567812345678_demo.pdf');`)
await db.exec(sql)
const call=async(email=null,rev=null,admin=a)=>(await db.query('select admin_delete_participant($1,$2,$3,$4,$5) as result',[admin,t,p,email,rev])).rows[0].result
const [e,b,r]=Array.from({length:3},()=>crypto.randomUUID())
await db.exec(`
alter table evaluations add column id uuid, add column evaluation_status text default 'finalized', add column finalized_at timestamptz default now();
alter table rankings add column id uuid, add column admin_review_status text,add column published_at timestamptz,add column submitted_to_admin boolean,add column final_rank integer,add column manual_adjustment_reason text;
create table evaluation_scores(id uuid,evaluation_id uuid,score int);
create function guard_final_scores() returns trigger language plpgsql as $$
begin
 if exists(select from public.evaluations where id=old.evaluation_id and evaluation_status='finalized') then
   raise exception 'Finalized evaluation scores cannot be modified.';
 end if;
 return old;
end $$;
create trigger protect_scores before delete on evaluation_scores for each row execute function guard_final_scores();
create table evaluation_history(evaluation_id uuid);
create table evaluation_comments(evaluation_id uuid);
create table evaluation_correction_requests(evaluation_id uuid);
create table evaluation_correction_history(evaluation_id uuid);
insert into evaluator_assignments values ('${b}','${j}','completed');
insert into evaluations(assignment_id,id) values ('${b}','${e}');
insert into evaluation_scores values (gen_random_uuid(),'${e}',5);
insert into rankings values ('${j}','${r}','pending',null,true,1,null);
insert into ranking_audit_history values ('${j}');
insert into rankings values (gen_random_uuid(),gen_random_uuid(),'published',now(),true,2,null);`)
const old=readFileSync(new URL('../../migrations/019_backend_compatibility.sql',import.meta.url),'utf8')
await db.exec(old.slice(old.indexOf('CREATE OR REPLACE FUNCTION public.prevent_protected_ranking_delete'),old.indexOf('EXECUTE FUNCTION public.prevent_protected_ranking_delete();')+'EXECUTE FUNCTION public.prevent_protected_ranking_delete();'.length))
await db.exec(readFileSync(new URL('../../migrations/029_admin_force_delete.sql',import.meta.url),'utf8'))
const force=async(v={},phrase=null,who=a)=>(await db.query('select admin_force_delete_participant($1,$2,$3,$4,$5,$6) as result',[who,t,p,v.email??null,v.revision??null,phrase])).rows[0].result
const v=await force(), ok="FORCE DELETE"
await assert.rejects(force(v,ok), /Finalized evaluation scores/)
await db.exec(readFileSync(new URL('../../migrations/030_force_delete_finalized_scores.sql',import.meta.url),'utf8'))
assert.deepEqual(v.force,{evaluations:1,scores:1,rankings:1,history:1})
await assert.rejects(force(v,ok,u))
await assert.rejects(force(v))
await assert.rejects(force({...v,email:'wrong'},ok))
await assert.rejects(call(v.email,v.revision))
await db.exec('update evaluation_scores set score=10')
await assert.rejects(force(v,ok))
await db.exec(`update rankings set admin_review_status='approved' where id='${r}'`)
assert.ok(!(await force()).force)
await assert.rejects(force(v,ok))
await db.exec(`update rankings set admin_review_status='pending' where id='${r}';create table blocker(i uuid references auth.users); insert into blocker values ('${u}')`)
const latest=await force()
await assert.rejects(force(latest,ok))
assert.deepEqual(await force(),latest)
await db.exec('drop table blocker')
assert.ok((await force(latest,ok)).deleted)
for (const table of ['profiles','teams','auth.users','projects','project_documents','participants','evaluations','evaluation_scores','ranking_audit_history']) assert.equal((await db.query('select * from '+table)).rows.length,0)
assert.equal((await db.query('select * from rankings')).rows.length,1)
console.log('PASS double confirmation, admin, official result protection, stale marks, rollback, matching records only')
await db.close()
