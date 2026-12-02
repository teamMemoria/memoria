import { expect, it } from 'vitest'
import {
  defaultSelection,
  presentProgress,
  validateSelection,
} from './presenter'
import { progressFixture } from '../../test/progressFixture'

it('defaults to one range covering 28 complete UTC days with no topic selected', () => {
  expect(defaultSelection(new Date('2026-12-01T00:10:00Z'))).toEqual({
    from: '2026-11-03',
    to: '2026-11-30',
    topicId: 0,
  })
})
it.each([
  { from: '' },
  { from: '2026-02-30' },
  { from: '2026-11-29' },
  { to: '9999-12-31' },
  { from: '2020-01-01' },
  { topicId: 0 },
  { topicId: -1 },
  { topicId: 1.5 },
])('rejects invalid range/topic %j', (change) => {
  expect(
    validateSelection({
      from: '2026-11-01',
      to: '2026-11-28',
      topicId: 7,
      ...change,
    }),
  ).not.toBeNull()
})
it('allows one selected day and 366 days', () => {
  expect(
    validateSelection({ from: '2026-11-01', to: '2026-11-01', topicId: 7 }),
  ).toBeNull()
  expect(
    validateSelection({ from: '2024-01-01', to: '2024-12-31', topicId: 7 }),
  ).toBeNull()
})
it('shows actual first/last dates, counts, change and gaps on one timeline', () => {
  const view = presentProgress(progressFixture())
  expect(view.rows[0]).toMatchObject({
    endpoints: [
      { date: '2026-11-01', rate: '25.0%' },
      { date: '2026-11-28', rate: '75.0%' },
    ],
    change: '+50.0 pp',
    direction: 'improved',
  })
  expect(view.rows[0].endpoints[0]?.sample).toContain('2 cannot assess')
  expect(view.days[0].callCount).toBe(4)
  expect(view.days.map((day) => day.criteria[0].value)).toEqual([
    0.25,
    ...Array(26).fill(null),
    0.75,
  ])
  expect(view.rows[1].direction).toBe('unchanged')
  expect(view.rows[2].direction).toBe('declined')
  expect(view.rows[3]).toMatchObject({
    endpoints: [null, null],
    change: 'Not enough data to show change',
  })
})
it('keeps one day rates but reports insufficient change and zero rates correctly', () => {
  const data = progressFixture({ from: '2026-11-10', to: '2026-11-10' })
  data.comparisons[0].first!.result.passRate = 0
  const view = presentProgress(data)
  expect(view.rows[0].endpoints[0]?.rate).toBe('0.0%')
  expect(view.rows[0].change).toBe('Not enough data to show change')
  expect(view.days).toHaveLength(1)
})
it('does not round a small nonzero change to a misleading zero', () => {
  const data = progressFixture()
  data.comparisons[0].passRateChangePp = 0.01
  expect(presentProgress(data).rows[0].change).toBe('+<0.1 pp')
})
