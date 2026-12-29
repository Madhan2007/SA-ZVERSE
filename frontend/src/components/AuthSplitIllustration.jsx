function AuthSplitIllustration({ subtitle = 'Verified Portal Access' }) {
  return (
    <div className="relative flex h-full min-h-[380px] w-full items-center justify-center overflow-hidden rounded-[22px] bg-gradient-to-br from-[#8D6BFF] via-[#7C4DFF] to-[#150A35] p-8">
      <svg
        viewBox="0 0 520 560"
        className="h-full max-h-[500px] w-full max-w-[460px] select-none drop-shadow-[0_24px_48px_rgba(21,10,53,0.35)]"
        role="img"
        aria-label="Secure biometric and portal verification illustration"
      >
        <defs>
          <linearGradient id="phoneScreenGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#A577FF" />
            <stop offset="55%" stopColor="#7C4DFF" />
            <stop offset="100%" stopColor="#3B1D8E" />
          </linearGradient>
          <linearGradient id="cloudGrad" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.96" />
            <stop offset="100%" stopColor="#EDE8FF" stopOpacity="0.9" />
          </linearGradient>
          <linearGradient id="padlockGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#F5F7FC" />
            <stop offset="100%" stopColor="#DCD2FF" />
          </linearGradient>
        </defs>

        {/* Soft decorative clouds */}
        <path
          d="M52 108c0-18 15-32 34-32 7 0 14 2 19 6 6-16 22-27 40-27 24 0 43 19 43 43 0 2 0 4-.3 6 12 4 21 15 21 28 0 16-14 29-31 29H82c-17 0-30-13-30-30z"
          fill="url(#cloudGrad)"
          opacity="0.92"
        />
        <path
          d="M362 96c0-15 12-27 28-27 6 0 11 2 16 5 5-13 18-22 33-22 20 0 36 16 36 35 11 3 19 13 19 25 0 14-12 25-26 25h-80c-14 0-26-11-26-26z"
          fill="url(#cloudGrad)"
          opacity="0.92"
        />
        <path
          d="M270 492c0-14 12-25 27-25 5 0 11 2 15 5 5-12 17-20 31-20 19 0 34 15 34 33 10 3 18 12 18 23 0 13-11 23-24 23h-77c-13 0-24-10-24-24z"
          fill="url(#cloudGrad)"
          opacity="0.94"
        />
        <path
          d="M44 438c0-11 9-20 21-20 4 0 8 1 12 4 4-10 14-16 25-16 15 0 27 12 27 26 8 2 14 9 14 18 0 10-9 18-19 18H63c-10 0-19-8-19-18z"
          fill="url(#cloudGrad)"
          opacity="0.88"
        />

        {/* Subtle geometric orbits */}
        <circle cx="260" cy="275" r="195" fill="none" stroke="#F5F7FC" strokeOpacity="0.12" strokeWidth="1.5" strokeDasharray="6 8" />
        <circle cx="260" cy="275" r="150" fill="none" stroke="#F5F7FC" strokeOpacity="0.1" strokeWidth="1" />

        {/* Smartphone body */}
        <g transform="translate(182 108) rotate(8)">
          <rect x="0" y="0" width="196" height="332" rx="28" fill="#150A35" />
          <rect x="9" y="10" width="178" height="312" rx="21" fill="url(#phoneScreenGrad)" />
          <rect x="74" y="18" width="48" height="6" rx="3" fill="#150A35" opacity="0.6" />
          <circle cx="30" cy="40" r="6" fill="none" stroke="#F5F7FC" strokeOpacity="0.7" strokeWidth="2" />
          <line x1="154" y1="36" x2="170" y2="36" stroke="#F5F7FC" strokeOpacity="0.7" strokeWidth="2.5" strokeLinecap="round" />
          <line x1="154" y1="43" x2="170" y2="43" stroke="#F5F7FC" strokeOpacity="0.7" strokeWidth="2.5" strokeLinecap="round" />

          <path d="M58 106V92h14M124 92h14v14M58 170v14h14M124 184h14v-14" fill="none" stroke="#F5F7FC" strokeOpacity="0.85" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />

          <circle cx="98" cy="138" r="34" fill="#F5F7FC" fillOpacity="0.12" />
          <path d="M77 142c0-12 9-22 21-22s21 10 21 22" fill="none" stroke="#F5F7FC" strokeWidth="2.5" strokeLinecap="round" />
          <path d="M84 146c0-9 6-16 14-16s14 7 14 16v8" fill="none" stroke="#F5F7FC" strokeWidth="2.5" strokeLinecap="round" />
          <path d="M91 148c0-5 3-9 7-9s7 4 7 9v12" fill="none" stroke="#F5F7FC" strokeWidth="2.5" strokeLinecap="round" />
          <path d="M98 148v16" fill="none" stroke="#F5F7FC" strokeWidth="2.5" strokeLinecap="round" />
          <path d="M72 135c3-14 14-23 26-23 13 0 24 9 27 23" fill="none" stroke="#F5F7FC" strokeOpacity="0.75" strokeWidth="2" strokeLinecap="round" />

          <rect x="46" y="216" width="104" height="6" rx="3" fill="#150A35" fillOpacity="0.28" />
          <rect x="46" y="216" width="68" height="6" rx="3" fill="#F5F7FC" />

          <text x="98" y="252" textAnchor="middle" fill="#F5F7FC" fontSize="10" fontWeight="600" opacity="0.9">
            SA-ZVERSE-AI
          </text>
          <text x="98" y="267" textAnchor="middle" fill="#E6E0F8" fontSize="8.5" opacity="0.8">
            {subtitle}
          </text>
        </g>

        {/* Floating checkmark speech bubble */}
        <g transform="translate(88 148)">
          <path
            d="M0 44c0-24 20-44 44-44h10c24 0 44 20 44 44s-20 44-44 44H36l-18 16 4-20C9 76 0 61 0 44z"
            fill="#F5F7FC"
          />
          <path
            d="M34 45l11 11 22-24"
            fill="none"
            stroke="#7C4DFF"
            strokeWidth="7"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </g>

        {/* Floating padlock */}
        <g transform="translate(384 268) rotate(-8)">
          <path
            d="M22 32V20c0-13 10-22 22-22s22 9 22 22v12"
            fill="none"
            stroke="#F5F7FC"
            strokeWidth="9"
            strokeLinecap="round"
          />
          <rect x="8" y="30" width="72" height="58" rx="14" fill="#150A35" opacity="0.3" transform="translate(6,6)" />
          <rect x="8" y="30" width="72" height="58" rx="14" fill="url(#padlockGrad)" />
          <circle cx="44" cy="54" r="7" fill="#7C4DFF" />
          <rect x="40.5" y="58" width="7" height="14" rx="3.5" fill="#7C4DFF" />
        </g>

        {/* Stylized person interacting with portal */}
        <g transform="translate(90 232)">
          <ellipse cx="90" cy="214" rx="52" ry="10" fill="#150A35" opacity="0.25" />
          <path d="M98 118l32 58-16 10-34-54z" fill="#150A35" />
          <path d="M72 118l-16 74 18 4 22-72z" fill="#F5F7FC" />
          <path d="M52 190l22 5c4 1 6 5 4 9l-2 4H46c-4 0-6-4-4-8z" fill="#150A35" />
          <path d="M114 182l20-11c4-2 8 0 10 4l2 5-28 15c-4 2-8 0-10-4z" fill="#150A35" />
          <path d="M62 56c0-10 8-18 18-18h18c10 0 18 8 18 18l8 64H54z" fill="#FBBF24" />
          <path d="M104 52l42 18-6 14-44-16z" fill="#FBBF24" />
          <circle cx="146" cy="76" r="7" fill="#FDBA74" />
          <path d="M50 74l-14 48 26 8 12-46z" fill="#150A35" />
          <circle cx="86" cy="22" r="15" fill="#FDBA74" />
          <path d="M72 20c0-10 8-16 17-16 9 0 15 6 15 14-6-3-14-3-21 1-4 2-8 5-11 1z" fill="#150A35" />
        </g>
      </svg>
    </div>
  )
}

export default AuthSplitIllustration
