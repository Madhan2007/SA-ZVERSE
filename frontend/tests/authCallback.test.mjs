import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(__dirname, '..')
const authCallbackSource = fs.readFileSync(
  path.join(frontendRoot, 'src/pages/public/AuthCallbackPage.jsx'),
  'utf8',
)
const entryFlowSource = fs.readFileSync(
  path.join(frontendRoot, 'src/context/EntryFlowContext.jsx'),
  'utf8',
)

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function flushMicrotasks(ticks = 6) {
  return Array.from({ length: ticks }).reduce(
    (chain) => chain.then(() => Promise.resolve()),
    Promise.resolve(),
  )
}

/**
 * Minimal React hooks harness that simulates mount + React StrictMode
 * effect setup -> cleanup -> setup replay against the real AuthCallbackPage
 * effect code extracted from src/pages/public/AuthCallbackPage.jsx.
 */
async function createAuthCallbackHarness({
  search = '',
  hash = '',
  isConfigured = true,
  exchangeCodeForSession = async () => ({ error: null }),
  getCurrentSupabaseSession = async () => null,
  adoptRoleSession = () => {},
  navigate = () => {},
  timers = null,
}) {
  const prevWindow = globalThis.window
  const prevSetTimeout = globalThis.setTimeout
  const prevClearTimeout = globalThis.clearTimeout

  globalThis.window = {
    location: { search, hash },
  }
  if (timers) {
    globalThis.setTimeout = timers.setTimeout
    globalThis.clearTimeout = timers.clearTimeout
  }

  const refs = []
  let refIdx = 0
  const states = []
  let stateIdx = 0
  let effectFn = null
  let effectDeps = null
  let cleanup = null

  const useRef = (initial) => {
    if (refs[refIdx] === undefined) {
      refs[refIdx] = { current: initial }
    }
    return refs[refIdx++]
  }
  const useState = (initial) => {
    const idx = stateIdx++
    if (!(idx in states)) states[idx] = initial
    const setState = (val) => {
      states[idx] = typeof val === 'function' ? val(states[idx]) : val
    }
    return [states[idx], setState]
  }
  const useEffect = (fn, deps) => {
    effectFn = fn
    effectDeps = deps
  }

  // Extract the real body of AuthCallbackPage up to the JSX `return (`
  const match = authCallbackSource.match(/function AuthCallbackPage\(\)\s*\{([\s\S]*?)\n  return \(/)
  assert.ok(match, 'Could not extract AuthCallbackPage body for testing')
  const componentBody = match[1]

  const runComponent = new Function(
    'useRef',
    'useState',
    'useEffect',
    'useNavigate',
    'useEntryFlow',
    'isSupabaseClientConfigured',
    'getSupabaseClient',
    'getCurrentSupabaseSession',
    'roleLandingPath',
    componentBody,
  )

  const roleLandingPath = (role) => {
    if (role === 'admin') return '/admin'
    if (role === 'evaluator') return '/evaluator/dashboard'
    if (role === 'participant') return '/participant/dashboard'
    return '/'
  }

  const render = () => {
    refIdx = 0
    stateIdx = 0
    runComponent(
      useRef,
      useState,
      useEffect,
      () => navigate,
      () => ({ adoptRoleSession }),
      () => isConfigured,
      () => ({ auth: { exchangeCodeForSession } }),
      getCurrentSupabaseSession,
      roleLandingPath,
    )
  }

  render()

  return {
    get status() {
      return states[0]
    },
    get message() {
      return states[1]
    },
    get deps() {
      return effectDeps
    },
    mountEffect() {
      cleanup = effectFn()
    },
    cleanupEffect() {
      if (typeof cleanup === 'function') cleanup()
      cleanup = null
    },
    replayStrictMode() {
      this.mountEffect()
      this.cleanupEffect()
      this.mountEffect()
    },
    restore() {
      this.cleanupEffect()
      globalThis.window = prevWindow
      globalThis.setTimeout = prevSetTimeout
      globalThis.clearTimeout = prevClearTimeout
    },
  }
}

function createFakeTimers() {
  let nextId = 1
  const pending = new Map()
  return {
    pending,
    setTimeout(fn, delay) {
      const id = nextId++
      pending.set(id, { fn, delay })
      return id
    },
    clearTimeout(id) {
      pending.delete(id)
    },
    runAll() {
      for (const [id, entry] of [...pending.entries()]) {
        pending.delete(id)
        entry.fn()
      }
    },
  }
}

test('EntryFlowContext memoizes adoptRoleSession with useCallback', () => {
  assert.match(
    entryFlowSource,
    /const\s+adoptRoleSession\s*=\s*useCallback\s*\(/,
    'adoptRoleSession must be wrapped in useCallback',
  )
  assert.match(
    entryFlowSource,
    /writeStoredJson\(ENTRY_ACCEPTANCE_KEY,\s*initialAcceptance\)\s*\r?\n\s*\},\s*\[\]\s*\)/,
    'adoptRoleSession should only depend on stable setters (empty dependency array)',
  )
})

test('StrictMode replay with delayed getCurrentSupabaseSession resolves, adopts once, and navigates once', async () => {
  const sessionDeferred = deferred()
  const timers = createFakeTimers()
  const adopted = []
  const navigated = []
  let sessionCalls = 0

  const h = await createAuthCallbackHarness({
    hash: '#access_token=tok-123&type=signup',
    getCurrentSupabaseSession: () => {
      sessionCalls += 1
      return sessionDeferred.promise
    },
    adoptRoleSession: (...args) => adopted.push(args),
    navigate: (...args) => navigated.push(args),
    timers,
  })

  try {
    h.replayStrictMode()
    assert.equal(h.status, 'verifying')
    assert.equal(sessionCalls, 1, 'getCurrentSupabaseSession should only be called once')

    sessionDeferred.resolve({
      accessToken: 'tok-123',
      mode: 'supabase',
      user: { id: 'u1', role: 'participant', email: 'p@example.com' },
    })
    await flushMicrotasks()

    assert.equal(h.status, 'confirmed')
    assert.deepEqual(adopted, [
      [{ id: 'u1', role: 'participant', email: 'p@example.com' }, 'tok-123', 'supabase'],
    ])
    assert.equal(timers.pending.size, 1)

    timers.runAll()
    assert.deepEqual(navigated, [['/participant/dashboard', { replace: true }]])

    // Re-running effect after navigation must not adopt or navigate again.
    h.cleanupEffect()
    h.mountEffect()
    await flushMicrotasks()
    timers.runAll()
    assert.equal(adopted.length, 1)
    assert.equal(navigated.length, 1)
  } finally {
    h.restore()
  }
})

test('StrictMode replay with delayed PKCE code exchange invokes exchangeCodeForSession exactly once', async () => {
  const exchangeDeferred = deferred()
  const sessionDeferred = deferred()
  const timers = createFakeTimers()
  let exchangeCalls = 0
  const adopted = []
  const navigated = []

  const h = await createAuthCallbackHarness({
    search: '?code=pkce-abc',
    exchangeCodeForSession: (code) => {
      exchangeCalls += 1
      assert.equal(code, 'pkce-abc')
      return exchangeDeferred.promise
    },
    getCurrentSupabaseSession: () => sessionDeferred.promise,
    adoptRoleSession: (...args) => adopted.push(args),
    navigate: (...args) => navigated.push(args),
    timers,
  })

  try {
    h.replayStrictMode()
    assert.equal(h.status, 'verifying')
    assert.equal(exchangeCalls, 1, 'exchangeCodeForSession must not be duplicated under StrictMode')

    exchangeDeferred.resolve({ error: null })
    await flushMicrotasks()
    assert.equal(h.status, 'verifying')

    sessionDeferred.resolve({
      accessToken: 'tok-pkce',
      mode: 'supabase',
      user: { id: 'u2', role: 'evaluator' },
    })
    await flushMicrotasks()

    assert.equal(h.status, 'confirmed')
    assert.equal(adopted.length, 1)
    timers.runAll()
    assert.deepEqual(navigated, [['/evaluator/dashboard', { replace: true }]])
  } finally {
    h.restore()
  }
})

test('PKCE exchange error transitions to error state instead of infinite verifying', async () => {
  const exchangeDeferred = deferred()
  const h = await createAuthCallbackHarness({
    search: '?code=bad-code',
    exchangeCodeForSession: () => exchangeDeferred.promise,
  })

  try {
    h.replayStrictMode()
    assert.equal(h.status, 'verifying')

    exchangeDeferred.resolve({ error: new Error('PKCE code verifier not found') })
    await flushMicrotasks()

    assert.equal(h.status, 'error')
    assert.equal(h.message, 'PKCE code verifier not found')
  } finally {
    h.restore()
  }
})

test('URL error parameter transitions immediately to error state', async () => {
  const h = await createAuthCallbackHarness({
    hash: '#error=access_denied&error_description=Email+link+is+invalid+or+has+expired',
  })

  try {
    h.replayStrictMode()
    await flushMicrotasks()

    assert.equal(h.status, 'error')
    assert.equal(h.message, 'Email link is invalid or has expired')
  } finally {
    h.restore()
  }
})

test('Rejected getCurrentSupabaseSession transitions to error state under StrictMode', async () => {
  const sessionDeferred = deferred()
  const h = await createAuthCallbackHarness({
    hash: '#access_token=tok-123&type=signup',
    getCurrentSupabaseSession: () => sessionDeferred.promise,
  })

  try {
    h.replayStrictMode()
    sessionDeferred.reject(new Error('No authorized application role is assigned to this account.'))
    await flushMicrotasks()

    assert.equal(h.status, 'error')
    assert.equal(h.message, 'No authorized application role is assigned to this account.')
  } finally {
    h.restore()
  }
})

for (const [label, options] of [
  ['empty callback with a pre-existing session', { getCurrentSupabaseSession: async () => ({accessToken: 'old', user: {role: 'participant'}}) }],
  ['code without a session', { search: '?code=unused' }],
  ['callback with a mismatched session', { hash: '#access_token=new', getCurrentSupabaseSession: async () => ({accessToken: 'old', user: {role: 'participant'}}) }],
]) {
  test(label + ' does not confirm email', async () => {
    const h = await createAuthCallbackHarness(options)
    try {
      h.replayStrictMode()
      await flushMicrotasks()
      assert.equal(h.status, 'error')
    } finally { h.restore() }
  })
}
