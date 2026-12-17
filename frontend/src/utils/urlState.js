// UK urlState.js — encodes/decodes UK inputs to/from URL query params.
// No state, zip, county, filing status, marital status, or US program fields.
// Every input that buildHouseholdPayload() sends must be here: an input left out
// makes a shared link open a different household's chart.

const NUMERIC_FIELDS = [
  ['rent', 'rent_annual'],
  ['cc', 'childcare_expenses_annual'],
  ['sav', 'savings'],
  ['pe', 'partner_earnings'],
  ['pen', 'pension_income'],
  ['se', 'self_employment_income'],
  ['oi', 'other_unearned_income'],
  ['max', 'chart_max_earned_income'],
]

// One letter each, after the age and kind: `34:a:dc` is a disabled carer aged 34.
const PERSON_FLAGS = [
  ['p', 'is_pregnant'],
  ['d', 'is_disabled'],
  ['b', 'is_blind'],
  ['s', 'is_full_time_student'],
  ['c', 'is_carer'],
]

const COUNCIL_TAX_BAND_PATTERN = /^[A-I]$/
const STUDENT_LOAN_PLANS = ['PLAN_1', 'PLAN_2', 'PLAN_4', 'PLAN_5', 'POSTGRADUATE']

const parseNonnegative = (value) => {
  const n = Number(value)
  return Number.isFinite(n) && n >= 0 ? n : null
}

function encodePerson(person) {
  if (person.age === '' || person.age === null || person.age === undefined) {
    return null
  }
  const age = Number(person.age)
  if (!Number.isFinite(age) || age < 0 || age > 120) {
    return null
  }
  const kind = person.kind === 'adult' ? 'a' : 'c'
  const flags = PERSON_FLAGS
    .filter(([, field]) => Boolean(person[field]))
    .map(([letter]) => letter)
    .join('')
  return [Math.round(age), kind, flags].filter((part) => part !== '').join(':')
}

function decodePerson(token) {
  const value = token.trim()
  const parts = value.split(':')
  if (parts.length < 2) return null
  const [age, kind, flags = ''] = parts
  const parsedAge = parseInt(age, 10)
  if (!Number.isFinite(parsedAge)) return null
  const person = {
    age: parsedAge,
    kind: kind?.toLowerCase() === 'a' ? 'adult' : 'child',
  }
  PERSON_FLAGS.forEach(([letter, field]) => {
    if (flags.toLowerCase().includes(letter)) person[field] = true
  })
  return person
}

export function encodeInputs(inputs) {
  if (!inputs) return ''
  const params = new URLSearchParams()

  if (inputs.region) {
    params.set('r', inputs.region)
  }

  const people = (inputs.people || []).map(encodePerson).filter(Boolean)
  if (people.length) {
    params.set('p', people.join(','))
  }

  if (inputs.is_renting !== undefined) {
    params.set('rent_flag', inputs.is_renting ? '1' : '0')
  }

  NUMERIC_FIELDS.forEach(([param, field]) => {
    const value = Number(inputs[field]) || 0
    if (value > 0) {
      params.set(param, String(Math.round(value)))
    }
  })

  if (inputs.council_tax_band) {
    params.set('ct', inputs.council_tax_band)
  }

  if (inputs.student_loan_plan && inputs.student_loan_plan !== 'NONE') {
    params.set('sl', inputs.student_loan_plan)
  }

  return params.toString()
}

export function decodeInputs(search) {
  if (!search) return null
  const params = new URLSearchParams(search.replace(/^\?/, ''))
  if (![...params.keys()].length) return null

  const decoded = {}

  if (params.has('r')) {
    decoded.region = params.get('r').toUpperCase()
  }

  if (params.has('p')) {
    const people = params.get('p').split(',').map(decodePerson).filter(Boolean)
    if (people.length) decoded.people = people
  }

  if (params.has('rent_flag')) {
    decoded.is_renting = params.get('rent_flag') !== '0'
  }

  NUMERIC_FIELDS.forEach(([param, field]) => {
    if (!params.has(param)) return
    const value = parseNonnegative(params.get(param))
    if (value === null) return
    if (field === 'chart_max_earned_income' && value < 10000) return
    decoded[field] = value
  })

  // Links made before December 2026 left the flag out for renters.
  if (!params.has('rent_flag') && decoded.rent_annual > 0) {
    decoded.is_renting = true
  }

  const band = params.get('ct')?.toUpperCase()
  if (COUNCIL_TAX_BAND_PATTERN.test(band)) {
    decoded.council_tax_band = band
  }

  const plan = params.get('sl')?.toUpperCase()
  if (STUDENT_LOAN_PLANS.includes(plan)) {
    decoded.student_loan_plan = plan
  }

  return Object.keys(decoded).length ? decoded : null
}

export function buildShareUrl(inputs) {
  const encoded = encodeInputs(inputs)
  const { origin, pathname } = window.location
  return encoded ? `${origin}${pathname}?${encoded}` : `${origin}${pathname}`
}

export function syncUrlToInputs(inputs) {
  if (typeof window === 'undefined') return
  const encoded = encodeInputs(inputs)
  const next = encoded ? `${window.location.pathname}?${encoded}` : window.location.pathname
  const current = `${window.location.pathname}${window.location.search}`
  if (next !== current) {
    window.history.replaceState(null, '', next)
  }
}
