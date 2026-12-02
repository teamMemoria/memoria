import { useCallback, useState } from 'react'
import type { Viewer } from '../../types/viewer'
import type { ProgressApi, ProgressSelection } from '../../types/progress'
import { useResource } from '../../lib/useResource'
import {
  defaultSelection,
  presentProgress,
  validateSelection,
} from './presenter'

export function useProgress(viewer: Viewer, api: ProgressApi | null) {
  const [draft, setDraft] = useState(() => defaultSelection(new Date()))
  const [selection, setSelection] = useState<ProgressSelection | null>(null)
  const topicsRead = useCallback(
    () => api!.listTopics(viewer.id),
    [api, viewer.id],
  )
  const topics = useResource(api ? topicsRead : null)
  const read = useCallback(async () => {
    const result = await api!.progress(viewer.id, selection!)
    if (
      result.agentId !== viewer.id ||
      result.period !== 'day' ||
      result.window.from !== selection!.from ||
      result.window.to !== selection!.to ||
      result.topic.id !== selection!.topicId
    )
      throw new Error('Progress does not match the requested selection.')
    return presentProgress(result)
  }, [api, viewer.id, selection])
  const state = useResource(api && selection ? read : null)
  const validation = validateSelection(draft)
  function change<K extends keyof ProgressSelection>(
    key: K,
    value: ProgressSelection[K],
  ) {
    setDraft((current) => ({ ...current, [key]: value }))
  }
  function apply() {
    if (!validation) setSelection({ ...draft })
  }
  return {
    draft,
    topics,
    state,
    validation,
    change,
    apply,
    hasSelection: selection !== null,
  }
}
