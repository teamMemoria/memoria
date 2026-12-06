import { describe, expect, it } from 'vitest'
import type { RequestLink } from '../../types/callReview'
import { presentCompleteness } from './presenter'
import { assessment, check, turn } from '../../test/assessmentData'

function request(id: string, state: string, requestTurns: number[], responseTurns: number[]): RequestLink {
  return { id, text: id, state, requestTurns, responseTurns, limitations: [] }
}

const turns = [
  turn(1, 'Customer', 'Can you refund me?'),
  turn(2, 'Agent', 'Yes, refund approved.'),
  turn(3, 'Customer', 'And send a receipt?'),
  turn(4, 'Agent', 'I will send it later.'),
]

const requestLinks = [
  request('refund', 'answered', [1], [2]),
  request('receipt', 'promised', [3], [4]),
  request('silent', 'answered', [3], []),
]

describe('presentCompleteness', () => {
  it('groups requests by what happened to them', () => {
    const data = assessment({
      call: { requestLinks },
      turns,
      checks: [check('open', { outcome: 'unresolved' }), check('done')],
    })

    const view = presentCompleteness(data, undefined)

    expect(view.requests).toHaveLength(3)
    expect(view.promises.map((item) => item.id)).toEqual(['receipt'])
    // An answer only counts when a response turn is recorded.
    expect(view.answered.map((item) => item.id)).toEqual(['refund'])
    expect(view.unresolved.map((item) => item.id)).toEqual(['open'])
  })

  it('previews the turns of the selected request, defaulting to the first', () => {
    const data = assessment({ call: { requestLinks }, turns })

    expect(presentCompleteness(data, undefined).selected?.id).toBe('refund')
    expect(presentCompleteness(data, undefined).previewTurns.map((item) => item.number)).toEqual([1, 2])
    expect(presentCompleteness(data, 'receipt').previewTurns.map((item) => item.number)).toEqual([3, 4])
    expect(presentCompleteness(data, 'unknown').selected?.id).toBe('refund')
  })

  it('handles a call with no recorded requests', () => {
    const view = presentCompleteness(assessment({ turns }), undefined)

    expect(view.requests).toEqual([])
    expect(view.selected).toBeUndefined()
    expect(view.previewTurns).toEqual([])
  })
})
