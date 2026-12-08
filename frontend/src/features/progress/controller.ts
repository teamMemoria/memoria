import { useCallback, useState } from 'react'
import type { Viewer } from '../../types/viewer'
import type {
  ManagerProgressApi,
  ProgressApi,
  ProgressSelection,
} from '../../types/progress'
import { useResource } from '../../lib/useResource'
import { defaultSelection, validateSelection } from './dateSelection'
import { presentProgress } from './presenter'

export function useProgress(
  viewer: Viewer,
  api: ProgressApi | null,
  managerApi: ManagerProgressApi | null,
) {
  const team = viewer.role === 'manager'
  const available = team ? managerApi !== null : api !== null
  const [draft, setDraft] = useState(() => defaultSelection(new Date()))
  const [selection, setSelection] = useState(draft)
  const [agentId, selectAgent] = useState<string | null>(null)
  const readAgents = useCallback(
    () => managerApi!.agents(viewer.id),
    [managerApi, viewer.id],
  )
  const agents = useResource(team && managerApi ? readAgents : null)
  const read = useCallback(async () => {
    const result = team
      ? await managerApi!.progress(viewer.id, selection, agentId)
      : await api!.progress(viewer.id, selection)
    if (
      result.agentId !== (team ? agentId : viewer.id) ||
      result.period !== 'day' ||
      result.window.from !== selection.from ||
      result.window.to !== selection.to ||
      (!team && (!('topic' in result) || result.topic !== null)) ||
      result.dateBasis !== 'conversation'
    )
      throw new Error('Progress does not match the requested selection.')
    return presentProgress(result)
  }, [team, api, managerApi, viewer.id, selection, agentId])
  const state = useResource(available ? read : null)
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
    available,
    agents,
    agentId,
    selectAgent,
    draft,
    state,
    validation,
    change,
    apply,
  }
}
