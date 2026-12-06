import { formatDate } from '../../lib/dates.js'
import type { ReviewRequest } from '../../types/callReview.js'
import type { AutomatedResult, Conversation, ReviewStatus } from '../../types/conversations.js'

export const automatedResultLabels = {
  'needs-review': 'Needs review',
  'meets-criteria': 'Meets criteria',
  'cannot-assess': 'Cannot assess',
  processing: 'Processing',
  unavailable: 'Assessment unavailable',
} as const satisfies Record<AutomatedResult, string>

export const reviewStatusLabels = {
  'feedback-ready': 'Feedback ready',
  'review-requested': 'Review requested',
  'review-complete': 'Review complete',
} as const satisfies Record<ReviewStatus, string>

export const conversationStatusLabels = {
  all: 'All statuses',
  ...reviewStatusLabels,
  processing: automatedResultLabels.processing,
  unavailable: automatedResultLabels.unavailable,
}

// The list status that matches an agent's review request.
export const reviewRequestStatuses = {
  requested: 'review-requested',
  complete: 'review-complete',
} as const satisfies Record<ReviewRequest['status'], ReviewStatus>
export type ConversationStatusFilter = keyof typeof conversationStatusLabels

export function formatConversationDate(date: string | null) {
  return formatDate(date, 'Date not recorded')
}

export function conversationDate(conversation: Conversation) {
  return conversation.date ?? conversation.syntheticDate ?? null
}

export function getAgentConversations(
  conversations: Conversation[],
  agentId: string,
) {
  return conversations
    .filter((conversation) => conversation.agentId === agentId)
    .sort((first, second) => (conversationDate(second) ?? '').localeCompare(conversationDate(first) ?? ''))
}

export function filterConversations(
  conversations: Conversation[],
  { query, status }: { query: string; status: ConversationStatusFilter },
) {
  const search = query.trim().toLowerCase()

  return conversations.filter((conversation) => {
    const statusMatches =
      status === 'all' ||
      ((status === 'processing' || status === 'unavailable')
        ? conversation.automatedResult === status
        : conversation.reviewStatus === status)
    const date = conversationDate(conversation)
    const searchableText = [
      conversation.id,
      conversation.sourceId,
      conversation.topic,
      conversation.agentName,
      date,
      formatConversationDate(date),
      automatedResultLabels[conversation.automatedResult],
      conversation.reviewStatus &&
        reviewStatusLabels[conversation.reviewStatus],
    ]
      .join(' ')
      .toLowerCase()

    return statusMatches && searchableText.includes(search)
  })
}

export function countConversationStatuses(conversations: Conversation[]) {
  const counts = {
    reviewComplete: 0,
    feedbackReady: 0,
    reviewRequested: 0,
    processing: 0,
  }

  for (const conversation of conversations) {
    if (conversation.automatedResult === 'processing') counts.processing += 1
    else if (conversation.reviewStatus === 'review-complete') {
      counts.reviewComplete += 1
    } else if (conversation.reviewStatus === 'review-requested') {
      counts.reviewRequested += 1
    } else if (conversation.reviewStatus === 'feedback-ready') {
      counts.feedbackReady += 1
    }
  }

  return counts
}
