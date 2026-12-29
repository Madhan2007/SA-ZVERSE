import test from 'node:test'
import assert from 'node:assert/strict'
import { directDemoLink, getDemoVideoExternalUrl } from '../src/utils/driveUrl.js'

const view = 'https://drive.google.com/file/d/Original123456/view'
test('original wins over old organizer copy and keeps resource key', () => {
  const project = {
    sourceVideoUrl: view + '?usp=sharing&resourcekey=0-abcd',
    demoVideoUrl: 'https://drive.google.com/file/d/OldArchive1234/view',
  }
  assert.equal(directDemoLink(project), view + '?resourcekey=0-abcd')
  assert.equal(getDemoVideoExternalUrl(project), directDemoLink(project))
})
test('file formats normalize to a viewer link', () => {
  for (const url of [view, view.replace('/view', '/preview'),
    'https://drive.google.com/open?id=Original123456',
    'https://drive.google.com/uc?id=Original123456&export=download']) {
    assert.equal(directDemoLink({demoVideo: {url}}), view)
  }
})
test('reject unsafe or non-file embeds', () => {
  for (const url of ['javascript:alert(1)', 'https://drive.google.com/drive/folders/Original123456',
    view.replace('com/', 'com.example.org/'), view.replace('https:', 'http:'),
    view.replace('com/', 'com:9000/'), view.replace('drive.', 'user@drive.'), '']) {
    assert.equal(directDemoLink({demoVideoUrl:url}), '')
  }
})
test('private archive without original stays on the authorized path', () => {
  assert.equal(directDemoLink({ demoVideoUrl: view, copiedVideoUrl: view }), '')
})
