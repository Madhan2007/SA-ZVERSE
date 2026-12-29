function SummaryItem({ label, value }) {
  return (
    <div className="min-w-0 py-3">
      <dt className="text-xs font-semibold uppercase tracking-wide text-[#6B7280]">{label}</dt>
      <dd className="mt-1.5 break-words text-sm font-medium text-[#312E81]">
        {value || <span className="font-normal text-slate-400">Not provided</span>}
      </dd>
    </div>
  )
}

function SummarySection({ title, children }) {
  return (
    <section className="rounded-2xl border border-[#E0F7FA] bg-gradient-to-br from-white to-[#F8FAFF] p-4 shadow-sm sm:p-5">
      <h3 className="border-b border-[#E0F7FA] pb-3 text-sm font-bold text-[#312E81]">{title}</h3>
      <dl className="mt-1 grid gap-x-6 divide-y divide-[#E0F7FA] sm:grid-cols-2 sm:divide-y-0">{children}</dl>
    </section>
  )
}

function ReviewSummary({ teamDetails, projectDetails, domainLabel, teamId }) {
  const memberCount = teamDetails.members?.length || 0

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-[#D6C2FF] bg-gradient-to-r from-[#F5F3FF] to-[#E0F7FA] px-4 py-4">
        <p className="text-xs font-bold uppercase tracking-[0.12em] text-[#5B21B6]">Team ID</p>
        <p className="mt-1 text-sm font-semibold text-[#312E81]">
          {teamId || 'Assigned automatically upon submission'}
        </p>
      </div>

      <SummarySection title="Team details">
        <SummaryItem label="Team name" value={teamDetails.teamName} />
        <SummaryItem label="Team size" value={teamDetails.teamSize} />
        <SummaryItem label="College" value={teamDetails.collegeName} />
        <SummaryItem label="Department" value={teamDetails.department} />
        <SummaryItem label="Team leader" value={teamDetails.leaderName} />
        <SummaryItem label="Leader email" value={teamDetails.leaderEmail} />
        <SummaryItem label="Leader phone" value={teamDetails.leaderPhone} />
        <SummaryItem label="Additional members" value={String(memberCount)} />
        {teamDetails.members?.map((member, index) => (
          <SummaryItem
            key={`member-${index}`}
            label={`Member ${index + 1}`}
            value={`${member.name} · ${member.email} · ${member.phone}`}
          />
        ))}
      </SummarySection>

      <SummarySection title="Project details">
        <SummaryItem label="Project title" value={projectDetails.projectTitle} />
        <SummaryItem label="Domain" value={domainLabel || projectDetails.domain} />
        <SummaryItem label="Problem statement" value={projectDetails.problemStatement} />
        <SummaryItem label="Project objectives" value={projectDetails.objectives} />
        <SummaryItem label="Technologies and tools" value={projectDetails.technologies} />
        <SummaryItem label="GitHub repository" value={projectDetails.githubUrl} />
        <SummaryItem label="Application website URL" value={projectDetails.websiteUrl} />
        <SummaryItem label="Google Drive demo video URL" value={projectDetails.demoVideoUrl} />
        <SummaryItem
          label="AI architecture image"
          value={projectDetails.architectureImage?.name}
        />
        <SummaryItem
          label="Application documentation (DOCX)"
          value={projectDetails.documentation?.name}
        />
        <SummaryItem
          label="Supporting files"
          value={projectDetails.supportingFiles?.map((file) => file.name).join(', ')}
        />
      </SummarySection>
    </div>
  )
}

export default ReviewSummary
