import type { KnowledgeDraft, KnowledgeEntry } from '../../types/knowledge'
import { draftLayers, draftPresentation, draftTopic } from './draftPresentation'

export const queueTabs = {
  pending: 'Pending review',
  approved: 'Approved',
  flagged: 'Flagged',
  rejected: 'Rejected',
} as const

export type QueueTab = keyof typeof queueTabs

const tabForStatus = {
  draft: 'pending',
  approved: 'approved',
  disputed: 'flagged',
  stale: 'flagged',
  rejected: 'rejected',
} as const satisfies Record<KnowledgeEntry['status'], QueueTab>

export function queueTabFor(entry: KnowledgeDraft): QueueTab {
  // A draft with a possible conflict, or an answer that replaced an older one
  // and hasn't been kept or reverted yet, needs a Manager's attention.
  if (entry.status === 'draft' && entry.possibleConflicts?.length) return 'flagged'
  if (entry.status === 'approved' && entry.update) return 'flagged'
  return tabForStatus[entry.status]
}

export function isQueueTab(value: string | null): value is QueueTab {
  return value !== null && value in queueTabs
}

export function countQueueTabs(entries: KnowledgeDraft[]) {
  const counts: Record<QueueTab, number> = {
    pending: 0,
    approved: 0,
    flagged: 0,
    rejected: 0,
  }
  for (const entry of entries) counts[queueTabFor(entry)] += 1
  return counts
}

export function filterQueue(
  entries: KnowledgeDraft[],
  { tab, query }: { tab: QueueTab; query: string },
) {
  const search = query.trim().toLowerCase()
  return entries
    .filter((entry) => {
      if (queueTabFor(entry) !== tab) return false
      const { title, layer } = draftPresentation(entry.title, entry.layer)
      const layerLabel = layer === 'other' ? '' : draftLayers[layer]
      return [entry.id, entry.title, entry.question, entry.topic, title, draftTopic(entry.topic), layerLabel]
        .join(' ')
        .toLowerCase()
        .includes(search)
    })
    .sort((first, second) => second.updatedAt.localeCompare(first.updatedAt))
}
