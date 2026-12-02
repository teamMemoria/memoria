import type { CriterionId } from './callReview'

export type ProgressSelection = { from: string; to: string; topicId: number }
export type ProgressTopic = { id: number; name: string; sourceDataset: string }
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
export type ProgressResponse = {
  agentId: string
  agentName: string
  topic: ProgressTopic
  period: 'day'
  dateBasis: 'synthetic'
  window: ProgressWindow
  comparisons: {
    id: CriterionId
    title: string
    first: ProgressEndpoint | null
    last: ProgressEndpoint | null
    passRateChangePp: number | null
  }[]
}
export interface ProgressApi {
  listTopics(userId: string): Promise<ProgressTopic[]>
  progress(
    userId: string,
    selection: ProgressSelection,
  ): Promise<ProgressResponse>
}
