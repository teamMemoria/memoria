export type AutomatedResult =
  | 'needs-review'
  | 'meets-criteria'
  | 'cannot-assess'
  | 'processing'
  | 'unavailable'

export type ReviewStatus = 'feedback-ready' | 'review-requested' | 'review-complete'

export type Conversation = {
  simulationScore?: number
  sourceId?: string | null
  id: string
  topic: string
  agentId: string
  agentName: string
  date: string | null
  syntheticDate?: string | null
  automatedResult: AutomatedResult
  reviewStatus: ReviewStatus | null
}

export interface ConversationsApi {
  listForAgent(agentId: string): Promise<Conversation[]>
}
