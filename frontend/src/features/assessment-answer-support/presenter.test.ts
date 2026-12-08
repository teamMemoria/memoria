import { describe, expect, it } from 'vitest'
import { answerEvidencePreview, presentAnswer } from './presenter'
import { assessment, check, cited, said } from '../../test/assessmentData'

const recoveryEmail = 'Ensure claims that the recovery email was sent match the recorded outcome'

describe('answerEvidencePreview', () => {
  it('shows the first sentence of the first conversation quote', () => {
    const preview = answerEvidencePreview(check('a', {
      citations: [cited('Reference text.'), said(2, '  Your refund is approved. It takes five days. ')],
    }))

    expect(preview).toBe('Your refund is approved.')
  })

  it('falls back to the explanation when no conversation quote exists', () => {
    const preview = answerEvidencePreview(check('a', {
      explanation: 'The agent cited no evidence. A reference was missing.',
      citations: [cited('Reference text.')],
    }))

    expect(preview).toBe('The agent cited no evidence.')
  })
})

describe('presentAnswer', () => {
  it('features the selected check, or the most important one by default', () => {
    const data = assessment({
      checks: [check('ok'), check('critical', { critical: true, outcome: 'unresolved' })],
    })

    expect(presentAnswer(data, null).featured?.id).toBe('critical')
    expect(presentAnswer(data, 'ok').featured?.id).toBe('ok')
    expect(presentAnswer(data, 'missing').featured?.id).toBe('critical')
  })

  it('puts scored and critical checks first and the rest after', () => {
    const data = assessment({
      checks: [
        check('open', { outcome: 'unresolved' }),
        check('na', { outcome: 'not-applicable' }),
        check('partial', { outcome: 'partial' }),
        check('critical', { critical: true, outcome: 'unresolved' }),
      ],
    })

    const view = presentAnswer(data, null)

    expect(view.primary.map((item) => item.id)).toEqual(['critical', 'partial'])
    expect(view.remaining.map((item) => item.id)).toEqual(['open', 'na'])
  })

  it('counts each kind of evidence and shows the latest system record', () => {
    const data = assessment({
      checks: [check('a', {
        citations: [
          said(2, 'I sent the email.'),
          said(4, 'Email queued.', 'action'),
          said(6, 'Email delivered.', 'action'),
          cited('Recovery emails are sent within a minute.'),
        ],
      })],
    })

    expect(presentAnswer(data, null).sources).toEqual([
      { title: 'Conversation evidence', count: 1, detail: 'I sent the email.' },
      { title: 'Reference', count: 1, detail: 'Recovery emails are sent within a minute.' },
      { title: 'System record', count: 2, detail: 'Email delivered.' },
    ])
  })

  it('says when evidence of a kind is missing', () => {
    const data = assessment({ checks: [check('a')] })

    expect(presentAnswer(data, null).sources.map((source) => [source.count, source.detail])).toEqual([
      [0, 'Statement evidence unavailable'],
      [0, 'No eligible reference supplied'],
      [0, 'Independent action evidence unavailable'],
    ])
  })

  it('marks a recovery email claim backed only by a planned send as unverified', () => {
    const planned = check('a', {
      requirement: recoveryEmail,
      explanation: 'The email was sent.',
      citations: [said(3, 'A link will be sent.', 'action')],
    })
    const done = check('a', {
      requirement: recoveryEmail,
      explanation: 'The email was sent.',
      citations: [said(3, 'Recovery email sent.', 'action')],
    })

    expect(presentAnswer(assessment({ checks: [planned] }), null).summary)
      .toBe('The cited system record describes a planned send. Completion is unverified.')
    expect(presentAnswer(assessment({ checks: [done] }), null).summary).toBe('The email was sent.')
  })

  it('has nothing to show when there are no checks', () => {
    const view = presentAnswer(assessment(), null)

    expect(view.featured).toBeUndefined()
    expect(view.sources).toEqual([])
    expect(view.summary).toBeUndefined()
  })
})
