import type { TeamConversation } from '../../types/teamReview'
import {
  conversationStatusLabels,
  filterConversations,
  type ConversationStatusFilter,
} from '../conversations/conversations'

// Managers land on flagged feedback first.
export const defaultQueueStatus = 'review-requested'

export function queueStatusFrom(value: string | null): ConversationStatusFilter {
  return value !== null && value in conversationStatusLabels
    ? (value as ConversationStatusFilter)
    : defaultQueueStatus
}

export function filterTeamConversations(
  conversations: TeamConversation[],
  { query, status }: { query: string; status: ConversationStatusFilter },
) {
  const search = query.trim().toLowerCase()
  const byStatus = filterConversations(conversations, { query: '', status })
  return (byStatus as TeamConversation[])
    .filter((conversation) =>
      [
        conversation.id,
        conversation.sourceId,
        conversation.topic,
        conversation.agentName,
        conversation.flag?.reason,
        conversation.flag?.findingTitle,
      ]
        .join(' ')
        .toLowerCase()
        .includes(search),
    )
    .sort((first, second) =>
      (second.flag?.requestedAt ?? second.date ?? '').localeCompare(
        first.flag?.requestedAt ?? first.date ?? '',
      ),
    )
}

export function findingReviewPath(conversation: TeamConversation, search = '') {
  return conversation.flag
    ? `/manager/conversations/${encodeURIComponent(conversation.id)}/findings/${encodeURIComponent(conversation.flag.findingId)}${search}`
    : null
}
