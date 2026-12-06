import { expect, it } from 'vitest'
import {
  defaultSelection,
  presentProgress,
  validateSelection,
} from './presenter'
import { progressFixture } from '../../test/progressFixture'

it('defaults to the last 56 complete UTC days', () => {
  expect(defaultSelection(new Date('2026-12-01T00:10:00Z'))).toEqual({
    from: '2026-10-06',
    to: '2026-11-30',
  })
})
it.each([
  { from: '' },
  { from: '2026-02-30' },
  { from: '2026-11-29' },
  { to: '9999-12-31' },
  { from: '2020-01-01' },
])('rejects invalid range %j', (change) => {
  expect(
    validateSelection({
      from: '2026-11-01',
      to: '2026-11-28',
      ...change,
    }),
  ).not.toBeNull()
})
it('allows one selected day and 366 days', () => {
  expect(
    validateSelection({ from: '2026-11-01', to: '2026-11-01' }),
  ).toBeNull()
  expect(
    validateSelection({ from: '2024-01-01', to: '2024-12-31' }),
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

it('presents recorded scorecard percentages and counts as scores', () => {
  const data = progressFixture()
  data.metricBasis = 'score'
  Object.assign(data.window.points[0].criteria[0], { averageScore: 0, scoredCalls: 2 })
  Object.assign(data.comparisons[0].first!.result, { averageScore: 0, scoredCalls: 2 })
  data.comparisons[0].scoreChangePp = 42
  const view = presentProgress(data)
  expect(view.metric).toBe('score')
  expect(view.days[0].criteria[0]).toMatchObject({ rate: '0.0%', sample: '2 scored conversations' })
  expect(view.rows[0].change).toBe('+42.0 pp')
})

it('prepares one chart series per category with UTC labels and gaps', () => {
  const data = progressFixture({ from: '2026-11-01', to: '2026-11-03' })
  data.window.points[0].criteria[0].passRate = 0
  data.window.points[1].criteria.shift()
  const { chartSeries } = presentProgress(data)

  expect(chartSeries.map((series) => series.id)).toEqual(data.comparisons.map((row) => row.id))
  expect(chartSeries[0]).toMatchObject({ id: 'procedure', title: 'Procedure', hasResults: true })
  expect(chartSeries[0].points.map(({ day, result }) => [day.dateLabel, result?.value])).toEqual([
    ['Nov 1', 0],
    ['Nov 2', undefined],
    ['Nov 3', 0.75],
  ])
  expect(chartSeries[3].hasResults).toBe(false)
})

it('keeps a recorded zero score distinct from a day without scores in chart data', () => {
  const data = progressFixture({ from: '2026-11-01', to: '2026-11-02' })
  data.metricBasis = 'score'
  const [first, last] = data.window.points
  first.criteria[0].averageScore = 0
  first.criteria[0].scoredCalls = 1
  last.criteria[0].passRate = null

  const procedure = presentProgress(data).chartSeries[0]
  expect(procedure.hasResults).toBe(true)
  expect(procedure.points.map(({ result }) => result)).toMatchObject([
    { value: 0, sample: '1 scored conversation' },
    { value: null, sample: '0 scored conversations' },
  ])
})
