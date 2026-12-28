import { ArrowUpRight, Orbit, Sparkles, Waypoints } from 'lucide-react'

const pillars = [
  {
    icon: Sparkles,
    title: 'Imagine',
    copy: 'Explore ideas that open new possibilities for people and technology.',
  },
  {
    icon: Waypoints,
    title: 'Connect',
    copy: 'Meet curious minds and build new perspectives together.',
  },
  {
    icon: Orbit,
    title: 'Create',
    copy: 'Turn emerging AI concepts into thoughtful, human-centered work.',
  },
]

function AboutSection() {
  return (
    <section id="about" className="relative overflow-hidden bg-[#150A35] px-5 py-24 sm:px-8 sm:py-32 lg:px-12">
      <div className="relative mx-auto max-w-7xl">
        <div className="grid gap-12 lg:grid-cols-[0.8fr_1.2fr] lg:gap-20">
          <div>
            <p className="mb-5 inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.22em] text-violet-300">
              <span className="h-px w-7 bg-violet-300" />
              Beyond the interface
            </p>
            <h2 className="max-w-lg text-4xl font-semibold leading-tight tracking-[-0.045em] text-white sm:text-5xl">
              A universe built for the
              <span className="text-violet-200"> curious.</span>
            </h2>
          </div>
          <div className="max-w-2xl">
            <p className="text-lg leading-8 text-slate-300">
              SA-ZVERSE-AI is an emerging event platform for ideas at the
              intersection of artificial intelligence and human creativity.
              Discover the vision, meet the community, and imagine what
              thoughtful technology can make possible.
            </p>
            <p className="mt-5 text-sm leading-7 text-slate-400">
              Official event details, program information, and organizer
              information will be added here when confirmed.
            </p>
          </div>
        </div>

        <div className="mt-16 grid gap-4 md:grid-cols-3">
          {pillars.map(({ icon: Icon, title, copy }, index) => (
            <article
              key={title}
              className="group rounded-2xl border border-white/[0.08] bg-white/[0.025] p-6 transition duration-300 hover:-translate-y-1 hover:border-violet-200/25 sm:p-7"
            >
              <div className="mb-8 flex items-center justify-between">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl border border-violet-100/15 bg-violet-300/[0.07] text-violet-200">
                  <Icon size={20} strokeWidth={1.7} aria-hidden="true" />
                </span>
                <span className="text-xs font-medium tracking-[0.16em] text-slate-600">
                  0{index + 1}
                </span>
              </div>
              <h3 className="text-xl font-semibold text-white">{title}</h3>
              <p className="mt-3 text-sm leading-6 text-slate-400">{copy}</p>
            </article>
          ))}
        </div>

        <div
          id="guidelines"
          className="mt-8 flex flex-col gap-5 rounded-2xl border border-violet-300/15 bg-white/[0.025] p-6 sm:flex-row sm:items-center sm:justify-between sm:px-8 sm:py-7"
        >
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-violet-200">
              Participant guidelines
            </p>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-300">
              Guidelines and participation details will be shared here once
              they are confirmed by the event organizers.
            </p>
          </div>
          <a
            href="#contact"
            className="inline-flex shrink-0 items-center gap-2 text-sm font-semibold text-violet-200 transition hover:text-white"
          >
            Get in touch <ArrowUpRight size={16} aria-hidden="true" />
          </a>
        </div>
      </div>
    </section>
  )
}

export default AboutSection
