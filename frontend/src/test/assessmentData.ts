import type { AssessmentData } from '../features/assessment-shared/assessment'
import type {
  CallFinding,
  CallReview,
  CanonicalCitation,
  ScoringCheck,
  TranscriptTurn,
} from '../types/callReview'

// Small hand-built inputs for presenter unit tests. Presenters only read the
// fields set here, so a full CallReview fixture is not needed.

export function turn(number: number, speaker: TranscriptTurn['speaker'], text: string): TranscriptTurn {
  return { number, speaker, text, time: null }
}

export function said(turnId: number, quote: string, eventKind: 'message' | 'action' = 'message'): CanonicalCitation {
  return {
    kind: 'conversation',
    conversation_id: 'C1',
    transcript_version: 'v1',
    turn_id: turnId,
    event_kind: eventKind,
    quote,
  }
}

export function cited(quote: string): CanonicalCitation {
  return {
    kind: 'reference',
    reference_id: 'K1',
    reference_version: '1',
    section_id: 's1',
    quote,
  }
}

export function check(id: string, overrides: Partial<ScoringCheck> = {}): ScoringCheck {
  return {
    id,
    ruleId: `rule-${id}`,
    requirement: `Requirement ${id}`,
    outcome: 'supported',
    earned: 1,
    maximum: 1,
    explanation: `Explanation ${id}.`,
    advice: '',
    citations: [],
    critical: false,
    ...overrides,
  }
}

export function step(label: string, turnNumbers: number[]): CallFinding['procedureSteps'][number] {
  return { label, status: 'observed', turnNumbers, note: null }
}

export function finding(id: string, procedureSteps: CallFinding['procedureSteps']): CallFinding {
  return {
    id,
    title: id,
    criterionId: 'procedure',
    explanation: '',
    suggestion: '',
    evidenceTurnNumbers: [],
    referenceId: null,
    referenceStep: null,
    procedureSteps,
  }
}

export function assessment(
  parts: Partial<Omit<AssessmentData, 'call'>> & { call?: Partial<CallReview> } = {},
): AssessmentData {
  const { call, ...rest } = parts
  return {
    call: { ...call } as CallReview,
    criterion: undefined,
    findings: [],
    checks: [],
    turns: [],
    missingTurns: [],
    references: [],
    referenceIds: [],
    ...rest,
  }
}
