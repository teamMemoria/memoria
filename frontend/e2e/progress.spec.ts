/** Browser integration through the real HTTP adapter and intercepted contracts.
 * The external local integration separately verifies real API/PostgreSQL reads.
 */
import { expect, test, type Page } from '@playwright/test'
import { progressFixture } from '../src/test/progressFixture'

const topic = { id: 7, name: 'Billing', sourceDataset: 'synthetic-progress' }
async function selectTopic(page: Page) {
  await page
    .getByRole('combobox', { name: 'Topic', exact: true })
    .selectOption('7')
  await page.getByRole('button', { name: 'Show progress' }).click()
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
  await page.route('**/api/agent/progress/topics', (route) =>
    route.fulfill({ json: [topic] }),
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
    return route.fulfill({
      json: progressFixture({
        from: params.get('from')!,
        to: params.get('to')!,
        topicId: Number(params.get('topicId')),
      }),
    })
  })
  await page.goto('/agent/progress')
  await expect(
    page.getByRole('heading', { name: 'Choose a topic to view progress' }),
  ).toBeVisible()
  expect(selections).toHaveLength(0)
  await expect(page.getByRole('option', { name: 'All topics' })).toHaveCount(0)
  await expect(page.getByLabel('Group by')).toHaveCount(0)
  await selectTopic(page)
  const row = page
    .getByRole('table', { name: 'Category comparison' })
    .getByRole('row', { name: /Procedure/ })
  await expect(row).toContainText('+50.0 pp')
  await expect(row).toContainText('2026-11-01')
  await expect(row).toContainText('2026-11-28')
  await expect(page.getByText('View trend data', { exact: true })).toHaveCount(
    0,
  )
  await expect(
    page.getByRole('group', { name: /Daily .* pass rates/ }),
  ).toHaveCount(4)
  const point = page.getByRole('button', { name: /2026-11-01: Procedure/ })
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
    page.getByText('2026-11-10 to 2026-11-20', { exact: true }),
  ).toBeVisible()
  expect(selections.at(-1)!.get('topicId')).toBe('7')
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
            topicId: 7,
          }),
        })
  })
  await page.goto('/agent/progress')
  await page
    .getByRole('combobox', { name: 'Topic', exact: true })
    .selectOption('7')
  await page.getByRole('button', { name: 'Show progress' }).click()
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
  await page.getByLabel('End date', { exact: true }).fill('2026-10-31')
  await expect(page.getByRole('alert')).toContainText('on or after')
  await expect(
    page.getByRole('button', { name: 'Show progress' }),
  ).toBeDisabled()
  expect(requests).toBe(successful)
  await page.getByLabel('End date', { exact: true }).fill('2026-11-01')
  await page.getByRole('button', { name: 'Show progress' }).click()
  await expect(
    page.getByText('2026-11-01 to 2026-11-01', { exact: true }),
  ).toBeVisible()
  const row = page
    .getByRole('table', { name: 'Category comparison' })
    .getByRole('row', { name: /Procedure/ })
  await expect(row).toContainText('25.0%')
  await expect(row).toContainText('Not enough data to show change')
  await expect(page.locator('.progress-charts polyline')).toHaveCount(0)
})

test('keeps date controls inside their periods across window sizes', async ({
  page,
}, testInfo) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.route('**/api/agent/progress/timeline?*', (route) =>
    route.fulfill({ json: progressFixture() }),
  )
  await page.goto('/agent/progress')
  await selectTopic(page)

  // Include both sides of the old 600/1000px breakpoints and the reported
  // 1003x854 window, with the sidebar closed and open. Individual controls
  // must fit their panels, not just the whole page.
  const widths = [
    320, 375, 430, 599, 600, 601, 640, 700, 800, 999, 1000, 1001, 1003, 1050,
    1100, 1200, 1280, 1440, 1600,
  ]
  for (const expanded of [false, true]) {
    if (expanded) {
      await page.keyboard.press('Tab')
      await page
        .getByRole('link', { name: 'Memoria home', exact: true })
        .focus()
      await expect(
        page.getByRole('link', { name: 'Memoria home', exact: true }),
      ).toHaveAttribute('aria-expanded', 'true')
    }
    for (const width of widths) {
      await page.setViewportSize({ width, height: 854 })
      const violations = await page
        .locator('.progress-date-ranges fieldset')
        .evaluateAll((periods) => {
          const problems: string[] = []
          for (const period of periods) {
            const box = period.getBoundingClientRect()
            const style = getComputedStyle(period)
            const inputs = [...period.querySelectorAll('input')]
            for (const input of inputs) {
              const rect = input.getBoundingClientRect()
              if (
                rect.left < box.left + parseFloat(style.paddingLeft) - 1 ||
                rect.right > box.right - parseFloat(style.paddingRight) + 1 ||
                rect.bottom > box.bottom - parseFloat(style.paddingBottom) + 1
              )
                problems.push(`${input.id} overflows its period`)
            }
            const [start, end] = inputs.map((input) =>
              input.getBoundingClientRect(),
            )
            if (
              Math.min(start.right, end.right) -
                Math.max(start.left, end.left) >
                1 &&
              Math.min(start.bottom, end.bottom) -
                Math.max(start.top, end.top) >
                1
            )
              problems.push('start and end date controls overlap')
          }
          return problems
        })
      expect(
        violations,
        `Date controls at ${width}×854, sidebar ${expanded ? 'open' : 'closed'}`,
      ).toEqual([])
      if (width === 1003 && !expanded)
        await page.screenshot({
          path: testInfo.outputPath('date-fields-1003.png'),
          fullPage: true,
        })
    }
  }
})

test('inspects coincident categories by pointer/touch and any day in a 366-day range', async ({
  page,
}, testInfo) => {
  await page.route('**/api/agent/progress/timeline?*', (route) => {
    const params = new URL(route.request().url()).searchParams
    const data = progressFixture({
      from: params.get('from')!,
      to: params.get('to')!,
      topicId: 7,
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
  await selectTopic(page)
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
    if (testInfo.project.name.includes('mobile')) await point.tap()
    else await point.click()
    await expect(point).toHaveAttribute('aria-pressed', 'true')
    await expect(detail).toContainText(`${name}: 100.0%`)
  }
  await expect(page.locator('.progress-selected-day')).toHaveCount(4)
  const picker = page.getByRole('combobox', {
    name: 'Inspect day',
    exact: true,
  })
  await picker.selectOption('2024-10-10')
  await expect(detail).toContainText('2024-10-10')
  await expect(detail).toContainText('Unavailable')
  await picker.selectOption('2024-12-31')
  await expect(detail).toContainText('2024-12-31')
  await expect(detail).toContainText('75.0%')
  await expect(
    page.locator('.progress-charts [role="button"][tabindex="0"]'),
  ).toHaveCount(0)
})

test('keeps chart axis labels readable on narrow screens', async ({ page }) => {
  await page.route('**/api/agent/progress/timeline?*', (route) =>
    route.fulfill({ json: progressFixture() }),
  )
  await page.goto('/agent/progress')
  await selectTopic(page)
  for (const width of [320, 412, 1003]) {
    await page.setViewportSize({ width, height: 854 })
    const sizes = await page
      .locator('.progress-charts text')
      .evaluateAll((labels) =>
        labels.map((label) => {
          const matrix = (label as SVGGraphicsElement).getScreenCTM()!
          return (
            parseFloat(getComputedStyle(label).fontSize) *
            Math.hypot(matrix.a, matrix.b)
          )
        }),
      )
    expect(
      Math.min(...sizes),
      `Chart label size at ${width}px`,
    ).toBeGreaterThanOrEqual(12)
    const boxes = await page.locator('.progress-charts svg[role="group"]').evaluateAll((charts) =>
      charts.map((chart) => {
        const { left, right, top, bottom, width, height } = chart.getBoundingClientRect()
        return { left, right, top, bottom, width, height }
      }),
    )
    expect(boxes).toHaveLength(4)
    for (let i = 0; i < boxes.length; i++) {
      expect(boxes[i].left).toBeCloseTo(boxes[0].left)
      expect(boxes[i].right).toBeCloseTo(boxes[0].right)
      expect(boxes[i].height).toBeLessThanOrEqual(boxes[i].width / 4)
      if (i > 0) expect(boxes[i].top).toBeGreaterThan(boxes[i - 1].bottom)
    }
    await expect(page.getByRole('group', { name: /Daily Communication style pass rates/ })).toHaveAccessibleDescription('No assessable results')
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true)
  }
})

test('keeps category captions and empty states visible while all plots scroll together', async ({ page }) => {
  await page.route('**/api/agent/progress/timeline?*', (route) => route.fulfill({ json: progressFixture() }))
  await page.setViewportSize({ width: 320, height: 854 })
  await page.goto('/agent/progress')
  await selectTopic(page)
  const viewport = page.getByRole('region', { name: 'Scrollable daily category charts' })
  for (const atEnd of [false, true]) {
    await viewport.evaluate((element, end) => { element.scrollLeft = end ? element.scrollWidth : 0 }, atEnd)
    const clipped = await viewport.evaluate((element) => {
      const viewport = element.getBoundingClientRect()
      return [...element.querySelectorAll('figcaption strong, .progress-chart-empty-note')]
        .filter((label) => {
          const range = document.createRange()
          range.selectNodeContents(label)
          const box = range.getBoundingClientRect()
          return box.left < viewport.left - 1 || box.right > viewport.right + 1
        }).map((label) => label.textContent)
    })
    expect(clipped).toEqual([])
    const empty = page.getByText('No assessable results', { exact: true })
    const box = await empty.boundingBox()
    const viewportBox = await viewport.boundingBox()
    expect(box!.x).toBeGreaterThanOrEqual(viewportBox!.x)
    expect(box!.x + box!.width).toBeLessThanOrEqual(viewportBox!.x + viewportBox!.width)
  }
})

test('selects the clicked day in dense consecutive equal-rate data', async ({ page }, testInfo) => {
  await page.route('**/api/agent/progress/timeline?*', (route) => {
    const params = new URL(route.request().url()).searchParams
    const data = progressFixture({ from: params.get('from')!, to: params.get('to')!, topicId: 7 })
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
  await selectTopic(page)
  const point = page.getByRole('button', { name: /2024-01-10: Procedure/ })
  if (testInfo.project.name.includes('mobile')) await point.tap({ timeout: 3000 })
  else await point.click({ timeout: 3000 })
  await expect(point).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('combobox', { name: 'Inspect day', exact: true })).toHaveValue('2024-01-10')
})
