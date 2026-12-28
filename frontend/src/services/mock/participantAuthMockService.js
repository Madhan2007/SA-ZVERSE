const STORAGE_KEY = 'sa-zverse-ai.participant-demo-accounts.v1'

function assertDevelopmentMode() {
  if (!import.meta.env.DEV) {
    throw new Error('Local participant demo authentication is available only in development.')
  }
}

function getStorage() {
  assertDevelopmentMode()
  try {
    if (typeof window !== 'undefined' && window.localStorage) return window.localStorage
  } catch {
    throw new Error('Browser storage is unavailable for local participant demo accounts.')
  }
  throw new Error('Browser storage is unavailable for local participant demo accounts.')
}

function readAccounts() {
  const rawAccounts = getStorage().getItem(STORAGE_KEY)
  if (rawAccounts === null) return []

  let accounts
  try {
    accounts = JSON.parse(rawAccounts)
  } catch {
    throw new Error('Local participant demo accounts could not be read. Clear the saved browser data and try again.')
  }

  if (
    !Array.isArray(accounts) ||
    accounts.some(
      (account) =>
        !account ||
        typeof account.fullName !== 'string' ||
        typeof account.email !== 'string' ||
        typeof account.username !== 'string' ||
        typeof account.password !== 'string',
    )
  ) {
    throw new Error('Local participant demo account data is invalid. Clear the saved browser data and try again.')
  }

  return accounts
}

function saveAccounts(accounts) {
  try {
    getStorage().setItem(STORAGE_KEY, JSON.stringify(accounts))
  } catch (error) {
    if (error instanceof Error && error.message.startsWith('Browser storage is unavailable')) {
      throw error
    }
    throw new Error('Could not save the local participant demo account in browser storage.')
  }
}

export function registerAccount({ fullName, email, username, password }) {
  assertDevelopmentMode()
  const normalizedUsername = username.trim().toLowerCase()
  const normalizedEmail = email.trim().toLowerCase()
  const accounts = readAccounts()

  if (
    accounts.some(
      (account) =>
        account.username.toLowerCase() === normalizedUsername ||
        account.email.toLowerCase() === normalizedEmail,
    )
  ) {
    throw new Error('A local participant account already uses that username or email address.')
  }

  accounts.push({
    fullName: fullName.trim(),
    email: email.trim(),
    username: username.trim(),
    password,
  })
  saveAccounts(accounts)
}

export function login(username, password) {
  assertDevelopmentMode()
  const normalizedUsername = username.trim().toLowerCase()
  const account = readAccounts().find(
    (savedAccount) => savedAccount.username.toLowerCase() === normalizedUsername,
  )

  if (!account || account.password !== password) {
    throw new Error('Incorrect username or password.')
  }

  return {
    user: {
      id: account.username,
      username: account.username,
      fullName: account.fullName,
      role: 'participant',
    },
  }
}
