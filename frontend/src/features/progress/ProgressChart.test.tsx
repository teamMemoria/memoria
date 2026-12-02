import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { progressFixture } from '../../test/progressFixture'
import { ProgressChart } from './ProgressChart'
import { presentProgress } from './presenter'
afterEach(cleanup)

it('leaves gaps for unassessed days and keeps true zero rates on the chart', () => {
  const data = progressFixture({ to: '2026-11-03' })
  data.window.points[2].criteria.forEach((c) => {
    if (c.assessed) c.passRate = 0
  })
  render(<ProgressChart view={presentProgress(data)} />)
  const chart = screen.getByRole('group', {
    name: /Daily Procedure pass rates/,
  })
  const procedure = chart.querySelector('.progress-series--procedure')!
  expect(procedure.querySelectorAll('polyline')).toHaveLength(0)
  const buttons = procedure.querySelectorAll('[role="button"]')
  expect(buttons).toHaveLength(2)
  expect(
    buttons[1]
      .querySelector('circle:not(.progress-point-target)')!
      .getAttribute('cy'),
  ).toBe('120')
  expect(buttons[1].getAttribute('aria-label')).toContain('0.0%')
})
it('connects consecutive days and exposes details on keyboard, focus and pointer', () => {
  const data = progressFixture({ to: '2026-11-02' })
  render(<ProgressChart view={presentProgress(data)} />)
  const chart = screen.getByRole('group', {
    name: /Daily Procedure pass rates/,
  })
  const line = chart.querySelector('.progress-series--procedure polyline')!
  expect(line.getAttribute('points')!.split(' ')).toHaveLength(2)
  const point = screen.getByRole('button', { name: /2026-11-01: Procedure/ })
  fireEvent.focus(point)
  expect(screen.getByRole('status').textContent).toContain('25.0%')
  const last = screen.getByRole('button', { name: /2026-11-02: Procedure/ })
  fireEvent.keyDown(last, { key: 'Enter' })
  expect(screen.getByRole('status').textContent).toContain('75.0%')
  fireEvent.click(point)
  expect(screen.getByRole('status').textContent).toContain('2026-11-01')
})

it('exposes all categories for a selected day and supports dense ranges without hundreds of tab stops', () => {
  const data = progressFixture({ from: '2024-01-01', to: '2024-12-31' })
  const first = data.window.points[0]
  first.criteria.forEach((c) => {
    c.passRate = 1
    c.assessed = 1
    c.counts = { meetsCriteria: 1, needsReview: 0, cannotAssess: 0 }
  })
  render(<ProgressChart view={presentProgress(data)} />)
  fireEvent.click(
    screen.getByRole('button', { name: /2024-01-01: Communication style/ }),
  )
  const details = screen.getByRole('status')
  for (const title of [
    'Procedure',
    'Answer support',
    'Completeness',
    'Communication style',
  ])
    expect(details.textContent).toContain(title)
  const select = screen.getByLabelText('Inspect day')
  fireEvent.change(select, { target: { value: '2024-10-10' } })
  expect(details.textContent).toContain('2024-10-10')
  expect(details.textContent).toContain('Unavailable')
  expect(
    document.querySelectorAll('.progress-charts [role="button"][tabindex="0"]'),
  ).toHaveLength(0)
})

it('separates equal category rates on aligned scales and labels unassessable categories', () => {
  const data = progressFixture({ to: '2026-11-02' })
  for (const point of data.window.points) {
    for (const criterion of point.criteria.slice(0, 3)) {
      criterion.passRate = 1
      criterion.assessed = 1
      criterion.counts = { meetsCriteria: 1, needsReview: 0, cannotAssess: 0 }
    }
  }
  render(<ProgressChart view={presentProgress(data)} />)
  const names = ['Procedure', 'Answer support', 'Completeness', 'Communication style']
  for (const name of names) {
    const chart = screen.getByRole('group', { name: `Daily ${name} pass rates from 2026-11-01 to 2026-11-02` })
    expect(chart.textContent).toContain('0%')
    expect(chart.textContent).toContain('50%')
    expect(chart.textContent).toContain('100%')
    expect(chart.textContent).toContain('2026-11-01')
    expect(chart.textContent).toContain('2026-11-02')
    if (name === 'Communication style') {
      expect(chart.closest('figure')!.textContent).toContain('No assessable results')
      expect(chart.querySelectorAll('[role="button"]')).toHaveLength(0)
    } else {
      expect(chart.querySelectorAll('.progress-series')).toHaveLength(1)
      expect(chart.querySelector('circle:not(.progress-point-target)')!.getAttribute('cy')).toBe('20')
    }
  }
  fireEvent.change(screen.getByLabelText('Inspect day'), { target: { value: '2026-11-01' } })
  expect(screen.getByRole('status').textContent).toContain('Communication style: Unavailable')
  expect(document.querySelectorAll('.progress-selected-day')).toHaveLength(4)
})
