import { expect, it } from 'vitest'
import { defaultSelection, validateSelection } from './dateSelection'

it('defaults to the last 56 complete UTC days', () => {
  expect(defaultSelection(new Date('2026-11-30T19:10:00-05:00'))).toEqual({
    from: '2026-10-06',
    to: '2026-11-30',
  })
})

it.each([
  [{ from: '' }, 'Choose a valid start and end date.'],
  [{ from: '2026-02-30' }, 'Choose a valid start and end date.'],
  [{ from: '0000-01-01' }, 'Choose a valid start and end date.'],
  [{ from: '2026-13-01' }, 'Choose a valid start and end date.'],
  [{ from: '2026-11-29' }, 'The end date must be on or after the start date.'],
  [{ to: '9999-12-31' }, 'Choose dates within the supported calendar range.'],
  [{ from: '2024-01-01', to: '2025-01-01' }, 'Choose a date range of no more than 366 days.'],
] as const)('rejects invalid date selection %j', (change, message) => {
  expect(validateSelection({ from: '2026-11-01', to: '2026-11-28', ...change }))
    .toBe(message)
})

it('allows one calendar day and up to 366 inclusive days', () => {
  expect(validateSelection({ from: '2026-11-01', to: '2026-11-01' })).toBeNull()
  expect(validateSelection({ from: '2024-01-01', to: '2024-12-31' })).toBeNull()
})
