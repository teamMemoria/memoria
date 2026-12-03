import type { CriterionId } from './callReview'

export type ProgressSelection = { from: string; to: string }
export type ProgressCounts = {
  meetsCriteria: number
  needsReview: number
  cannotAssess: number
}
export type ProgressCriterion = {
  id: CriterionId
  title: string
  counts: ProgressCounts
  assessed: number
  // A fraction; null means no assessed findings, never a zero rate.
  passRate: number | null
  averageScore?: number
  scoredCalls?: number
}
export type ProgressPoint = {
  start: string
  end: string
  callCount: number
  hasResults: boolean
  overall: ProgressCounts
  criteria: ProgressCriterion[]
}
export type ProgressWindow = {
  from: string
  to: string
  callCount: number
  points: ProgressPoint[]
}
export type ProgressEndpoint = { date: string; result: ProgressCriterion }
export type DailyProgressResponse = {
  agentId: string | null
  period: 'day'
  dateBasis: 'conversation'
  metricBasis: 'pass-rate' | 'score'
  window: ProgressWindow
  comparisons: {
    id: CriterionId
    title: string
    first: ProgressEndpoint | null
    last: ProgressEndpoint | null
    passRateChangePp: number | null
    scoreChangePp?: number
  }[]
}
export type ProgressResponse = DailyProgressResponse & {
  agentId: string
  agentName: string
  topic: null
}

export type ProgressAgent = { id: string; name: string }

export interface ManagerProgressApi {
  agents(userId: string): Promise<ProgressAgent[]>
  progress(
    userId: string,
    selection: ProgressSelection,
    agentId: string | null,
  ): Promise<DailyProgressResponse>
}

export interface ProgressApi {
  progress(
    userId: string,
    selection: ProgressSelection,
  ): Promise<ProgressResponse>
}
