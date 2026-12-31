const DEFAULT_WHATSAPP_COMMUNITY_URL = 'https://chat.whatsapp.com/JDVkuvYsKgACUeD5R5teHs'
const STORAGE_PREFIX = 'sazverse:whatsapp-community-confirmed:'

export function getSafeWhatsAppCommunityUrl(rawUrl) {
  const candidate = String(
    rawUrl ?? import.meta.env?.VITE_WHATSAPP_COMMUNITY_URL ?? DEFAULT_WHATSAPP_COMMUNITY_URL,
  ).trim()
  if (!candidate) return DEFAULT_WHATSAPP_COMMUNITY_URL
  try {
    const parsed = new URL(candidate)
    if (parsed.protocol === 'https:') {
      return parsed.toString()
    }
  } catch {
    return DEFAULT_WHATSAPP_COMMUNITY_URL
  }
  return DEFAULT_WHATSAPP_COMMUNITY_URL
}

export function getConfirmationStorageKey(teamId, userId) {
  const id = String(teamId || userId || '').trim()
  return id ? `${STORAGE_PREFIX}${id}` : ''
}

export function readWhatsAppConfirmation(teamId, userId, storage = globalThis.localStorage) {
  const key = getConfirmationStorageKey(teamId, userId)
  if (!key || !storage) return false
  try {
    return Boolean(storage.getItem(key))
  } catch {
    return false
  }
}

export function saveWhatsAppConfirmation(teamId, userId, storage = globalThis.localStorage) {
  const key = getConfirmationStorageKey(teamId, userId)
  if (!key || !storage) return false
  try {
    storage.setItem(key, new Date().toISOString())
    return true
  } catch {
    return false
  }
}

export function isContinueAllowed(hasConfirmed) {
  return hasConfirmed === true
}
