import type {
  ProgressResponse,
  ProgressCriterion,
  ProgressSelection,
} from '../../types/progress'

const DAY = 86_400_000
const day = (value: string) => Date.parse(`${value}T00:00:00Z`)
const iso = (value: number) => new Date(value).toISOString().slice(0, 10)

export function defaultSelection(now: Date): ProgressSelection {
  const today = day(now.toISOString().slice(0, 10))
  return { from: iso(today - 28 * DAY), to: iso(today - DAY), topicId: 0 }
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
  if (!Number.isInteger(value.topicId) || value.topicId <= 0)
    return 'Choose a topic to view progress.'
  return null
}
export const rateLabel = (value: number | null) =>
  value === null ? 'Unavailable' : `${(value * 100).toFixed(1)}%`
export const sampleLabel = (value: ProgressCriterion) =>
  `${value.counts.meetsCriteria} pass · ${value.counts.needsReview} needs work · ${value.counts.cannotAssess} cannot assess (${value.assessed} assessed)`
export function presentProgress(data: ProgressResponse) {
  const window = data.window
  const rows = data.comparisons.map((row) => {
    const change = row.passRateChangePp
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
            rate: rateLabel(endpoint.result.passRate),
            sample: sampleLabel(endpoint.result),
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
  return {
    key: `${data.topic.id}:${window.from}:${window.to}`,
    topic: data.topic.name,
    from: window.from,
    to: window.to,
    empty: window.callCount === 0,
    hasResults: window.points.some((p) => p.hasResults),
    rows,
    days: window.points.map((point, index) => ({
      date: point.start,
      index,
      callCount: point.callCount,
      criteria: point.criteria.map((result) => ({
        id: result.id,
        title: result.title,
        value: result.passRate,
        rate: rateLabel(result.passRate),
        assessed: result.assessed,
        sample: sampleLabel(result),
      })),
    })),
  }
}
export type ProgressView = ReturnType<typeof presentProgress>
