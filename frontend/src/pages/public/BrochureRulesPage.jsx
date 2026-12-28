import { useState } from 'react'
import { ArrowRight, Download, FileCheck2, ShieldCheck } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { BROCHURE_VERSION, RULES_VERSION } from '../../config/entryFlowConfig'
import { useEntryFlow } from '../../context/useEntryFlow'
import { isEntryAcceptanceConfigured } from '../../services/entryService'

const evaluationCriteria = [
  ['Problem relevance', 10],
  ['Agent architecture & design', 15],
  ['Tool integration & action', 15],
  ['Testing, reliability & responsible AI', 10],
  ['Innovation & originality', 15],
  ['Reasoning & decision-making', 15],
  ['Working prototype & demo', 15],
  ['Presentation', 5],
]

function RulesCard({ title, children }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-7">
      <h3 className="text-lg font-semibold text-[#150A35]">{title}</h3>
      <div className="mt-3 space-y-2 text-sm leading-6 text-slate-700">{children}</div>
    </section>
  )
}

function BrochureRulesPage() {
  const navigate = useNavigate()
  const { session, acceptance, acceptDocuments } = useEntryFlow()
  const acceptanceCanBeStored = session?.mode !== 'demo' && isEntryAcceptanceConfigured()
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  if (!session) {
    return <Navigate to="/" replace />
  }
  if (acceptance) {
    return <Navigate to="/participant/dashboard" replace />
  }

  const handleContinue = async () => {
    setBusy(true)
    setError('')
    try {
      await acceptDocuments()
      navigate('/participant/dashboard', { replace: true })
    } catch (acceptanceError) {
      setError(acceptanceError.message || 'Could not record your acceptance.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="min-h-screen bg-[#F4F7FC] text-[#150A35]">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
          <Link to="/" className="inline-flex items-center gap-3" aria-label="Back to sign in">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#150A35] text-violet-300">
              <ShieldCheck size={20} aria-hidden="true" />
            </span>
            <span className="text-sm font-bold tracking-wide text-[#150A35]">SA-ZVERSE-AI</span>
          </Link>
          <span className="hidden text-sm text-slate-500 sm:inline">
            Signed in as {session.user.username} · {session.user.role}
          </span>
        </div>
      </header>

      <div className="mx-auto max-w-5xl space-y-8 px-4 py-7 sm:px-6 sm:py-10 lg:px-8">
        <section aria-labelledby="brochure-heading" className="space-y-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.18em] text-[#7C4DFF]">
              Step 2 · Review event documents
            </p>
            <h1 id="brochure-heading" className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">
              Official Brochure
            </h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600">
              Review the supplied SA-ZVERSE-AI brochure first. The official rules below follow its stated eligibility, development, submission, responsible-development and evaluation details.
            </p>
          </div>

          <figure className="overflow-hidden rounded-2xl border border-slate-200 bg-white p-2 shadow-sm sm:p-4">
            <img
              src="/images/sazverse-ai-brochure.jpeg"
              alt="Supplied SA-ZVERSE-AI brochure showing the challenge, eligibility, domains, development framework, submissions, rules and evaluation criteria"
              className="mx-auto block h-auto w-full max-w-[768px]"
              width="768"
              height="1024"
            />
            <figcaption className="flex flex-col items-start justify-between gap-3 px-2 pb-2 pt-4 text-xs text-slate-500 sm:flex-row sm:items-center">
              <span>Supplied SA-ZVERSE-AI brochure image</span>
              <a
                href="/images/sazverse-ai-brochure.jpeg"
                download="SA-ZVERSE-AI-Brochure.jpeg"
                className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 font-semibold text-[#6838E8] transition hover:bg-blue-50"
              >
                <Download size={15} aria-hidden="true" />
                Download brochure image
              </a>
            </figcaption>
          </figure>
        </section>

        <section aria-labelledby="rules-heading" className="space-y-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.18em] text-[#A577FF]">
              Official event information
            </p>
            <h2 id="rules-heading" className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">
              Rules &amp; Regulations
            </h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              The following terms are transcribed from the supplied brochure. Organizer decisions are final and binding.
            </p>
          </div>

          <div className="space-y-4">
            <RulesCard title="Eligibility & team formation">
              <ul className="list-disc space-y-1.5 pl-5">
                <li>Open to all currently enrolled college students.</li>
                <li>Open to students across all departments and academic years.</li>
                <li>Interdisciplinary teams are encouraged.</li>
                <li>Teams must consist of 1 to 2 members.</li>
                <li>Register with project title, problem statement, and member details.</li>
              </ul>
            </RulesCard>

            <RulesCard title="Originality & demonstration">
              <ul className="list-disc space-y-1.5 pl-5">
                <li>Submissions must be original work developed for this challenge.</li>
                <li>Plagiarism or uncredited code will lead to disqualification.</li>
                <li>The agent must be functional and demonstrable during evaluation.</li>
              </ul>
            </RulesCard>

            <RulesCard title="Technical expectations">
              <ul className="list-disc space-y-1.5 pl-5">
                <li>Define real-world problem &amp; measurable objective.</li>
                <li>Design appropriate AI agent architecture.</li>
                <li>Demonstrate reasoning, planning, and decision-making.</li>
                <li>Integrate at least one API, database, or external system.</li>
                <li>Demonstrate meaningful action &amp; test edge cases.</li>
              </ul>
            </RulesCard>

            <RulesCard title="Challenge domains & use case">
              <p>Choose a domain, then narrow to one specific user need with an expected benefit.</p>
              <p>
                Narrow your domain benefit to one specific need. Explain the expected benefit and how you will measure success.
              </p>
              <ul className="list-disc space-y-1.5 pl-5">
                <li>Healthcare &amp; Life Sciences</li>
                <li>Education &amp; Future Learning</li>
                <li>Agriculture &amp; Food Technology</li>
                <li>Smart Campus &amp; Smart Cities</li>
                <li>Industry, Manufacturing &amp; Robotics</li>
                <li>Finance, Business &amp; Entrepreneurship</li>
                <li>Cybersecurity &amp; Digital Safety</li>
                <li>Environment, Climate &amp; Sustainability</li>
                <li>Transportation, Mobility &amp; Logistics</li>
                <li>Social Impact, Accessibility &amp; Inclusion</li>
                <li>Research, Science &amp; Innovation</li>
                <li>Open Innovation (Real-world Problems)</li>
              </ul>
            </RulesCard>

            <RulesCard title="Start with a real problem">
              <p>
                Choose a problem that matters to people, institutions, industry, or society. Define what is expected, the user needs, and how you plan to tackle the situation.
              </p>
            </RulesCard>

            <RulesCard title="Development levels">
              <div>
                <h4 className="font-semibold text-[#150A35]">Level 1 · Prototype video presentation</h4>
                <p className="mt-1">
                  Participants must submit a 3-5 minute prototype demonstration. Projects will be evaluated based on the prototype video presentation. Only shortlisted participants will advance to Level 2.
                </p>
              </div>
              <div>
                <h4 className="font-semibold text-[#150A35]">Level 2 · Live presentation</h4>
                <p className="mt-1">
                  Shortlisted participants from Level 1 must present their projects before the judges. They must demonstrate their working prototype and explain their project. (Only for participants selected from Level 1.)
                </p>
              </div>
            </RulesCard>

            <RulesCard title="Mandatory submissions">
              <ul className="list-disc space-y-1.5 pl-5">
                <li>Title, domain &amp; problem statement.</li>
                <li>Solution &amp; agent architecture diagram.</li>
                <li>Tech stack, models, datasets &amp; tools.</li>
                <li>Working prototype &amp; source code.</li>
                <li>Test cases, results &amp; performance.</li>
                <li>3-5 min demo video &amp; project documentation.</li>
              </ul>
            </RulesCard>

            <RulesCard title="Responsible development">
              <ul className="list-disc space-y-1.5 pl-5">
                <li>Use authorized and legal datasets.</li>
                <li>Adhere to ethical, safe, and transparent AI practices.</li>
                <li>Ensure proper citations and intellectual property compliance.</li>
                <li>Decisions of organizers will be final and binding.</li>
              </ul>
            </RulesCard>

            <RulesCard title="Evaluation criteria · 100 marks">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[420px] border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                      <th scope="col" className="py-2 pr-4 font-semibold">Criterion</th>
                      <th scope="col" className="py-2 text-right font-semibold">Marks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evaluationCriteria.map(([criterion, marks]) => (
                      <tr key={criterion} className="border-b border-slate-100 last:border-0">
                        <th scope="row" className="py-2.5 pr-4 font-medium text-slate-700">{criterion}</th>
                        <td className="py-2.5 text-right tabular-nums text-slate-700">{marks}</td>
                      </tr>
                    ))}
                    <tr className="font-bold text-[#150A35]">
                      <th scope="row" className="pt-3 pr-4">Total</th>
                      <td className="pt-3 text-right tabular-nums">100</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </RulesCard>
          </div>
        </section>

        <section aria-labelledby="acceptance-heading" className="rounded-2xl border border-[#DDD1FF] bg-white p-5 shadow-sm sm:p-7">
          <div className="flex items-center gap-2 text-[#7C4DFF]">
            <FileCheck2 size={19} aria-hidden="true" />
            <h2 id="acceptance-heading" className="text-lg font-bold text-[#150A35]">
              Mandatory acceptance
            </h2>
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-600">
            {session.mode === 'demo'
              ? 'This local demo acknowledgement is kept only in the current browser session and is not securely stored.'
              : 'Acceptance is not saved to a server until the FastAPI acceptance endpoint is configured.'}
          </p>
          {!acceptanceCanBeStored && (
            <p className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-3 text-sm leading-6 text-amber-900" role="status">
              {session.mode === 'demo'
                ? 'Development-only participant authentication does not use the FastAPI acceptance service. Continuing records acknowledgement only in this in-memory session.'
                : 'Backend integration is pending. Continuing will record your acknowledgement only in this browser session; it is not a secure or server-persisted acceptance.'}
            </p>
          )}
          <label className="mt-5 flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm leading-6 text-slate-800">
            <input
              type="checkbox"
              checked={checked}
              onChange={(event) => setChecked(event.target.checked)}
              className="mt-1 h-4 w-4 shrink-0 accent-[#7C4DFF] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#7C4DFF]"
            />
            <span>
              I have read and understood the official SA-ZVERSE-AI brochure, Rules &amp; Regulations and Terms &amp; Conditions, and I agree to follow them.
            </span>
          </label>

          {error && (
            <p className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-800" role="alert">
              {error}
            </p>
          )}

          <div className="mt-5 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-slate-500">
              Document versions: brochure {BROCHURE_VERSION} · rules {RULES_VERSION}
            </p>
            <button
              type="button"
              onClick={handleContinue}
              disabled={!checked || busy}
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[#7C4DFF] px-5 py-2.5 text-sm font-bold text-white transition hover:bg-[#6838E8] disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
            >
              {busy ? 'Recording acceptance…' : 'Continue to Website'}
              <ArrowRight size={16} aria-hidden="true" />
            </button>
          </div>
        </section>
      </div>
    </main>
  )
}

export default BrochureRulesPage
