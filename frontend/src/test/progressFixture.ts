import type {
  ProgressResponse,
  ProgressCounts,
  ProgressCriterion,
  ProgressSelection,
  ProgressPoint,
} from '../types/progress'

const counts = (
  meetsCriteria = 0,
  needsReview = 0,
  cannotAssess = 0,
): ProgressCounts => ({ meetsCriteria, needsReview, cannotAssess })
const titles = [
  'Procedure',
  'Answer support',
  'Completeness',
  'Communication style',
]
const ids: ProgressCriterion['id'][] = [
  'procedure',
  'answer-support',
  'completeness',
  'communication-style',
]
function result(index: number, values: ProgressCounts): ProgressCriterion {
  const assessed = values.meetsCriteria + values.needsReview
  return {
    id: ids[index],
    title: titles[index],
    counts: values,
    assessed,
    passRate: assessed ? values.meetsCriteria / assessed : null,
  }
}

export function progressFixture(
  selection: Partial<ProgressSelection> = {},
): ProgressResponse {
  const from = selection.from ?? '2026-11-01',
    to = selection.to ?? '2026-11-28'
  const topicId = selection.topicId ?? 7
  const points: ProgressPoint[] = []
  const dates: string[] = []
  for (
    let stamp = Date.parse(`${from}T00:00:00Z`);
    stamp <= Date.parse(`${to}T00:00:00Z`);
    stamp += 86400000
  )
    dates.push(new Date(stamp).toISOString().slice(0, 10))
  for (const [i, date] of dates.entries()) {
    const first = i === 0,
      last = i === dates.length - 1 && i !== 0
    const populated = first || last
    const criteria = ids.map((_, index) =>
      result(
        index,
        !populated
          ? counts()
          : index === 3
            ? counts(0, 0, 3)
            : index === 0
              ? first
                ? counts(1, 3, 2)
                : counts(3, 1)
              : index === 1
                ? counts(2, 2)
                : first
                  ? counts(3, 1)
                  : counts(1, 3),
      ),
    )
    const overall = criteria.reduce(
      (s, c) =>
        counts(
          s.meetsCriteria + c.counts.meetsCriteria,
          s.needsReview + c.counts.needsReview,
          s.cannotAssess + c.counts.cannotAssess,
        ),
      counts(),
    )
    points.push({
      start: date,
      end: date,
      callCount: populated ? 4 : 0,
      hasResults: criteria.some((c) => c.assessed > 0),
      overall,
      criteria,
    })
  }
  return {
    agentId: 'agent-alex-morgan',
    agentName: 'Alex Morgan',
    topic: {
      id: topicId,
      name: topicId === 8 ? 'Account' : 'Billing',
      sourceDataset: 'synthetic-progress',
    },
    period: 'day',
    dateBasis: 'synthetic',
    window: {
      from,
      to,
      points,
      callCount: points.reduce((s, p) => s + p.callCount, 0),
    },
    comparisons: ids.map((id, index) => {
      const assessed = points.filter((p) => p.criteria[index].assessed > 0)
      const first = assessed[0]
        ? { date: assessed[0].start, result: assessed[0].criteria[index] }
        : null
      const last = assessed.at(-1)
        ? {
            date: assessed.at(-1)!.start,
            result: assessed.at(-1)!.criteria[index],
          }
        : null
      return {
        id,
        title: titles[index],
        first,
        last,
        passRateChangePp:
          first && last && first.date !== last.date
            ? 100 * (last.result.passRate! - first.result.passRate!)
            : null,
      }
    }),
  }
}
