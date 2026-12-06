import type { ProgressSelection } from '../../types/progress'

const DAY_MS = 86_400_000
const DEFAULT_COMPLETE_DAYS = 56
const MAX_INCLUSIVE_DAYS = 366

const utcDay = (value: string) => Date.parse(`${value}T00:00:00Z`)
const isoDay = (value: number) => new Date(value).toISOString().slice(0, 10)

export function defaultSelection(now: Date): ProgressSelection {
  const today = utcDay(isoDay(now.getTime()))
  return {
    from: isoDay(today - DEFAULT_COMPLETE_DAYS * DAY_MS),
    to: isoDay(today - DAY_MS),
  }
}

export function validateSelection(value: ProgressSelection): string | null {
  const { from, to } = value
  if ([from, to].some((day) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || day < '0001-01-01') return true
    const timestamp = utcDay(day)
    return !Number.isFinite(timestamp) || isoDay(timestamp) !== day
  })) {
    return 'Choose a valid start and end date.'
  }
  if (from > to)
    return 'The end date must be on or after the start date.'
  if (to === '9999-12-31')
    return 'Choose dates within the supported calendar range.'
  if ((utcDay(to) - utcDay(from)) / DAY_MS >= MAX_INCLUSIVE_DAYS)
    return 'Choose a date range of no more than 366 days.'
  return null
}
