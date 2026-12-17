import assert from 'node:assert/strict'
import test from 'node:test'

import { buildHouseholdPayload, createInitialInputs } from '../dataLookup.js'
import { decodeInputs, encodeInputs } from './urlState.js'

const metadata = {
  year: 2026,
  council_tax_bands: ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I'].map((code) => ({ code })),
  defaults: { council_tax_band: 'D', chart_max_earned_income: 135000 },
}

// What App.jsx does with a shared link: the decoded answers over the app's defaults.
const openLink = (search) => ({
  ...createInitialInputs(metadata),
  ...decodeInputs(search),
})

const assertLinkKeepsHousehold = (inputs) => {
  assert.deepEqual(
    buildHouseholdPayload(openLink(`?${encodeInputs(inputs)}`), metadata),
    buildHouseholdPayload(inputs, metadata),
  )
}

// Every answer differs from the app's defaults.
const FULL_HOUSEHOLD = {
  region: 'WALES',
  is_renting: true,
  rent_annual: 9600,
  childcare_expenses_annual: 1200,
  savings: 17000,
  partner_earnings: 15000,
  pension_income: 2500,
  self_employment_income: 5000,
  other_unearned_income: 300,
  council_tax_band: 'F',
  student_loan_plan: 'PLAN_2',
  chart_max_earned_income: 90000,
  people: [
    { kind: 'adult', age: 34, is_disabled: true, is_carer: true, care_hours: 35 },
    { kind: 'adult', age: 31, is_pregnant: true, is_full_time_student: true },
    { kind: 'child', age: 4, is_blind: true },
  ],
}

test('URL state round-trips core UK household inputs', () => {
  const encoded = encodeInputs({
    region: 'NORTH_WEST',
    is_renting: false,
    rent_annual: 9000,
    childcare_expenses_annual: 1200,
    chart_max_earned_income: 135000,
    people: [
      { kind: 'adult', age: 35 },
      { kind: 'child', age: 4 },
    ],
  })

  assert.equal(encoded, 'r=NORTH_WEST&p=35%3Aa%2C4%3Ac&rent_flag=0&rent=9000&cc=1200&max=135000')
  assert.deepEqual(decodeInputs(`?${encoded}`), {
    region: 'NORTH_WEST',
    is_renting: false,
    rent_annual: 9000,
    childcare_expenses_annual: 1200,
    chart_max_earned_income: 135000,
    people: [
      { kind: 'adult', age: 35 },
      { kind: 'child', age: 4 },
    ],
  })
})

test('URL decoder ignores invalid values', () => {
  assert.deepEqual(decodeInputs('?r=north_west&p=bad,30:a&rent=-1&max=9999'), {
    region: 'NORTH_WEST',
    people: [{ kind: 'adult', age: 30 }],
  })
})

test('a shared link opens the same household', () => {
  assertLinkKeepsHousehold(FULL_HOUSEHOLD)
})

test('every input the calculator receives is in the full household', () => {
  // Fails when a new input reaches the calculator, until the link carries it too.
  const defaults = buildHouseholdPayload(createInitialInputs(metadata), metadata)
  const full = buildHouseholdPayload(FULL_HOUSEHOLD, metadata)
  const fixed = ['earned_income', 'year']
  Object.keys(full).filter((key) => !fixed.includes(key)).forEach((key) => {
    assert.notDeepEqual(full[key], defaults[key], key)
  })
})

test('a shared link keeps each answer on its own', () => {
  const initial = { ...createInitialInputs(metadata), region: 'LONDON' }
  Object.entries(FULL_HOUSEHOLD).forEach(([field, value]) => {
    assertLinkKeepsHousehold({ ...initial, [field]: value })
  })
  'ABCDEFGHI'.split('').forEach((band) => {
    assertLinkKeepsHousehold({ ...initial, council_tax_band: band })
  })
  const plans = ['NONE', 'PLAN_1', 'PLAN_2', 'PLAN_4', 'PLAN_5', 'POSTGRADUATE']
  plans.forEach((plan) => {
    assertLinkKeepsHousehold({ ...initial, student_loan_plan: plan })
  })
  const flags = ['is_pregnant', 'is_disabled', 'is_blind', 'is_full_time_student', 'is_carer']
  flags.forEach((flag) => {
    ['adult', 'child'].forEach((kind) => {
      assertLinkKeepsHousehold({
        ...initial,
        people: [{ kind: 'adult', age: 40 }, { kind, age: 17, [flag]: true }],
      })
    })
  })
})

test('a renter with a link from before the renting flag was written is still renting', () => {
  const oldLink = '?r=NORTH_WEST&p=40%3Aa&rent=7200&max=135000'
  assert.equal(openLink(oldLink).is_renting, true)
  assert.equal(openLink('?r=NORTH_WEST&p=40%3Aa&rent_flag=0&rent=7200').is_renting, false)
})

test('URL decoder ignores an unknown band, loan plan and person flag', () => {
  assert.deepEqual(decodeInputs('?p=30:a:zD&ct=Z&sl=PLAN_9'), {
    people: [{ kind: 'adult', age: 30, is_disabled: true }],
  })
})
