import test from 'node:test'
import assert from 'node:assert/strict'
import { DEPARTMENTS, departmentCode, matchesDepartment } from '../src/utils/departments.js'

test('registration departments are distinct and match their own filter', () => {
  assert.deepEqual(DEPARTMENTS, 'CSE IT AIDS CSBS CSE-CS CSE-AIML ECE EEE VLSI MECH CIVIL MCA'.split(' '))
  for (const code of DEPARTMENTS) {
    assert.deepEqual(DEPARTMENTS.filter(d => matchesDepartment(code, d)), [code])
  }
})

test('previous department spellings match the corresponding filter', () => {
  for (const name of ['AIML', 'cse aiml', 'CSE (AI & ML)']) {
    assert.equal(departmentCode(name), 'CSE-AIML')
  }
  assert.equal(departmentCode('AI & DS'), 'AIDS')
  assert.equal(departmentCode('Information Technology'), 'IT')
  assert.equal(departmentCode('CSE (Cyber Security)'), 'CSE-CS')
})

test('unknown legacy departments stay visible without being assigned to a course', () => {
  for (const value of [null, '', 'unknown']) {
    assert.ok(matchesDepartment(value, 'ALL'))
    assert.ok(matchesDepartment(value, 'OTHER'))
    assert.equal(departmentCode(value), '')
  }
})
