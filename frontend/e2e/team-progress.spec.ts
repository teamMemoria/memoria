import { expect, test } from '@playwright/test'
import { progressFixture } from '../src/test/progressFixture'

test('shows team trends first and keeps the dates when filtering by agent', async ({ page }) => {
  const manager = { id: 'manager-maya-chen', displayName: 'Maya Chen', role: 'manager' }
  const sam = { id: 'agent-sam-rivera', name: 'Sam Rivera' }
  const requests: URLSearchParams[] = []
  await page.clock.setFixedTime(new Date('2026-11-29T12:00:00Z'))
  await page.addInitScript((id) => localStorage.setItem('memoria.demoProfile', id), manager.id)
  await page.route('**/api/viewer', (route) => route.fulfill({ json: manager }))
  await page.route('**/api/manager/conversations', (route) => route.fulfill({ json: [] }))
  await page.route('**/api/manager/progress/agents', (route) =>
    route.fulfill({ json: [{ id: 'agent-alex-morgan', name: 'Alex Morgan' }, sam] }),
  )
  await page.route('**/api/manager/progress/timeline?*', (route) => {
    expect(route.request().headers()['x-dev-user']).toBe(manager.id)
    const params = new URL(route.request().url()).searchParams
    requests.push(params)
    const agentId = params.get('agentId')
    const { period, dateBasis, metricBasis, comparisons, window } = progressFixture({
      from: params.get('from')!,
      to: params.get('to')!,
    })
    if (agentId === null) {
      window.callCount *= 2
      window.points.forEach((point) => { point.callCount *= 2 })
    }
    return route.fulfill({ json: { agentId, period, dateBasis, metricBasis, comparisons, window } })
  })

  await page.goto('/manager/conversations')
  await page.getByRole('link', { name: 'Team progress' }).click()
  await expect(page.getByRole('heading', { name: 'Team progress' })).toBeVisible()
  const filter = page.getByRole('combobox', { name: 'Agent' })
  await expect(filter).toHaveText('All agents')
  await expect(page.getByText('16 conversations', { exact: true })).toBeVisible()
  expect(requests.at(-1)!.has('agentId')).toBe(false)
  const procedure = page.getByRole('group', { name: /Daily Procedure pass rates/ })
  await expect(procedure.locator('.recharts-line-curve')).toHaveAttribute('d', /L/)

  await page.getByLabel('Start date').fill('2026-11-10')
  await page.getByLabel('End date').fill('2026-11-20')
  await page.getByRole('button', { name: 'Show progress' }).click()
  await expect(procedure).toHaveAccessibleName('Daily Procedure pass rates from 2026-11-10 to 2026-11-20')
  await filter.click()
  await page.getByRole('option', { name: sam.name }).click()
  await expect(filter).toHaveText(sam.name)
  await expect(page.getByText('8 conversations', { exact: true })).toBeVisible()
  expect(Object.fromEntries(requests.at(-1)!)).toEqual({
    from: '2026-11-10', to: '2026-11-20', agentId: sam.id,
  })

  await filter.click()
  await page.getByRole('option', { name: 'All agents' }).click()
  await expect(page.getByText('16 conversations', { exact: true })).toBeVisible()
  expect(Object.fromEntries(requests.at(-1)!)).toEqual({ from: '2026-11-10', to: '2026-11-20' })
})
