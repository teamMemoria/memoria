/** Browser integration through the real HTTP adapter and intercepted contracts.
 * The external local integration separately verifies real API/PostgreSQL reads.
 */
import { expect, test, type Page } from '@playwright/test'
import { progressFixture } from '../src/test/progressFixture'

const defaultRange = { from: '2026-10-04', to: '2026-11-28' }

async function applyDates(page: Page) {
  await page.getByRole('button', { name: 'Show progress' }).click()
  await waitForProgress(page)
}

async function waitForProgress(page: Page) {
  await expect(
    page.getByRole('heading', { name: 'Category comparison' }),
  ).toBeVisible()
}
test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-11-29T12:00:00Z'))
  await page.addInitScript(() =>
    localStorage.setItem('memoria.demoProfile', 'agent-alex-morgan'),
  )
  await page.route('**/api/viewer', (route) =>
    route.fulfill({
      json: {
        id: 'agent-alex-morgan',
        displayName: 'Alex Morgan',
        role: 'agent',
      },
    }),
  )
})
test('shows four aligned daily category charts, accessible point details and first/last change', async ({
  page,
}, testInfo) => {
  const selections: URLSearchParams[] = []
  await page.route('**/api/agent/progress/timeline?*', (route) => {
    const params = new URL(route.request().url()).searchParams
    selections.push(params)
    expect(route.request().headers()['x-dev-user']).toBe('agent-alex-morgan')
    const data = progressFixture({
      from: params.get('from')!,
      to: params.get('to')!,
    })
    // Genuine zero on an assessed day, surrounded by the fixture's missing days.
    const last = data.comparisons.find((row) => row.id === 'completeness')!.last!
    Object.assign(last.result, {
      counts: { meetsCriteria: 0, needsReview: 4, cannotAssess: 0 },
      passRate: 0,
    })
    return route.fulfill({ json: data })
  })
  await page.goto('/agent/progress')
  await waitForProgress(page)
  expect(new Set(selections.map((params) => params.toString()))).toEqual(
    new Set([new URLSearchParams(defaultRange).toString()]),
  )
  await expect(page.getByRole('combobox', { name: 'Topic', exact: true })).toHaveCount(0)
  await expect(page.getByLabel('Group by')).toHaveCount(0)
  const row = page
    .getByRole('table', { name: 'Category comparison' })
    .getByRole('row', { name: /Procedure/ })
  await expect(row).toContainText('+50.0 pp')
  await expect(row).toContainText('25.0%')
  await expect(row).toContainText('75.0%')
  await expect(row).not.toContainText(/2026-11-|assessed/)
  await expect(page.getByText('View trend data', { exact: true })).toHaveCount(
    0,
  )
  await expect(
    page.getByRole('group', { name: /Daily .* pass rates/ }),
  ).toHaveCount(4)
  const procedure = page.getByRole('group', { name: /Daily Procedure pass rates/ })
  await expect(procedure.locator('.recharts-line-curve')).toHaveAttribute(
    'd',
    /^M[^ML]+L[^ML]+$/,
  )
  await expect(procedure.getByRole('button')).toHaveCount(2)
  const completeness = page.getByRole('group', { name: /Daily Completeness pass rates/ })
  await expect(completeness.getByRole('button', { name: /2026-11-28: Completeness, 0.0%/ })).toBeVisible()
  await expect(completeness.getByRole('button', { name: /2026-11-02/ })).toHaveCount(0)
  await expect(page.getByRole('group', { name: /Daily Communication style pass rates/ }).getByRole('button')).toHaveCount(0)
  const point = page.getByRole('button', { name: /2026-10-04: Procedure/ })
  await point.focus()
  await point.press('Enter')
  await expect(page.getByRole('status')).toContainText('25.0%')
  await expect(page.getByRole('status')).toContainText('4 conversations')
  if (testInfo.project.name.includes('mobile')) await point.tap()
  else await point.click()
  await page.screenshot({
    path: testInfo.outputPath('daily-progress.png'),
    fullPage: true,
  })
  const requests = selections.length
  await page.getByLabel('Start date', { exact: true }).fill('2026-11-10')
  await page.getByLabel('End date', { exact: true }).fill('2026-11-20')
  expect(selections).toHaveLength(requests)
  await page.getByRole('button', { name: 'Show progress' }).click()
  await expect(
    page.getByRole('group', {
      name: 'Daily Procedure pass rates from 2026-11-10 to 2026-11-20',
    }),
  ).toBeVisible()
  expect(selections.at(-1)!.has('topicId')).toBe(false)
  expect(selections.at(-1)!.get('agentId')).toBeNull()
  expect(selections.at(-1)!.has('period')).toBe(false)
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true)
})
test('recovers failed requests, validates dates and displays one-day rates without change', async ({
  page,
}) => {
  let requests = 0,
    unavailable = true
  await page.route('**/api/agent/progress/timeline?*', (route) => {
    requests++
    const p = new URL(route.request().url()).searchParams
    return unavailable
      ? route.fulfill({ status: 503, body: 'private diagnostics' })
      : route.fulfill({
          json: progressFixture({
            from: p.get('from')!,
            to: p.get('to')!,
          }),
        })
  })
  await page.goto('/agent/progress')
  await expect(
    page.getByRole('heading', { name: 'Unable to load progress' }),
  ).toBeVisible()
  await expect(page.getByText('private diagnostics')).toHaveCount(0)
  unavailable = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(
    page.getByRole('heading', { name: 'Category comparison' }),
  ).toBeVisible()
  const successful = requests
  await page.getByLabel('Start date', { exact: true }).fill('2026-11-01')
  await page.getByLabel('End date', { exact: true }).fill('2026-10-31')
  await expect(page.getByRole('alert')).toContainText('on or after')
  await expect(
    page.getByRole('button', { name: 'Show progress' }),
  ).toBeDisabled()
  expect(requests).toBe(successful)
  await page.getByLabel('End date', { exact: true }).fill('2026-11-01')
  await page.getByRole('button', { name: 'Show progress' }).click()
  await expect(
    page.getByRole('group', {
      name: 'Daily Procedure pass rates from 2026-11-01 to 2026-11-01',
    }),
  ).toBeVisible()
  const row = page
    .getByRole('table', { name: 'Category comparison' })
    .getByRole('row', { name: /Procedure/ })
  await expect(row).toContainText('25.0%')
  await expect(row).toContainText('Not enough data to show change')
  await expect(
    page.locator('.progress-charts .recharts-line-curve'),
  ).toHaveCount(0)
})

test('keeps the filters within the viewport and fits the desktop dashboard on one screen', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.route('**/api/agent/progress/timeline?*', (route) =>
    route.fulfill({ json: progressFixture(defaultRange) }),
  )
  await page.goto('/agent/progress')
  await waitForProgress(page)

  const form = page.getByRole('form', { name: 'Progress filters' })
  for (const expanded of [false, true]) {
    if (expanded) {
      await page.keyboard.press('Tab')
      const logo = page.getByRole('link', { name: 'Memoria home' })
      await logo.focus()
      await expect(logo).toHaveAttribute('aria-expanded', 'true')
    }
    for (const width of [320, 375, 450, 700, 800, 801, 1003, 1280, 1440, 1920]) {
      await page.setViewportSize({ width, height: 800 })
      expect(
        await form.evaluate((element) => {
          const workspace = element.closest('main')!
          const frame = workspace.getBoundingClientRect()
          const padding = getComputedStyle(workspace)
          const left = frame.left + parseFloat(padding.paddingLeft)
          const right = frame.right - parseFloat(padding.paddingRight)
          for (const panel of workspace.querySelectorAll(
            '.progress-filters, .progress-charts, .progress-table-scroll',
          )) {
            const box = panel.getBoundingClientRect()
            if (Math.abs(box.left - left) > 1 || Math.abs(box.right - right) > 1)
              return false
          }
          const bounds = element.getBoundingClientRect()
          return [...element.querySelectorAll('input, button')].every(
            (control) => {
              const box = control.getBoundingClientRect()
              return (
                box.left >= bounds.left - 1 && box.right <= bounds.right + 1
              )
            },
          )
        }),
        `Controls at ${width}px, sidebar ${expanded ? 'open' : 'closed'}`,
      ).toBe(true)
    }
  }

  await page.getByRole('heading', { name: 'My progress' }).click()
  await page.setViewportSize({ width: 1280, height: 800 })
  const bottoms = await form.locator('input, button').evaluateAll((controls) =>
    controls.map((control) => control.getBoundingClientRect().bottom),
  )
  expect(Math.max(...bottoms) - Math.min(...bottoms)).toBeLessThanOrEqual(1)
  await expect(page.locator('.progress-charts')).toHaveCSS('grid-template-columns', /^\S+px \S+px$/)
  await page.evaluate(() => scrollTo(0, 0))
  await expect(page.getByRole('table', { name: 'Category comparison' })).toBeInViewport({ ratio: 1 })
})

test('inspects coincident categories by pointer/touch and any day in a 366-day range', async ({
  page,
}, testInfo) => {
  await page.route('**/api/agent/progress/timeline?*', (route) => {
    const params = new URL(route.request().url()).searchParams
    const data = progressFixture({
      from: params.get('from')!,
      to: params.get('to')!,
    })
    const first = data.window.points[0]
    first.criteria.forEach((c) => {
      c.passRate = 1
      c.assessed = 1
      c.counts = { meetsCriteria: 1, needsReview: 0, cannotAssess: 0 }
    })
    return route.fulfill({ json: data })
  })
  await page.goto('/agent/progress')
  await page.getByLabel('Start date', { exact: true }).fill('2024-01-01')
  await page.getByLabel('End date', { exact: true }).fill('2024-12-31')
  await applyDates(page)
  // Equal rates must remain independently selectable in every category plot.
  const detail = page.getByRole('status')
  for (const name of [
    'Procedure',
    'Answer support',
    'Completeness',
    'Communication style',
  ]) {
    const chart = page.getByRole('group', {
      name: `Daily ${name} pass rates from 2024-01-01 to 2024-12-31`,
    })
    const point = chart.getByRole('button', { name: `2024-01-01: ${name}`, exact: false })
    const hitArea = point.locator('rect')
    if (testInfo.project.name.includes('mobile')) await hitArea.tap()
    else {
      // Hover must keep the same hit target available for the ensuing click.
      const target = await hitArea.elementHandle()
      await hitArea.hover()
      await expect(page.locator('.progress-point-tooltip')).toBeVisible()
      expect(await target.evaluate((element) => element.isConnected)).toBe(true)
      await hitArea.click()
    }
    await expect(point).toHaveAttribute('aria-pressed', 'true')
    await expect(detail).toContainText(`${name}: 100.0%`)
  }
  await expect(page.locator('.progress-selected-day')).toHaveCount(4)
  const picker = page.getByRole('combobox', {
    name: 'Inspect day',
    exact: true,
  })
  await picker.click()
  await page.getByRole('option', { name: '2024-10-10', exact: true }).click()
  await expect(detail).toContainText('2024-10-10')
  await expect(detail).toContainText('Unavailable')
  await picker.click()
  await page.getByRole('option', { name: '2024-12-31', exact: true }).click()
  await expect(detail).toContainText('2024-12-31')
  await expect(detail).toContainText('75.0%')
  await picker.press('Enter')
  await page.getByRole('option', { name: 'Choose a day', exact: true }).click()
  await expect(page.locator('.progress-selected-day')).toHaveCount(0)
  await expect(
    page.locator('.progress-charts [role="button"][tabindex="0"]'),
  ).toHaveCount(0)
})

test('stacks readable charts and fits the page width on mobile', async ({
  page,
}) => {
  await page.route('**/api/agent/progress/timeline?*', (route) =>
    route.fulfill({ json: progressFixture(defaultRange) }),
  )
  await page.goto('/agent/progress')
  await waitForProgress(page)
  for (const width of [320, 412, 780]) {
    await page.setViewportSize({ width, height: 854 })
    await expect(page.locator('.progress-charts')).toHaveCSS('grid-template-columns', /^\S+px$/)
    const ticks = page.locator('.progress-plot .recharts-cartesian-axis-tick-value')
    await expect.poll(() => ticks.evaluateAll((labels) =>
      labels.length > 0 && labels.every((label) => parseFloat(getComputedStyle(label).fontSize) >= 12),
    )).toBe(true)
    await expect(
      page.getByRole('group', { name: /Daily Communication style pass rates/ }),
    ).toHaveAccessibleDescription('No assessable results')
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true)
  }
})

test('keeps captions fixed and scrolls dense date ranges together', async ({
  page,
}) => {
  await page.route('**/api/agent/progress/timeline?*', (route) =>
    route.fulfill({
      json: progressFixture({ from: '2024-01-01', to: '2024-12-31' }),
    }),
  )
  await page.setViewportSize({ width: 320, height: 854 })
  await page.goto('/agent/progress')
  await page.getByLabel('Start date', { exact: true }).fill('2024-01-01')
  await page.getByLabel('End date', { exact: true }).fill('2024-12-31')
  await applyDates(page)
  const plots = page.locator('.progress-plot-scroll')
  const caption = page.locator('.progress-charts figcaption').first()
  const before = await caption.boundingBox()
  await plots.first().evaluate((element) => {
    element.scrollLeft = 100
  })
  await expect
    .poll(() =>
      plots.evaluateAll((elements) =>
        elements.map((element) => Math.round(element.scrollLeft)),
      ),
    )
    .toEqual([100, 100, 100])
  expect((await caption.boundingBox())!.x).toBeCloseTo(before!.x)
})

test('selects the clicked day in dense consecutive equal-rate data', async ({ page }, testInfo) => {
  await page.route('**/api/agent/progress/timeline?*', (route) => {
    const params = new URL(route.request().url()).searchParams
    const data = progressFixture({ from: params.get('from')!, to: params.get('to')! })
    for (const point of data.window.points) {
      point.criteria.forEach((c) => {
        c.passRate = 1
        c.assessed = 1
        c.counts = { meetsCriteria: 1, needsReview: 0, cannotAssess: 0 }
      })
    }
    return route.fulfill({ json: data })
  })
  await page.goto('/agent/progress')
  await page.getByLabel('Start date', { exact: true }).fill('2024-01-01')
  await page.getByLabel('End date', { exact: true }).fill('2024-12-31')
  await applyDates(page)
  const point = page.getByRole('button', { name: /2024-01-10: Procedure/ })
  if (testInfo.project.name.includes('mobile')) await point.tap({ timeout: 3000 })
  else await point.click({ timeout: 3000 })
  await expect(point).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('combobox', { name: 'Inspect day', exact: true })).toHaveText('2024-01-10')
})
