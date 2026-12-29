import { useState } from 'react'
import { directDemoLink } from '../utils/driveUrl.js'

export default function DriveDemo({ url, participant = false }) {
  const [attempt, setAttempt] = useState(0)
  const link = directDemoLink({ sourceVideoUrl: url })
  if (!link) return null
  return (
    <section aria-label="Demo video" className="my-3 w-full min-w-0 space-y-3 rounded-xl bg-[#100a24] p-3 text-sm text-white">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <strong>{participant ? 'Check your video' : 'Demo video'}</strong>
        <a href={link} target="_blank" rel="noopener noreferrer" className="text-violet-200 underline underline-offset-4">Open in Google Drive ↗</a>
      </div>
      <iframe key={link + ':' + attempt} allow="autoplay; fullscreen; picture-in-picture" title="Google Drive demo video" allowFullScreen
        src={link.replace('/view', '/preview')} referrerPolicy="no-referrer"
        className="aspect-video w-full rounded-lg border-0 bg-black" />
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span role="status">{attempt ? 'Player reloaded. Press Play or open in Drive.' : 'Having trouble playing the video?'}</span>
        <button type="button" onClick={() => setAttempt(n => n + 1)}
          className="rounded-lg border border-violet-300 px-3 py-2 font-semibold text-white hover:bg-violet-900">
          Reload player
        </button>
      </div>
      <p className="text-xs leading-5 text-slate-200">
        {participant
          ? 'Test the link in a private window while signed out. Set sharing to Anyone with the link → Viewer. Keep the video available and unchanged until results are announced.'
          : 'If playback is blocked, open the video in Google Drive. If access is denied, contact the organizer.'}
      </p>
    </section>
  )
}
