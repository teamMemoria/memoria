import { conversationFilters } from '../lib/workspaceSearch'
import { AssessmentState } from '../components/AssessmentState'
import { ResourceNotice } from '../components/ResourceNotice'
import { ConversationMetadata } from '../components/ConversationMetadata'
import { pilotLabel } from '../types/callReview'
import { screens } from '../features/assessment-shared/screens'
import { decisionOutcomes } from '../types/callReview'
import { useEffect, useRef } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { BackLink } from '../components/BackLink'
import { Panel, StatusLabel } from '../components/controls'
import { Icon } from '../components/Icon'
import { useCallReview } from '../lib/useCallReview'
import type {
  CallApi,
  CallReview,
  CriterionId,
  ManagerCallApi,
} from '../types/callReview'
import type { NarrationLoader } from '../types/callReview'
import type { Viewer } from '../types/viewer'
import { AssessmentNavigation } from '../features/assessment-shared/AssessmentNavigation'
import { EvidenceSheet } from '../features/assessment-shared/EvidenceSheet'
import {
  assessmentData,
  categories,
} from '../features/assessment-shared/assessment'
import '../features/assessment-shared/assessment.css'
import '../features/assessment-shared/shadcn.css'

export function AssessmentRoute({
  viewer,
  api,
  managerApi,
}: {
  viewer: Viewer
  api: CallApi | null
  managerApi: ManagerCallApi | null
}) {
  const { conversationId = '', category = '' } = useParams()
  const voiceApi = viewer.role === 'agent' ? api : managerApi
  const loadNarration: NarrationLoader = (turn, voice, signal) => {
    if (!voiceApi?.getNarration) return Promise.reject(new Error('Natural voice unavailable.'))
    return voiceApi.getNarration(viewer.id, conversationId, turn, voice, signal)
  }
  const state = useCallReview(
    viewer.role === 'agent' ? api : null,
    viewer.id,
    conversationId,
    viewer.role === 'manager' ? managerApi : null,
  )
  if (!categories.some((item) => item.id === category))
    return (
      <Panel title="Assessment unavailable">
        <p>Unknown category.</p>
      </Panel>
    )
  if (state.status !== 'ready')
    return (
      <ResourceNotice state={state} loading="Loading assessment…" errorTitle="Unable to load assessment"
        unavailableTitle="Conversation unavailable" unavailable="This conversation is not available in your workspace." />
    )
  return (
    <AssessmentContent
      key={`${viewer.id}-${state.call.id}-${category}`}
      call={state.call}
      role={viewer.role}
      category={category as CriterionId}
      loadNarration={voiceApi?.getNarration ? loadNarration : undefined}
    />
  )
}

function AssessmentContent({
  loadNarration,
  call,
  role,
  category,
}: {
  call: CallReview
  role: Viewer['role']
  loadNarration?: NarrationLoader
  category: CriterionId
}) {
  const [params, setParams] = useSearchParams()
  const trigger = useRef<HTMLElement | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const simulation = call.assessmentSource === 'simulation'
  const base = `/${role}/conversations/${encodeURIComponent(call.id)}`
  const sourceId = call.sourceId ?? call.assessmentVersion?.sourceId
  const backParams = conversationFilters(params)
  const search = backParams.size ? `?${backParams}` : ''
  // The evidence sheet's state lives in the URL (evidence, section, reference,
  // check, transcript), so a shared link or the back button opens the same view.
  const turns = [
    ...new Set(
      (params.get('evidence') ?? '')
        .split(',')
        .filter(Boolean)
        .map(Number)
        .filter((number) => Number.isSafeInteger(number) && number > 0),
    ),
  ]
  const section =
    params.has('section') && /^\d+$/.test(params.get('section')!)
      ? Number(params.get('section'))
      : null
  const selection = {
    turns,
    section,
    referenceId: params.get('reference'),
    full: params.get('transcript') === 'full',
    checkId: params.get('check'),
  }
  const open =
    params.has('evidence') || params.has('reference') || params.has('check') || selection.full
  const initiallyOpen = useRef(open)
  // Move focus to the heading on arrival, unless the page opened straight into
  // the evidence sheet, which handles its own focus.
  useEffect(() => {
    window.scrollTo(0, 0)
    if (!initiallyOpen.current) heading.current?.focus({ preventScroll: true })
  }, [])

  function openEvidence(
    numbers: number[],
    referenceId?: string | null,
    step?: number | null,
    checkId?: string,
  ) {
    // Remember what opened the sheet so focus can go back there when it closes.
    const active = document.activeElement
    if (!open && active instanceof HTMLElement) trigger.current = active
    const next = new URLSearchParams(backParams)
    next.set('evidence', numbers.join(','))
    if (referenceId) next.set('reference', referenceId)
    if (step != null) next.set('section', String(step))
    if (checkId) next.set('check', checkId)
    setParams(next)
  }
  const data = assessmentData(call, category)
  const categoryTitle = categories.find((item) => item.id === category)!.title
  const hasBreach = data.checks.some((check) => check.outcome === 'breach')
  const attention = hasBreach || (!simulation && data.criterion?.result === 'needs-review')
  const Screen = screens[category]
  return (
    <div className="assessment-page">
      <BackLink className="detail-back" to={`${base}${search}`}>
        {sourceId ? `ABCD ${sourceId}` : `Call ${call.id}`}
      </BackLink>
      <header className="assessment-heading">
        <div className="assessment-intro">
          <h1 ref={heading} tabIndex={-1}>
            {categoryTitle}
          </h1>
          {!simulation && pilotLabel(call) && <p className="metadata-line">{pilotLabel(call)}</p>}
          <ConversationMetadata call={call} sourceId={sourceId} />
        </div>
        <button
          className="transcript-shortcut inline-center"
          onClick={(event) => {
            trigger.current = event.currentTarget
            const next = new URLSearchParams(backParams)
            next.set('transcript', 'full')
            setParams(next)
          }}
        >
          <Icon name="document" />
          Full transcript
        </button>
      </header>
      <AssessmentNavigation
        metric={category}
        base={base}
        search={search}
        call={call}
      />
      <AssessmentState call={call}>
        <div
          className={`metric-content ${simulation ? 'metric-content--simulation' : ''} ${attention ? 'metric-content--attention' : ''}`}
        >
          <Screen data={data} onOpen={openEvidence} loadNarration={loadNarration} />
        </div>
      </AssessmentState>
      {!simulation && <section className="assessment-actions" aria-label="Review actions">
        {data.findings.map((finding) => (
          <Link
            className="source-link inline-center"
            key={finding.id}
            to={`${base}/findings/${encodeURIComponent(finding.id)}${search}`}
          >
            {role === 'manager'
              ? 'Review decision'
              : 'Add context or request review'}
            : {finding.title}
          </Link>
        ))}
        {role === 'agent' && !data.findings.length && (
          <Link className="source-link inline-center" to={`${base}/transcript${search}`}>
            Transcript and Agent context
          </Link>
        )}
        {call.decision && (
          <Panel title="Manager decision">
            <StatusLabel
              tone={
                call.decision.outcome === 'confirmed'
                  ? 'attention'
                  : call.decision.outcome === 'cannot-assess'
                    ? 'neutral'
                    : 'positive'
              }
            >
              {decisionOutcomes[call.decision.outcome].label}
            </StatusLabel>
            <p>{call.decision.reason}</p>
            <p>{call.decision.feedback}</p>
            <p className="metadata-line">
              <span>{call.decision.managerName}</span>
              <span>{call.decision.decidedAt}</span>
            </p>
            <p>
              The Manager decision is separate from this automatic assessment.
            </p>
          </Panel>
        )}
      </section>}
      <EvidenceSheet
        call={call}
        categoryTitle={categoryTitle}
        referenceIds={data.referenceIds}
        checks={data.checks}
        onSelectTurn={(number) => openEvidence([number])}
        selection={selection}
        open={open}
        onClose={() => setParams(backParams)}
        onFullTranscript={() => {
          const next = new URLSearchParams(params)
          next.set('transcript', 'full')
          setParams(next)
        }}
        restoreFocus={() => {
          (trigger.current?.isConnected ? trigger.current : heading.current)?.focus()
        }}
      />
    </div>
  )
}
