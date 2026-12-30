export const DEPARTMENTS = [
  'CSE', 'IT', 'AIDS', 'CSBS', 'CSE-CS', 'CSE-AIML',
  'ECE', 'EEE', 'VLSI', 'MECH', 'CIVIL', 'MCA',
]

const key = (value) => String(value ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '')
const aliases = new Map(DEPARTMENTS.map((code) => [key(code), code]))
for (const [code, names] of Object.entries({
  CSE: ['Computer Science', 'Computer Science and Engineering', 'Computer Science & Engineering'],
  IT: ['Information Technology'],
  AIDS: ['AI and DS', 'Artificial Intelligence and Data Science', 'Artificial Intelligence & Data Science'],
  CSBS: ['Computer Science and Business Systems', 'Computer Science & Business Systems'],
  'CSE-CS': ['Cyber Security', 'CSE Cyber Security', 'Computer Science and Engineering Cyber Security'],
  'CSE-AIML': ['AIML', 'Artificial Intelligence and Machine Learning', 'Artificial Intelligence & Machine Learning',
    'CSE Artificial Intelligence and Machine Learning', 'Computer Science and Engineering AI ML',
    'Computer Science and Engineering Artificial Intelligence and Machine Learning'],
  ECE: ['Electronics and Communication Engineering', 'Electronics & Communication Engineering'],
  EEE: ['Electrical and Electronics Engineering', 'Electrical & Electronics Engineering'],
  VLSI: ['VLSI Design and Technology', 'Electronics Engineering VLSI Design and Technology'],
  MECH: ['Mechanical', 'Mechanical Engineering'],
  CIVIL: ['Civil Engineering'],
  MCA: ['Master of Computer Applications'],
})) {
  for (const name of names) aliases.set(key(name), code)
}

export function departmentCode(value) {
  return aliases.get(key(value)) || ''
}

export function matchesDepartment(value, selected) {
  return selected === 'ALL' || (departmentCode(value) || 'OTHER') === selected
}
