import { act, fireEvent, screen, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { agent, deferred, manager, openApp, input } from './TestSetup'
import type { ProgressApi, ProgressResponse } from '../types/progress'
import { progressFixture } from '../test/progressFixture'

const topics = [
  { id: 7, name: 'Billing', sourceDataset: 'synthetic-progress' },
  { id: 8, name: 'Account', sourceDataset: 'synthetic-progress' },
]
function progress(
  api: ProgressApi | null = {
    listTopics: async () => topics,
    progress: async (_user, selection) => progressFixture(selection),
  },
) {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-11-29T01:00:00Z'))
  return openApp({ path: '/agent/progress', progressApi: api })
}
async function show() {
  await screen.findByRole('option', { name: 'Billing (synthetic-progress)' })
  fireEvent.change(screen.getByLabelText('Topic', { exact: true }), {
    target: { value: '7' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Show progress' }))
}
it('requires an explicit topic and shows four aligned daily category charts and first/last category table', async () => {
  const read = vi.fn<ProgressApi['progress']>(async (_user, s) =>
    progressFixture(s),
  )
  progress({ listTopics: async () => topics, progress: read })
  await screen.findByRole('heading', {
    name: 'Choose a topic to view progress',
  })
  expect(read).not.toHaveBeenCalled()
  expect(screen.queryByRole('option', { name: 'All topics' })).toBeNull()
  expect(screen.queryByLabelText('Group by')).toBeNull()
  await show()
  await screen.findByRole('heading', { name: 'Category comparison' })
  const row = within(
    screen.getByRole('table', { name: 'Category comparison' }),
  ).getByRole('row', { name: /Procedure/ })
  expect(row.textContent).toContain('+50.0 pp')
  expect(row.textContent).toContain('2026-11-01')
  expect(row.textContent).toContain('2026-11-28')
  expect(row.textContent).toContain('2 cannot assess')
  expect(screen.queryByText('View trend data')).toBeNull()
  expect(
    screen.getAllByRole('group', { name: /Daily .* pass rates/ }),
  ).toHaveLength(4)
  expect(screen.getByText(/Synthetic dates/).textContent).toContain('UTC')
  expect(read).toHaveBeenLastCalledWith(agent.id, {
    from: '2026-11-01',
    to: '2026-11-28',
    topicId: 7,
  })
  const point = screen.getByRole('button', { name: /2026-11-01: Procedure/ })
  fireEvent.focus(point)
  expect(screen.getByRole('status').textContent).toContain('25.0%')
  expect(screen.getByRole('status').textContent).toContain('4 conversations')
})
it('applies date/topic edits together and prevents invalid requests', async () => {
  const read = vi.fn<ProgressApi['progress']>(async (_user, s) =>
    progressFixture(s),
  )
  progress({ listTopics: async () => topics, progress: read })
  await show()
  await screen.findByRole('heading', { name: 'Category comparison' })
  input('Start date', '2026-11-10')
  input('End date', '2026-11-20')
  fireEvent.change(screen.getByLabelText('Topic', { exact: true }), {
    target: { value: '8' },
  })
  expect(read).toHaveBeenCalledTimes(1)
  fireEvent.click(screen.getByRole('button', { name: 'Show progress' }))
  await screen.findByText('2026-11-10 to 2026-11-20')
  expect(read).toHaveBeenLastCalledWith(agent.id, {
    from: '2026-11-10',
    to: '2026-11-20',
    topicId: 8,
  })
  input('End date', '2026-11-09')
  expect(screen.getByRole('alert').textContent).toContain('on or after')
  expect(
    screen
      .getByRole('button', { name: 'Show progress' })
      .hasAttribute('disabled'),
  ).toBe(true)
})
it('discards a late response when a newer selection is applied', async () => {
  const old = deferred<ProgressResponse>()
  const read = vi
    .fn<ProgressApi['progress']>()
    .mockReturnValueOnce(old.promise)
    .mockImplementation(async (_user, s) => progressFixture(s))
  progress({ listTopics: async () => topics, progress: read })
  await show()
  input('End date', '2026-11-27')
  fireEvent.click(screen.getByRole('button', { name: 'Show progress' }))
  await screen.findByText('2026-11-01 to 2026-11-27')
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
  progress({ listTopics: async () => topics, progress: read })
  await show()
  await screen.findByRole('heading', { name: 'Unable to load progress' })
  expect(screen.queryByText('SQL private diagnostics')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await screen.findByRole('heading', { name: 'Category comparison' })
})
it('recovers topic loading and handles an empty topic catalogue', async () => {
  const listTopics = vi
    .fn<ProgressApi['listTopics']>()
    .mockRejectedValueOnce(Error())
    .mockResolvedValueOnce([])
  const read = vi.fn()
  progress({ listTopics, progress: read })
  await screen.findByRole('heading', { name: 'Topics unavailable' })
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await screen.findByRole('heading', { name: 'No topics available' })
  expect(read).not.toHaveBeenCalled()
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
    progress({ listTopics: async () => topics, progress: async () => data })
    await screen.findByRole('option', { name: 'Billing (synthetic-progress)' })
    input('Start date', '2026-11-10')
    input('End date', '2026-11-10')
    await show()
    await screen.findByRole('heading', { name: 'Category comparison' })
    const table = screen.getByRole('table', { name: 'Category comparison' })
    expect(table.textContent).toContain('Not enough data to show change')
    expect(table.textContent).not.toContain('0.0 pp')
    expect(document.querySelectorAll('.progress-charts polyline')).toHaveLength(
      0,
    )
    if (kind === 'one-day') expect(table.textContent).toContain('25.0%')
    else
      expect(document.querySelectorAll('.progress-charts circle')).toHaveLength(
        0,
      )
    if (kind === 'empty')
      expect(
        screen.getByRole('heading', {
          name: 'No conversations in this date range',
        }),
      ).toBeTruthy()
  },
)
it.each(['agent', 'topic', 'dates'] as const)(
  'rejects data for mismatched %s',
  async (kind) => {
    progress({
      listTopics: async () => topics,
      progress: async (_user, s) => {
        const d = progressFixture(s)
        if (kind === 'agent') d.agentId = 'other'
        if (kind === 'topic') d.topic.id = 9
        if (kind === 'dates') d.window.to = '2026-12-01'
        return d
      },
    })
    await show()
    await screen.findByRole('heading', { name: 'Unable to load progress' })
  },
)
it('shows an unconfigured provider', async () => {
  progress(null)
  await screen.findByRole('heading', { name: 'Progress unavailable' })
})
it('blocks Managers before protected reads', async () => {
  const read = vi.fn(),
    listTopics = vi.fn()
  openApp({
    as: manager,
    path: '/agent/progress',
    progressApi: { progress: read, listTopics },
  })
  await screen.findByRole('heading', {
    name: 'Page unavailable for your role',
  })
  expect(read).not.toHaveBeenCalled()
  expect(listTopics).not.toHaveBeenCalled()
})
