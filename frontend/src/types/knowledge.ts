export type KnowledgeEntry = {
  id: string
  title: string
  topic: string
  kind: 'procedure' | 'knowledge'
  status: 'approved' | 'draft' | 'disputed' | 'stale' | 'rejected'
  availableToAgentIds: string[]
  version: string
  approvedAt: string | null
  approvedBy: string | null
  effectiveAt: string | null
  lastConfirmedAt: string | null
  owner: string | null
  source: { title: string; url: string | null } | null
  paragraphs: string[]
  steps: { number: number; text: string }[]
}

export interface ApprovedKnowledgeApi {
  listForAgent(agentId: string): Promise<KnowledgeEntry[]>
  getForAgent(agentId: string, entryId: string): Promise<KnowledgeEntry | null>
}

export function canReadKnowledge(entry: KnowledgeEntry, agentId: string) {
  return (
    entry.status === 'approved' && entry.availableToAgentIds.includes(agentId)
  )
}

export type ConversationPassage = {
  conversationId: string
  sourceKey?: string
  turnNumber: number
  speaker: 'Agent' | 'Customer' | 'System action'
  text: string
}

export type KnowledgeDecision = {
  outcome: 'approved' | 'rejected'
  reason: string | null
  managerName: string
  decidedAt: string
}

// An approved answer an import replaced because the calls changed. Shown on
// the new answer until a Manager keeps or reverts it.
export type KnowledgeUpdateNotice = {
  replacedDraftId: string
  replacedTitle: string
  replacedAnswer: string
  callsChangedAt: string
  support: number
  total: number
}

// A knowledge entry as Managers see it in the review queue.
export type KnowledgeDraft = KnowledgeEntry & {
  question?: string | null
  layer?: 'layer1' | 'layer2' | null
  sourceConversationIds: string[]
  updatedAt: string
  passages: ConversationPassage[]
  // The authoritative source a Manager must check before approving.
  verificationReference: { title: string; url: string } | null
  approvalReference?: { title: string; url: string } | null
  decision: KnowledgeDecision | null
  possibleConflicts?: { id: string; status: string; explanation: string }[]
  canAttachVerification?: boolean
  authoredPolicyVersion?: string | null
  duplicateOfId?: string | null
  update?: KnowledgeUpdateNotice | null
}

export type KnowledgeReviewDetail = {
  entry: KnowledgeDraft
  // Knowledge permission, supplied by the backend; separate from call review.
  canDecide: boolean
  canEdit?: boolean
}

export type KnowledgeDraftContent = {
  title: string
  question: string
  guidance: string
}

export interface KnowledgeReviewApi {
  // Transport capability, separate from the Manager permission returned by the server.
  decisionsAvailable?: boolean
  editDraft?(
    managerId: string,
    entryId: string,
    content: KnowledgeDraftContent & { version: string },
  ): Promise<KnowledgeDraft>
  attachVerification?(
    managerId: string,
    entryId: string,
    reference: { title: string; url: string; quote: string; version: string },
  ): Promise<KnowledgeDraft>
  listForManager(managerId: string): Promise<KnowledgeDraft[]>
  getForManager(
    managerId: string,
    entryId: string,
  ): Promise<KnowledgeReviewDetail | null>
  approve(
    managerId: string,
    entryId: string,
    verifiedReferenceUrl: string | null,
    version?: string,
    authoredPolicyVersion?: string,
  ): Promise<KnowledgeDraft>
  reject(
    managerId: string,
    entryId: string,
    reason: string,
    version?: string,
  ): Promise<KnowledgeDraft>
  unapprove(managerId: string, entryId: string, version: string): Promise<KnowledgeDraft>
  reviewUpdate?(
    managerId: string,
    entryId: string,
    choice: 'keep' | 'revert',
    version: string,
  ): Promise<KnowledgeDraft>
}

export function canDecideKnowledge(entry: KnowledgeDraft) {
  return entry.status !== 'approved' && entry.status !== 'rejected'
}
