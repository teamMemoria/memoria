import { describe, expect, it } from 'vitest'
import { presentCommunication } from './presenter'
import { assessment, check, cited, said, turn } from '../../test/assessmentData'

const turns = [
  turn(1, 'Customer', 'Thanks so much.'),
  turn(2, 'Agent', 'Happy to help! Anything else?'),
  turn(3, 'System action', 'Ticket closed.'),
]

describe('presentCommunication', () => {
  it('keeps only scored checks, most important first', () => {
    const data = assessment({
      checks: [
        check('ok'),
        check('open', { outcome: 'unresolved' }),
        check('na', { outcome: 'not-applicable' }),
        check('partial', { outcome: 'partial' }),
        check('breach', { outcome: 'breach' }),
      ],
    })

    expect(presentCommunication(data).checks.map((item) => item.id)).toEqual(['breach', 'ok', 'partial'])
  })

  it('lists each agent phrase once and leaves out other speakers and references', () => {
    const data = assessment({
      turns,
      checks: [
        check('courtesy', { citations: [said(2, 'Happy to help!'), said(1, 'Thanks so much.'), cited('Be polite.')] }),
        check('closing', { outcome: 'partial', citations: [said(2, 'Happy to help!'), said(2, 'Anything else?'), said(3, 'Ticket closed.', 'action')] }),
        check('ignored', { outcome: 'unresolved', citations: [said(2, 'Not counted')] }),
      ],
    })

    expect(presentCommunication(data).phrases.map((item) => item.quote)).toEqual(['Happy to help!', 'Anything else?'])
  })

  it('has no checks or phrases when there is no data', () => {
    expect(presentCommunication(assessment())).toEqual({ checks: [], phrases: [] })
  })
})
