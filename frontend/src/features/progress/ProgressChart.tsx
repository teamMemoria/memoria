import { useId, useMemo, useState, useSyncExternalStore } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
  YAxis,
} from 'recharts'
import { MemoriaSelectField } from '../../components/ui/select'
import type { ProgressView } from './presenter'

const wideProgress = '(min-width: 1440px)'
const isWideProgress = () => window.matchMedia(wideProgress).matches

function subscribeToProgressWidth(onChange: () => void) {
  const media = window.matchMedia(wideProgress)
  media.addEventListener('change', onChange)
  return () => media.removeEventListener('change', onChange)
}

const shortDate = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
})
const formatDate = (date: string) =>
  shortDate.format(new Date(date + 'T00:00:00Z'))
type Day = ProgressView['days'][number]
type Result = Day['criteria'][number]
type Inspection = { day: Day; category?: Result['id'] }

const conversationCount = (count: number) =>
  `${count} ${count === 1 ? 'conversation' : 'conversations'}`

function ProgressDot({
  cx,
  cy,
  payload,
  width,
  inspectedDate,
  selectedDate,
  wide,
  onHover,
  onSelect,
}: {
  cx?: number
  cy?: number
  payload?: { day: Day; result?: Result }
  width: number
  inspectedDate?: string
  selectedDate?: string
  wide: boolean
  onHover: (inspection: Inspection) => void
  onSelect: (inspection: Inspection) => void
}) {
  if (cx == null || cy == null || payload?.result?.value == null) return null
  const { day, result } = payload
  const inspection = { day, category: result.id }
  return (
    <g
      className="progress-point"
      role="button"
      tabIndex={-1}
      aria-label={`${day.date}: ${result.title}, ${result.rate}, ${result.sample}, ${conversationCount(day.callCount)}`}
      aria-pressed={selectedDate === day.date}
      onMouseEnter={() => onHover(inspection)}
      onFocus={() => onSelect(inspection)}
      onClick={() => onSelect(inspection)}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onSelect(inspection)
        }
      }}
    >
      <rect
        x={cx - width / 2}
        y={cy - 10}
        width={width}
        height={20}
        fill="transparent"
      />
      <circle
        cx={cx}
        cy={cy}
        r={(wide ? 5 : 4) + (inspectedDate === day.date ? 1.5 : 0)}
        pointerEvents="none"
      />
    </g>
  )
}

export function ProgressChart({ view }: { view: ProgressView }) {
  const id = useId()
  const wide = useSyncExternalStore(subscribeToProgressWidth, isWideProgress)
  const axisStyle = {
    tick: {
      fontSize: wide ? 16 : 13,
      fontWeight: 500,
      fill: 'var(--color-text)',
    },
    tickLine: false,
    interval: 0,
  }
  const [selected, setSelected] = useState<Inspection | null>(null)
  const [hovered, setHovered] = useState<Inspection | null>(null)
  const inspection = hovered ?? selected
  const inspected = inspection?.day
  const inspectedResult = inspected?.criteria.find(
    (result) => result.id === inspection?.category,
  )
  const last = view.days.length - 1
  const ticks = [...new Set([0, Math.floor(last / 2), last])]
  const series = useMemo(
    () =>
      view.rows.map((category) => ({
        category,
        points: view.days.map((day) => ({
          day,
          result: day.criteria.find((result) => result.id === category.id),
        })),
      })),
    [view],
  )
  // Keep adjacent points selectable even for a full year of daily results.
  const hitWidth = Math.min(24, Math.max(2, 160 / view.days.length))
  const plotWidth =
    view.days.length > 60 ? hitWidth * view.days.length + 82 : undefined

  return (
    <section className="progress-trends" aria-labelledby={id}>
      <div className="progress-trends-header">
        <div>
          <h2 id={id}>Daily {view.metric}s</h2>
          <p className="progress-call-count">{conversationCount(view.callCount)}</p>
        </div>
        <MemoriaSelectField
          id={`${id}-day`}
          label="Inspect day"
          showLabel
          value={selected?.day.date ?? 'none'}
          onValueChange={(date) => {
            const day = view.days.find((item) => item.date === date)
            setHovered(null)
            setSelected(day ? { day } : null)
          }}
          options={[
            ['none', 'Choose a day'],
            ...view.days.map((day) => [day.date, day.date] as const),
          ]}
        />
        {inspection && !inspection.category && (
          <div
            className="progress-tooltip progress-day-tooltip"
            aria-hidden="true"
          >
            <strong>{formatDate(inspection.day.date)}</strong>
            {inspection.day.criteria.map((result) => (
              <span key={result.id}>
                {result.title} · {result.rate} · {result.sample}
              </span>
            ))}
          </div>
        )}
      </div>

      <div
        className="progress-charts"
        onScrollCapture={(event) => {
          const source = event.target as HTMLElement
          if (!source.classList.contains('progress-plot-scroll')) return
          for (const plot of event.currentTarget.querySelectorAll(
            '.progress-plot-scroll',
          )) {
            if (Math.abs(plot.scrollLeft - source.scrollLeft) >= 1)
              plot.scrollLeft = source.scrollLeft
          }
        }}
      >
        {series.map(({ category, points }) => {
          const hasResults = points.some(({ result }) => result?.value != null)
          return (
            <figure
              key={category.id}
              className={`progress-series--${category.id}`}
              role="group"
              aria-label={`Daily ${category.title} ${view.metric}s from ${view.from} to ${view.to}`}
              aria-describedby={
                hasResults ? undefined : `${id}-${category.id}-empty`
              }
              onMouseLeave={() => setHovered(null)}
            >
              <figcaption>{category.title}</figcaption>
              {hasResults ? (
                <div className="progress-plot progress-plot-scroll">
                  <ResponsiveContainer minWidth={plotWidth}>
                    <LineChart
                      data={points}
                      margin={{ top: 7, right: 14, bottom: 0, left: 0 }}
                      accessibilityLayer={false}
                    >
                      <CartesianGrid
                        vertical={false}
                        shapeRendering="crispEdges"
                        stroke="var(--color-table-border)"
                      />
                      <XAxis
                        dataKey="day.index"
                        type="number"
                        domain={[-0.5, last + 0.5]}
                        ticks={ticks}
                        {...axisStyle}
                        padding={{ left: 13, right: 13 }}
                        tickFormatter={(index: number) =>
                          formatDate(view.days[index].date)
                        }
                        axisLine={false}
                        tickMargin={6}
                        height={wide ? 30 : 24}
                      />
                      <YAxis
                        domain={[0, 1]}
                        ticks={[0, 0.25, 0.5, 0.75, 1]}
                        {...axisStyle}
                        tickFormatter={(value: number) => `${value * 100}%`}
                        axisLine={false}
                        width={wide ? 56 : 46}
                      />
                      {inspected && (
                        <ReferenceLine
                          className="progress-selected-day"
                          x={inspected.index}
                          stroke="var(--color-muted)"
                          strokeDasharray="3 3"
                        />
                      )}
                      <Line
                        dataKey="result.value"
                        type="linear"
                        connectNulls
                        isAnimationActive={false}
                        stroke="var(--progress-series)"
                        strokeWidth={3}
                        strokeLinejoin="round"
                        activeDot={false}
                        dot={
                          <ProgressDot
                            wide={wide}
                            width={hitWidth}
                            inspectedDate={inspected?.date}
                            selectedDate={selected?.day.date}
                            onHover={setHovered}
                            onSelect={setSelected}
                          />
                        }
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div
                  className="progress-chart-empty-note"
                  id={`${id}-${category.id}-empty`}
                >
                  No assessable results
                </div>
              )}
              {inspected && inspectedResult?.id === category.id && (
                <div
                  className="progress-tooltip progress-point-tooltip"
                  aria-hidden="true"
                >
                  <strong>{formatDate(inspected.date)}</strong>
                  <span>{inspectedResult.rate} {view.metric}</span>
                  <span>{inspectedResult.sample}</span>
                </div>
              )}
            </figure>
          )
        })}
      </div>
      <div className="sr-only" role="status">
        {selected && (
          <>
            {selected.day.date} · {conversationCount(selected.day.callCount)}.{' '}
            {selected.day.criteria
              .map(
                (result) =>
                  `${result.title}: ${result.rate}. ${result.sample}.`,
              )
              .join(' ')}
          </>
        )}
      </div>
    </section>
  )
}
