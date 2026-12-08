import { act, fireEvent, screen, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { agent, deferred, manager, openApp, input } from '../test/TestSetup'
import type { ProgressApi, ProgressResponse } from '../types/progress'
import { progressFixture } from '../test/progressFixture'

function progress(
  api: ProgressApi | null = {
    progress: async (_user, selection) => progressFixture(selection),
  },
) {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-11-29T01:00:00Z'))
  return openApp({ path: '/agent/progress', progressApi: api })
}
function show() {
  fireEvent.click(screen.getByRole('button', { name: 'Show progress' }))
}
it('loads the Agent’s complete date selection immediately across topics', async () => {
  const read = vi.fn<ProgressApi['progress']>(async (_user, s) =>
    progressFixture(s),
  )
  progress({ progress: read })
  await screen.findByRole('heading', { name: 'Category comparison' })
  expect(screen.queryByRole('combobox', { name: 'Topic' })).toBeNull()
  expect(screen.queryByLabelText('Group by')).toBeNull()
  const row = within(
    screen.getByRole('table', { name: 'Category comparison' }),
  ).getByRole('row', { name: /Procedure/ })
  expect(row.textContent).toContain('+50.0 pp')
  expect(row.textContent).not.toMatch(/2026-11-|assessed/)
  expect(within(row).getByTitle(/2026-10-04.*2 cannot assess/)).toBeTruthy()
  expect(within(row).getByTitle(/2026-11-28/)).toBeTruthy()
  expect(screen.queryByText('View trend data')).toBeNull()
  expect(
    screen.getAllByRole('group', { name: /Daily .* pass rates/ }),
  ).toHaveLength(4)
  expect(screen.queryByText(/Synthetic dates/)).toBeNull()
  expect(read).toHaveBeenLastCalledWith(agent.id, {
    from: '2026-10-04',
    to: '2026-11-28',
  })
})
it('applies date edits together and prevents invalid requests', async () => {
  const read = vi.fn<ProgressApi['progress']>(async (_user, s) =>
    progressFixture(s),
  )
  progress({ progress: read })
  await screen.findByRole('heading', { name: 'Category comparison' })
  input('Start date', '2026-11-10')
  input('End date', '2026-11-20')
  expect(read).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByRole('button', { name: 'Show progress' }))
  await screen.findByRole('group', {
    name: 'Daily Procedure pass rates from 2026-11-10 to 2026-11-20',
  })
  expect(read).toHaveBeenLastCalledWith(agent.id, {
    from: '2026-11-10',
    to: '2026-11-20',
  })
  input('End date', '2026-11-09')
  expect(screen.getByRole('alert').textContent).toContain('on or after')
  expect(
    screen
      .getByRole('button', { name: 'Show progress' })
      .hasAttribute('disabled'),
  ).toBe(true)
})
it('shows the archived conversation scores without labelling them pass rates', async () => {
  progress({ progress: async (_user, selection) => {
    const data = progressFixture(selection)
    data.metricBasis = 'score'
    const procedure = data.comparisons[0]
    for (const result of [procedure.first!.result, procedure.last!.result]) {
      result.averageScore = result.passRate!
      result.scoredCalls = 2
      result.passRate = null
    }
    procedure.scoreChangePp = 50
    procedure.passRateChangePp = null
    return data
  } })
  await screen.findByRole('heading', { name: 'Daily scores' })
  expect(screen.queryByRole('heading', { name: 'Daily pass rates' })).toBeNull()
  const procedure = within(screen.getByRole('table', { name: 'Category comparison' }))
    .getByRole('row', { name: /Procedure/ })
  expect(procedure.textContent).toContain('+50.0 pp')
  expect(within(procedure).getAllByTitle(/2 scored conversations/)).toHaveLength(2)
})
it('discards a late response when a newer selection is applied', async () => {
  const old = deferred<ProgressResponse>()
  const read = vi
    .fn<ProgressApi['progress']>()
    .mockReturnValueOnce(old.promise)
    .mockImplementation(async (_user, s) => progressFixture(s))
  progress({ progress: read })
  await screen.findByLabelText('End date')
  input('End date', '2026-11-27')
  fireEvent.click(screen.getByRole('button', { name: 'Show progress' }))
  await screen.findByRole('group', {
    name: 'Daily Procedure pass rates from 2026-10-04 to 2026-11-27',
  })
  const stale = progressFixture()
  stale.comparisons[0].title = 'Stale category'
  await act(() => old.resolve(stale))
  expect(screen.queryByText('Stale category')).toBeNull()
})
it('retries failures without exposing private diagnostics', async () => {
  const read = vi
    .fn<ProgressApi['progress']>()
    .mockRejectedValueOnce(new Error('SQL private diagnostics'))
    .mockImplementation(async (_user, s) => progressFixture(s))
  progress({ progress: read })
  await screen.findByRole('heading', { name: 'Unable to load progress' })
  expect(screen.queryByText('SQL private diagnostics')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await screen.findByRole('heading', { name: 'Category comparison' })
})
it.each(['empty', 'cannot', 'one-day'] as const)(
  'handles %s without claiming zero improvement',
  async (kind) => {
    const data = progressFixture({ from: '2026-11-10', to: '2026-11-10' })
    if (kind !== 'one-day') {
      data.window.callCount = kind === 'empty' ? 0 : 4
      for (const p of data.window.points) {
        p.callCount = data.window.callCount
        p.hasResults = false
        p.criteria.forEach((c) => {
          c.passRate = null
          c.assessed = 0
          c.counts = {
            meetsCriteria: 0,
            needsReview: 0,
            cannotAssess: kind === 'cannot' ? 4 : 0,
          }
        })
      }
      data.comparisons.forEach((r) => {
        r.first = r.last = null
        r.passRateChangePp = null
      })
    }
    progress({ progress: async (_user, selection) =>
      selection.from === data.window.from && selection.to === data.window.to
        ? data : progressFixture(selection),
    })
    await screen.findByLabelText('Start date')
    input('Start date', '2026-11-10')
    input('End date', '2026-11-10')
    show()
    await screen.findByRole('group', { name: 'Daily Procedure pass rates from 2026-11-10 to 2026-11-10' })
    const table = screen.getByRole('table', { name: 'Category comparison' })
    expect(table.textContent).toContain('Not enough data to show change')
    expect(table.textContent).not.toContain('0.0 pp')
    expect(
      document.querySelectorAll('.progress-charts .recharts-line-curve'),
    ).toHaveLength(0)
    if (kind === 'one-day') expect(table.textContent).toContain('25.0%')
    else
      expect(
        document.querySelectorAll('.progress-charts .progress-point'),
      ).toHaveLength(0)
    if (kind === 'empty')
      expect(
        screen.getByRole('heading', {
          name: 'No conversations in this date range',
        }),
      ).toBeTruthy()
  },
)
it.each(['agent', 'dates'] as const)(
  'rejects data for mismatched %s',
  async (kind) => {
    progress({
      progress: async (_user, s) => {
        const d = progressFixture(s)
        if (kind === 'agent') d.agentId = 'other'
        if (kind === 'dates') d.window.to = '2026-12-01'
        return d
      },
    })
    await screen.findByRole('heading', { name: 'Unable to load progress' })
  },
)
it('shows an unconfigured provider', async () => {
  progress(null)
  await screen.findByRole('heading', { name: 'Progress unavailable' })
})
it('blocks Managers before protected reads', async () => {
  const read = vi.fn()
  openApp({
    as: manager,
    path: '/agent/progress',
    progressApi: { progress: read },
  })
  await screen.findByRole('heading', {
    name: 'Page unavailable for your role',
  })
  expect(read).not.toHaveBeenCalled()
})
