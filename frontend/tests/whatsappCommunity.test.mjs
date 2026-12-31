import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import {
  getSafeWhatsAppCommunityUrl,
  isContinueAllowed,
  readWhatsAppConfirmation,
  saveWhatsAppConfirmation,
} from '../src/config/communityConfig.js'

function createMemoryStorage() {
  const map = new Map()
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  }
}

test('getSafeWhatsAppCommunityUrl uses configured https URL and rejects unsafe schemes', () => {
  assert.equal(
    getSafeWhatsAppCommunityUrl('https://chat.whatsapp.com/CustomInvite123'),
    'https://chat.whatsapp.com/CustomInvite123',
  )
  assert.equal(
    getSafeWhatsAppCommunityUrl('javascript:alert(1)'),
    'https://chat.whatsapp.com/JDVkuvYsKgACUeD5R5teHs',
  )
  assert.equal(
    getSafeWhatsAppCommunityUrl('http://chat.whatsapp.com/Insecure'),
    'https://chat.whatsapp.com/JDVkuvYsKgACUeD5R5teHs',
  )
  assert.equal(
    getSafeWhatsAppCommunityUrl(''),
    'https://chat.whatsapp.com/JDVkuvYsKgACUeD5R5teHs',
  )
})

test('Continue button gate stays disabled until checkbox confirmation is true', () => {
  assert.equal(isContinueAllowed(false), false)
  assert.equal(isContinueAllowed(null), false)
  assert.equal(isContinueAllowed(undefined), false)
  assert.equal(isContinueAllowed('true'), false)
  assert.equal(isContinueAllowed(true), true)
})

test('WhatsApp confirmation persists across refresh and revisit per teamId', () => {
  const storage = createMemoryStorage()
  assert.equal(readWhatsAppConfirmation('team-abc', 'user-1', storage), false)
  assert.equal(saveWhatsAppConfirmation('team-abc', 'user-1', storage), true)
  assert.equal(readWhatsAppConfirmation('team-abc', 'user-1', storage), true)
  assert.equal(readWhatsAppConfirmation('team-other', 'user-2', storage), false)
})

test('Registration flow routes to /participant/register/success and preserves required UI copy', () => {
  const appSrc = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8')
  const projectSrc = readFileSync(
    new URL('../src/pages/participant/ProjectDetailsPage.jsx', import.meta.url),
    'utf8',
  )
  const successSrc = readFileSync(
    new URL('../src/pages/participant/RegistrationSuccessPage.jsx', import.meta.url),
    'utf8',
  )

  assert.match(appSrc, /path="\/participant\/register\/success"/)
  assert.match(projectSrc, /navigate\('\/participant\/register\/success'/)
  assert.match(successSrc, /🎉 Your team has been successfully registered for SA-ZVERSE!/)
  assert.match(
    successSrc,
    /Join our official SA-ZVERSE WhatsApp Community to receive important/,
  )
  assert.match(successSrc, /💬 Join WhatsApp Community/)
  assert.match(successSrc, /target="_blank"/)
  assert.match(successSrc, /rel="noopener noreferrer"/)
  assert.match(successSrc, /I have joined the official SA-ZVERSE WhatsApp Community\./)
  assert.match(successSrc, /disabled=\{!canContinue\}/)
  assert.match(successSrc, /Team leader self-confirmation/)
  assert.match(successSrc, /navigate\('\/participant\/dashboard', \{ replace: true \}\)/)
})
