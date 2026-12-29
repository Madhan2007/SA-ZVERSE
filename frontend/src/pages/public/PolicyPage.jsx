import { ArrowLeft, ArrowUpRight } from 'lucide-react'
import PolicyLinks from '../../components/PolicyLinks'

const privacy = [
  ['Registration and evaluation', 'SA-ZVERSE-AI uses your name, email, college and team details to manage your account and registration. Project descriptions, links, documentation, videos and evaluation records help organizers assign projects, review entries and determine results. The portal also records acceptance of event rules.'],
  ['Google Drive access', 'Participants provide a sharing link. You do not need to authorize access to your entire Drive to submit a video. The organizer connects a Google account using the SA-ZVERSE-AI Drive Integration. Google’s full Drive permission allows the integration to view, edit, create and delete files accessible to that account.'],
  ['What happens to a video', 'The server checks file details such as name, type and size, copies the demo into the organizer’s Drive folder and supports playback for review. The portal stores the source link, copy identifiers and status. Removing access to the original does not remove a copy already made. Anyone with a public sharing link may be able to view the original outside the portal. Share only the requested material.'],
  ['Storage and access', 'The portal uses Supabase for account and application data, Google Drive for organizer video copies and Vercel for hosting. These services process information to run the event. Organizers and assigned evaluators can review submissions. The backend uses role checks for protected review routes and keeps the organizer’s Google credentials on the server.'],
  ['Retention and deletion', 'Registration and submission records can remain in the database after judging. Video copies remain in the organizer’s Drive until removed. There is no fixed automatic deletion date stated here. To ask about retention, correct a record or request deletion, contact the organizer below with your team name and registered email. Identify any video copy you want removed. Never send a password or access token.'],
  ['Managing Google access', 'The organizer can revoke the integration through Google Account connections. Revoking access stops future authorized Drive operations but does not erase stored records or existing copies. Participants can manage sharing on their original file in Google Drive.'],
]
const terms = [
  ['Who can participate', 'Currently enrolled college students from all departments and academic years may enter alone or in a team of two. Interdisciplinary teams are welcome. Register with your member details, project title and problem statement.'],
  ['Original work and ownership', 'Submit original work developed for this challenge. Credit third-party code, models, datasets and other materials, and respect their licenses and intellectual property rights. Plagiarism or uncredited code leads to disqualification. These rules do not specify a transfer of project ownership.'],
  ['What to submit', 'Include your project title, domain, problem statement, solution and agent architecture diagram. Describe your technology stack, models, datasets and tools. Provide a working prototype, source code, test cases, results, performance data, documentation and a 3–5 minute demo video.'],
  ['Video review', 'Share a demo that organizers can open and copy. The portal uses the submitted link to copy the video into the organizer’s Google Drive for review by event staff and evaluators. Check access before submitting and remove passwords, API keys and private information from your demo.'],
  ['Responsible development', 'Use authorized datasets and follow safe, ethical and transparent AI practices. Show how the agent reasons, plans and acts. Integrate at least one API, database or external system, and test edge cases against a measurable objective.'],
  ['Judging and shortlisting', 'Judges first assess the video presentation. Shortlisted teams must present and demonstrate a working prototype live. The event brochure describes the 100-point scoring criteria. The organizers’ decisions are final and binding under the event rules.'],
]
export default function PolicyPage({ isPrivacy = false }) {
  const title = isPrivacy ? 'Privacy Policy' : 'Terms of Service'
  const sections = isPrivacy ? privacy : terms
  return (
    <div className="min-h-screen bg-[#f6f5fb] text-[#150a35]">
      <title>{title + ' | SA-ZVERSE-AI'}</title>
      <header className="bg-[#150a35] text-white">
        <div className="mx-auto max-w-5xl px-5 py-7 sm:px-10">
          <div className="flex items-center justify-between text-sm">
            <a href="/" className="font-bold tracking-widest">SA-ZVERSE<span className="text-violet-300">-AI</span></a>
            <a className="flex items-center gap-2" href="/"><ArrowLeft size={16}/>Back to home</a>
          </div>
          <p className="mt-12 text-sm text-violet-200">AI Agent Hackathon · 29 December 2026</p>
          <h1 className="mt-3 text-4xl font-bold tracking-tight sm:text-5xl">{title}</h1>
          <p className="my-5 max-w-xl leading-7 text-slate-200">{isPrivacy ? 'How we handle registration details, project files and Google Drive videos, and how to request changes.' : 'The participation and submission rules from the SA-ZVERSE-AI event brochure.'}</p>
        </div>
      </header>
      <main className="mx-auto grid max-w-5xl gap-8 px-5 py-10 sm:px-10 md:grid-cols-[14rem_1fr]">
        <nav aria-label="On this page" className="space-y-3 self-start text-sm md:sticky md:top-8">
          <h2 className="font-bold">On this page</h2>
          {sections.map(([heading], i) => <a key={heading} className="block text-violet-800 hover:underline" href={'#section-' + i}>{heading}</a>)}
          <a className="block text-violet-800 hover:underline" href="#contact">Contact the organizer</a>
        </nav>
        <article className="min-w-0">
          {sections.map(([heading, body], i) => (
            <section key={heading} id={'section-' + i} className="mb-7 scroll-mt-6 border-b border-violet-200 pb-7">
              <h2 className="text-xl font-bold">{heading}</h2>
              <p className="mt-3 leading-7 text-slate-700">{body}</p>
            </section>
          ))}
          <section id="contact">
            <h2 className="mb-3 text-xl font-bold">Contact the organizer</h2>
            <a className="break-all text-violet-800 underline" href="mailto:keerthananagineni08@gmail.com">keerthananagineni08@gmail.com</a>
            <a className="mt-4 flex items-center gap-1 text-violet-800 underline" href={isPrivacy ? 'https://myaccount.google.com/connections' : '/images/sazverse-ai-brochure.jpeg'}>{isPrivacy ? 'Google Account connections' : 'View the event brochure'}<ArrowUpRight size={16}/></a>
          </section>
        </article>
      </main>
      <footer className="bg-[#150a35] py-7 text-white"><div className="mx-auto max-w-5xl px-5 sm:px-10"><PolicyLinks /></div></footer>
    </div>
  )
}
