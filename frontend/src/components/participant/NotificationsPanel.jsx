import { BellRing, Megaphone } from 'lucide-react'

function formatDate(value) {
  if (!value) return ''

  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value

  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

function NotificationsPanel({ notifications, isAvailable, isLoading }) {
  if (isLoading) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-[#D6C2FF] bg-[#F5F2FF] px-4 py-6 text-sm text-[#2B1768]">
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#D6C2FF] border-t-[#7C4DFF]" />
        Loading notifications…
      </div>
    )
  }

  if (notifications.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-[#DDD1FF] bg-gradient-to-br from-[#F5F7FC] to-[#F5F2FF] px-5 py-8 text-center">
        <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-[#E5DCFF] bg-white text-[#7C4DFF] shadow-sm">
          <BellRing size={19} aria-hidden="true" />
        </span>
        <p className="mt-3 text-sm font-semibold text-[#150A35]">
          {isAvailable ? 'No notifications yet' : 'Notifications are not available'}
        </p>
        <p className="mx-auto mt-1 max-w-md text-xs leading-5 text-slate-500">
          {isAvailable
            ? 'Event announcements and account updates will appear here.'
            : 'Notifications will appear here once loaded.'}
        </p>
      </div>
    )
  }

  return (
    <ul className="divide-y divide-[#E5DCFF]">
      {notifications.map((notification) => (
        <li key={notification.id} className="flex gap-3 rounded-xl px-3 py-4 transition-colors hover:bg-[#F5F2FF] first:pt-0 last:pb-0 sm:gap-4 sm:px-4">
          <span className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#D6C2FF] bg-[#F5F2FF] text-[#0891B2]">
            <Megaphone size={17} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
              <p className="text-sm font-semibold text-[#150A35]">
                {notification.title || notification.category}
              </p>
              {notification.createdAt && (
                <time className="text-xs text-slate-500" dateTime={notification.createdAt}>
                  {formatDate(notification.createdAt)}
                </time>
              )}
            </div>
            <p className="mt-1 text-xs font-semibold text-[#7C4DFF]">{notification.category}</p>
            {notification.message && (
              <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-600">
                {notification.message}
              </p>
            )}
          </div>
        </li>
      ))}
    </ul>
  )
}

export default NotificationsPanel
