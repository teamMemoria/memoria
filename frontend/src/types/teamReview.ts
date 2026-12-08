import type { AuditResult, CallReview, ManagerCallApi, ReviewRequest } from './callReview.js'
import type { Conversation } from './conversations.js'

export type FlaggedFeedback = ReviewRequest & { findingTitle: string }

// A team conversation as Managers see it, with the agent's flag if any.
export type TeamConversation = Conversation & { flag: FlaggedFeedback | null }

export type ManagerDecision = NonNullable<CallReview['decision']>
export type DecisionInput = Pick<ManagerDecision, 'outcome' | 'reason' | 'feedback'> & {
  // What the finding's result should have been. Sent only for a corrected decision.
  reviewedResult?: AuditResult
}

export interface TeamReviewApi extends ManagerCallApi {
  listForManager(managerId: string): Promise<TeamConversation[]>
  saveDecision(
    managerId: string,
    conversationId: string,
    findingId: string,
    decision: DecisionInput,
  ): Promise<ManagerDecision>
}
