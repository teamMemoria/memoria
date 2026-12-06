import type {
  DailyProgressResponse,
  ProgressCriterion,
  ProgressSelection,
} from '../../types/progress'

const DAY = 86_400_000
const day = (value: string) => Date.parse(`${value}T00:00:00Z`)
const iso = (value: number) => new Date(value).toISOString().slice(0, 10)

export function defaultSelection(now: Date): ProgressSelection {
  const today = day(now.toISOString().slice(0, 10))
  return { from: iso(today - 56 * DAY), to: iso(today - DAY) }
}
export function validateSelection(value: ProgressSelection): string | null {
  if (
    [value.from, value.to].some(
      (d) =>
        !/^\d{4}-\d{2}-\d{2}$/.test(d) ||
        !Number.isFinite(day(d)) ||
        iso(day(d)) !== d ||
        d < '0001-01-01',
    )
  )
    return 'Choose a valid start and end date.'
  if (value.from > value.to)
    return 'The end date must be on or after the start date.'
  if (value.to === '9999-12-31')
    return 'Choose dates within the supported calendar range.'
  if ((day(value.to) - day(value.from)) / DAY >= 366)
    return 'Choose a date range of no more than 366 days.'
  return null
}
export const rateLabel = (value: number | null) =>
  value === null ? 'Unavailable' : `${(value * 100).toFixed(1)}%`
export const sampleLabel = (value: ProgressCriterion) =>
  `${value.counts.meetsCriteria} pass · ${value.counts.needsReview} needs work · ${value.counts.cannotAssess} cannot assess (${value.assessed} assessed)`

const shortDate = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
})

export function presentProgress(data: DailyProgressResponse) {
  const window = data.window
  const scores = data.metricBasis === 'score'
  const valueOf = (result: ProgressCriterion) => scores ? result.averageScore ?? null : result.passRate
  const sampleOf = (result: ProgressCriterion) => {
    if (!scores) return sampleLabel(result)
    const n = result.scoredCalls ?? 0
    return `${n} scored ${n === 1 ? 'conversation' : 'conversations'}`
  }
  const rows = data.comparisons.map((row) => {
    const change = scores ? row.scoreChangePp ?? null : row.passRateChangePp
    const magnitude =
      change !== null && change !== 0 && Math.abs(change) < 0.1
        ? '<0.1'
        : Math.abs(change ?? 0).toFixed(1)
    return {
      id: row.id,
      title: row.title,
      endpoints: [row.first, row.last].map(
        (endpoint) =>
          endpoint && {
            date: endpoint.date,
            rate: rateLabel(valueOf(endpoint.result)),
            sample: sampleOf(endpoint.result),
          },
      ),
      change:
        change === null
          ? 'Not enough data to show change'
          : `${change > 0 ? '+' : change < 0 ? '−' : ''}${magnitude} pp`,
      direction:
        change === null
          ? 'unavailable'
          : change > 0
            ? 'improved'
            : change < 0
              ? 'declined'
              : 'unchanged',
    }
  })
  const days = window.points.map((point, index) => ({
    date: point.start,
    dateLabel: shortDate.format(new Date(`${point.start}T00:00:00Z`)),
    index,
    callCount: point.callCount,
    criteria: point.criteria.map((result) => {
      const value = valueOf(result)
      return {
        id: result.id,
        title: result.title,
        value,
        rate: rateLabel(value),
        sample: sampleOf(result),
      }
    }),
  }))
  const chartSeries = rows.map(({ id, title }) => {
    const points = days.map((day) => ({
      day,
      result: day.criteria.find((result) => result.id === id),
    }))
    return {
      id,
      title,
      points,
      hasResults: points.some(({ result }) => result?.value != null),
    }
  })
  return {
    key: JSON.stringify([data.agentId, window.from, window.to]),
    metric: scores ? 'score' : 'pass rate',
    callCount: window.callCount,
    from: window.from,
    to: window.to,
    empty: window.callCount === 0,
    hasResults: window.points.some((p) => p.hasResults),
    rows,
    days,
    chartSeries,
  }
}
export type ProgressView = ReturnType<typeof presentProgress>
