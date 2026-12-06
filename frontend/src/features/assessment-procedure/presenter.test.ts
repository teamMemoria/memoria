import { describe, expect, it } from 'vitest'
import { presentProcedure } from './presenter'
import { assessment, check, finding, said, step, turn } from '../../test/assessmentData'

const turns = [
  turn(1, 'Customer', 'I cannot find my order.'),
  turn(2, 'Agent', 'Let me look that up for you.'),
  turn(3, 'System action', 'Order lookup opened.'),
  turn(4, 'Agent', 'Your order shipped today.'),
  turn(5, 'System action', 'Tracking link sent.'),
]

describe('presentProcedure', () => {
  it('features the most important check and selects the turns it cites', () => {
    const data = assessment({
      turns,
      checks: [
        check('ok', { citations: [said(4, 'shipped today')] }),
        check('critical', { critical: true, outcome: 'breach', citations: [said(2, 'look that up'), said(2, 'for you'), said(3, 'opened', 'action')] }),
      ],
    })

    const view = presentProcedure(data, undefined)

    expect(view.featured?.id).toBe('critical')
    expect(view.selected).toEqual([2, 3])
  })

  it('features a partial check with recorded turns in a simulation when nothing is critical', () => {
    const data = assessment({
      call: { assessmentSource: 'simulation' },
      turns,
      checks: [
        check('ok', { citations: [said(4, 'shipped today')] }),
        check('partial', { outcome: 'partial', citations: [said(2, 'look that up'), said(3, 'not in the record', 'action')] }),
      ],
    })

    const view = presentProcedure(data, undefined)

    expect(view.featured?.id).toBe('partial')
    // Only citations whose quote is in the recorded turn are linked.
    expect(view.linked.map((item) => item.number)).toEqual([2])
    expect(view.selected).toEqual([2])
  })

  it('keeps a deduction featured in a simulation even when a partial check exists', () => {
    const data = assessment({
      call: { assessmentSource: 'simulation' },
      turns,
      checks: [
        check('partial', { outcome: 'partial', citations: [said(2, 'look that up')] }),
        check('breach', { outcome: 'breach', citations: [said(4, 'shipped today')] }),
      ],
    })

    expect(presentProcedure(data, undefined).featured?.id).toBe('breach')
  })

  it('selects every turn when there are no checks', () => {
    const view = presentProcedure(assessment({ turns }), undefined)

    expect(view.featured).toBeUndefined()
    expect(view.linked).toEqual([])
    expect(view.selected).toEqual([1, 2, 3, 4, 5])
  })

  it('lists system actions and picks the active one, falling back to the first', () => {
    const data = assessment({ turns })

    expect(presentProcedure(data, undefined).actions.map((item) => item.number)).toEqual([3, 5])
    expect(presentProcedure(data, 5).activeTurn?.number).toBe(5)
    expect(presentProcedure(data, 4).activeTurn?.number).toBe(3)
  })

  it('collects procedure steps from every finding in order', () => {
    const data = assessment({
      findings: [
        finding('F1', [step('Verify identity', [1]), step('Look up order', [3])]),
        finding('F2', [step('Send tracking', [5])]),
      ],
    })

    expect(presentProcedure(data, undefined).steps.map((item) => item.label)).toEqual([
      'Verify identity',
      'Look up order',
      'Send tracking',
    ])
  })
})
