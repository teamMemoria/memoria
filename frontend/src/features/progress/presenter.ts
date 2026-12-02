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
export type ChartDot = {
  x: number
  y: number
  label: string
  date: string
  rate: string
  sample: string
  callCount: number
}
export function presentProgress(data: ProgressResponse) {
  const window = data.window,
    span = day(window.to) - day(window.from) + DAY
  const xForDate = (date: string) =>
    60 + (720 * (day(date) - day(window.from) + DAY / 2)) / span
  const rows = data.comparisons.map((row) => {
    const change = row.passRateChangePp
    const magnitude =
      change !== null && change !== 0 && Math.abs(change) < 0.1
        ? '<0.1'
        : Math.abs(change ?? 0).toFixed(1)
    return {
      id: row.id,
      title: row.title,
      firstDate: row.first?.date ?? 'No assessed day',
      lastDate: row.last?.date ?? 'No assessed day',
      firstRate: rateLabel(row.first?.result.passRate ?? null),
      lastRate: rateLabel(row.last?.result.passRate ?? null),
      firstSample: row.first
        ? sampleLabel(row.first.result)
        : 'No assessed findings',
      lastSample: row.last
        ? sampleLabel(row.last.result)
        : 'No assessed findings',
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
    context: `${data.topic.name} (${data.topic.sourceDataset}) · Daily results · UTC`,
    range: `${window.from} to ${window.to}`,
    sample: `${window.callCount} ${window.callCount === 1 ? 'conversation' : 'conversations'}`,
    from: window.from,
    to: window.to,
    empty: window.callCount === 0,
    hasResults: window.points.some((p) => p.hasResults),
    rows,
    days: window.points.map((point) => ({
      date: point.start,
      x: xForDate(point.start),
      callCount: point.callCount,
      criteria: point.criteria.map((result) => ({
        id: result.id,
        title: result.title,
        rate: rateLabel(result.passRate),
        sample: sampleLabel(result),
      })),
    })),
    series: rows.map((category) => {
      const segments: ChartDot[][] = []
      let segment: ChartDot[] = []
      for (const point of window.points) {
        const result = point.criteria.find((c) => c.id === category.id)
        if (result?.passRate == null) {
          if (segment.length) segments.push(segment)
          segment = []
          continue
        }
        const rate = rateLabel(result.passRate),
          sample = sampleLabel(result)
        segment.push({
          x: xForDate(point.start),
          y: 120 - 100 * result.passRate,
          label: `${point.start}: ${category.title}, ${rate}, ${sample}, ${point.callCount} conversations`,
          date: point.start,
          rate,
          sample,
          callCount: point.callCount,
        })
      }
      if (segment.length) segments.push(segment)
      return { id: category.id, title: category.title, segments }
    }),
  }
}
export type ProgressView = ReturnType<typeof presentProgress>
