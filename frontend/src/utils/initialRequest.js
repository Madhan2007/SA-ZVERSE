// A discarded StrictMode mount must not start duplicate API requests.
export function initialRequest(start) {
  let active = true
  queueMicrotask(() => {
    if (active) start()
  })
  return () => { active = false }
}
