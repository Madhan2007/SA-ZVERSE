import { AlertTriangle, CheckCircle2, Film, Info, Video } from 'lucide-react'

const VIDEO_REQUIREMENTS = [
  {
    title: 'File Format',
    detail: 'MP4 format only. Other video formats are not accepted.',
  },
  {
    title: 'Maximum File Size',
    detail: '100 MB or less. Videos exceeding 100 MB are not accepted.',
  },
  {
    title: 'Project Introduction',
    detail: 'Clearly explain your project title, purpose, problem statement, and proposed solution.',
  },
  {
    title: 'Prototype Demonstration',
    detail: 'Demonstrate your working prototype and explain how it functions.',
  },
  {
    title: 'Features & Functionality',
    detail: 'Show the important features and functionalities of your project.',
  },
  {
    title: 'Voice & Audio',
    detail: 'If you use voice-over, ensure that your voice is clear and audible throughout the video.',
  },
  {
    title: 'Subtitles',
    detail:
      'If your video does not contain voice-over, readable subtitles or captions explaining the demonstration are compulsory.',
  },
  {
    title: 'Presentation Quality',
    detail:
      'Ensure that the demonstration is clear, understandable, and easy for evaluators to follow.',
  },
]

const IMPORTANT_INSTRUCTIONS = [
  'You may record your demo video in your own presentation style.',
  'However, all the above requirements must be covered.',
  'Your prototype must be properly explained and practically demonstrated.',
  'Make sure the video is accessible to the evaluation team.',
]

export function MandatoryBadge({ className = '' }) {
  return (
    <span
      className={`inline-flex items-center rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-rose-700 ${className}`}
    >
      MANDATORY
    </span>
  )
}

function DemoVideoGuidelines({ driveShareEmail = '', showDriveHelp = true }) {
  return (
    <div className="space-y-4">
      <section
        aria-labelledby="mandatory-demo-guidelines-heading"
        className="rounded-2xl border border-[#E5DCFF] bg-gradient-to-br from-[#F8FAFF] to-white p-4 shadow-sm sm:p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E0E7FF] pb-3">
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#F5F7FC] text-[#6838E8]">
              <Film size={16} aria-hidden="true" />
            </span>
            <div>
              <h3
                id="mandatory-demo-guidelines-heading"
                className="text-sm font-bold text-[#150A35]"
              >
                Mandatory Demo Video Guidelines
              </h3>
              <p className="text-[11px] text-slate-600">
                Video Submission Requirements — review before recording and uploading.
              </p>
            </div>
          </div>
          <MandatoryBadge />
        </div>

        <ol className="mt-3.5 grid gap-2 sm:grid-cols-2">
          {VIDEO_REQUIREMENTS.map((req, index) => (
            <li
              key={req.title}
              className="flex items-start gap-2.5 rounded-xl border border-[#E2E8F0] bg-white px-3 py-2.5 text-xs leading-5 text-slate-700"
            >
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#F5F7FC] text-[10px] font-bold text-[#6838E8]">
                {index + 1}
              </span>
              <div className="min-w-0">
                <span className="font-semibold text-[#150A35]">{req.title}:</span> {req.detail}
              </div>
            </li>
          ))}
        </ol>

        <div className="mt-3.5 grid gap-3 lg:grid-cols-2">
          <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-3.5 py-3">
            <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
              <AlertTriangle size={14} className="shrink-0 text-amber-700" aria-hidden="true" />
              Important Instructions
            </div>
            <ul className="mt-1.5 space-y-1 text-xs leading-5 text-amber-950">
              {IMPORTANT_INSTRUCTIONS.map((item) => (
                <li key={item} className="flex items-start gap-2">
                  <CheckCircle2
                    size={13}
                    className="mt-1 shrink-0 text-amber-700"
                    aria-hidden="true"
                  />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>

          {showDriveHelp && (
            <div className="rounded-xl border border-[#DDD1FF] bg-[#F5F7FC]/70 px-3.5 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-bold text-[#6838E8]">
                  <Info size={14} className="shrink-0" aria-hidden="true" />
                  Google Drive Upload &amp; Sharing
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center rounded-full border border-[#DDD1FF] bg-white px-2 py-0.5 text-[10px] font-semibold text-[#6838E8]">
                    Max 100 MB · MP4
                  </span>
                  <span className="inline-flex items-center rounded-full border border-[#DDD1FF] bg-white px-2 py-0.5 text-[10px] font-semibold text-[#6838E8]">
                    Anyone with the link
                  </span>
                </div>
              </div>
              <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-xs leading-5 text-slate-700">
                <li>
                  Convert your video into <strong>MP4 format</strong> and ensure the file size is{' '}
                  <strong>less than 100 MB</strong>.
                </li>
                <li>Open Google Drive and upload your MP4 video.</li>
                <li>
                  Once uploaded, right-click the video and select <strong>Share</strong>.
                </li>
                <li>
                  Under <strong>General access</strong>, change the setting from{' '}
                  <strong>Restricted</strong> to <strong>Anyone with the link</strong>.
                </li>
                <li>
                  Make sure the access permission is set to <strong>Viewer</strong>.
                </li>
                <li>
                  Click <strong>Copy link</strong> and paste the link into the submission form.
                </li>
              </ol>
              <div className="mt-2.5 rounded-lg border border-amber-200 bg-amber-50/90 px-3 py-2 text-[11px] leading-5 text-amber-950">
                <strong>Important:</strong> Your Google Drive link MUST be set to{' '}
                <strong>Anyone with the link</strong>. The evaluation team should be able to access
                and view your video without requesting permission. Submit a direct video file link,
                not a Google Drive folder link.
              </div>
            </div>
          )}
        </div>
      </section>

      <section
        aria-labelledby="example-demo-video-heading"
        className="rounded-2xl border border-[#E5DCFF] bg-gradient-to-br from-[#F8FAFF] to-white p-4 shadow-sm sm:p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3
              id="example-demo-video-heading"
              className="flex items-center gap-2 text-sm font-bold text-[#150A35]"
            >
              <Video size={16} className="text-[#7C4DFF]" aria-hidden="true" />
              Example Demo Video
            </h3>
            <p className="mt-1 text-xs leading-5 text-slate-600">
              Official SA-ZVERSE-AI reference demo video. Do not upload or submit this file — you
              must record and submit your own project demo video below.
            </p>
          </div>
          <span className="inline-flex items-center rounded-full border border-[#DDD1FF] bg-[#F5F7FC] px-2.5 py-1 text-[11px] font-semibold text-[#6838E8]">
            Reference Only
          </span>
        </div>

        <div className="mt-3 overflow-hidden rounded-xl border border-[#E5DCFF] bg-slate-950 shadow-sm">
          <video
            controls
            playsInline
            preload="metadata"
            aria-label="Official SA-ZVERSE-AI example demo video"
            className="aspect-video w-full bg-slate-950 object-contain"
          >
            <source
              src={`${import.meta.env.BASE_URL}videos/example-demo-video.mp4`}
              type="video/mp4"
            />
            Your browser does not support embedded MP4 video playback.
          </video>
        </div>
      </section>
    </div>
  )
}

export default DemoVideoGuidelines
