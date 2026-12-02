import { useId, useState } from 'react'
import type { ProgressView } from './presenter'
import { SelectField } from '../../components/controls'

export function ProgressChart({ view }: { view: ProgressView }) {
  const titleId = useId(),
    detailId = useId()
  const [active, setActive] = useState<string | null>(null)
  const selectedDay = view.days.find((day) => day.date === active)
  // Keep adjacent days' hit areas separate even in a 366-day timeline.
  const targetWidth = Math.min(24, 720 / view.days.length)
  return (
    <section className="progress-trends" aria-labelledby={titleId}>
      <h2 id={titleId}>Pass rates over time</h2>
      <p className="progress-note">
        Each category uses the same dates and 0–100% scale. Each point combines
        assessed findings from conversations on that UTC day. Gaps mean no
        assessed findings. Select a point or choose a day below to inspect all
        four categories.
      </p>
      <p className="progress-chart-context">
        <strong>{view.range}</strong>
        <span>{view.sample}</span>
      </p>
      <div
        className="progress-chart-viewport"
        role="region"
        aria-label="Scrollable daily category charts"
        tabIndex={0}
      >
        <div className="progress-charts">
          {view.series.map((series) => (
            <figure key={series.id}>
              <figcaption className={`progress-series--${series.id}`}>
                <strong>{series.title}</strong>
                {series.segments.length === 0 && (
                  <span
                    className="progress-chart-empty-note"
                    id={`${detailId}-${series.id}-empty`}
                  >
                    No assessable results
                  </span>
                )}
              </figcaption>
              <svg
                viewBox="0 0 800 180"
                role="group"
                aria-roledescription="line chart"
                aria-label={`Daily ${series.title} pass rates from ${view.from} to ${view.to}`}
                aria-describedby={
                  series.segments.length === 0
                    ? `${detailId}-${series.id}-empty`
                    : undefined
                }
              >
                {[0, 0.5, 1].map((rate) => (
                  <g key={rate} className="progress-grid">
                    <line
                      x1="60"
                      x2="780"
                      y1={120 - 100 * rate}
                      y2={120 - 100 * rate}
                    />
                    <text x="50" y={124 - 100 * rate} textAnchor="end">
                      {rate * 100}%
                    </text>
                  </g>
                ))}
                {selectedDay && (
                  <line
                    className="progress-selected-day"
                    x1={selectedDay.x}
                    x2={selectedDay.x}
                    y1="20"
                    y2="120"
                    aria-hidden="true"
                  />
                )}
                <g className={`progress-series progress-series--${series.id}`}>
                  {series.segments.map((segment, n) => (
                    <g key={n}>
                      {segment.length > 1 && (
                        <polyline
                          points={segment
                            .map(({ x, y }) => `${x},${y}`)
                            .join(' ')}
                          fill="none"
                        />
                      )}
                      {segment.map((dot) => (
                        <g
                          key={dot.date}
                          role="button"
                          tabIndex={-1}
                          aria-label={dot.label}
                          aria-describedby={detailId}
                          aria-pressed={active === dot.date}
                          onFocus={() => setActive(dot.date)}
                          onClick={() => setActive(dot.date)}
                          onKeyDown={(event) => {
                            if (event.key === 'Enter' || event.key === ' ') {
                              event.preventDefault()
                              setActive(dot.date)
                            }
                          }}
                        >
                          <rect
                            className="progress-point-target"
                            x={dot.x - targetWidth / 2}
                            y={dot.y - 12}
                            width={targetWidth}
                            height="24"
                            pointerEvents="fill"
                          />
                          <circle
                            cx={dot.x}
                            cy={dot.y}
                            r="4"
                            pointerEvents="none"
                          >
                            <title>{dot.label}</title>
                          </circle>
                        </g>
                      ))}
                    </g>
                  ))}
                </g>
                <text
                  className="progress-axis"
                  x="60"
                  y="147"
                  textAnchor="start"
                >
                  {view.from}
                </text>
                <text
                  className="progress-axis"
                  x="780"
                  y="147"
                  textAnchor="end"
                >
                  {view.to}
                </text>
                <text
                  className="progress-axis"
                  x="420"
                  y="173"
                  textAnchor="middle"
                >
                  Conversation date (UTC)
                </text>
              </svg>
            </figure>
          ))}
        </div>
      </div>
      <SelectField
        id={`${detailId}-day`}
        label="Inspect day"
        value={active ?? ''}
        onChange={(event) => setActive(event.target.value)}
      >
        <option value="" disabled>
          Choose a day for details
        </option>
        {view.days.map((day) => (
          <option key={day.date} value={day.date}>
            {day.date}
          </option>
        ))}
      </SelectField>
      <div className="progress-point-detail" id={detailId} role="status">
        {selectedDay ? (
          <>
            <p>
              <strong>{selectedDay.date}</strong> · {selectedDay.callCount}{' '}
              {selectedDay.callCount === 1 ? 'conversation' : 'conversations'}
            </p>
            <ul>
              {selectedDay.criteria.map((result) => (
                <li key={result.id}>
                  <strong>
                    {result.title}: {result.rate}
                  </strong>
                  <span className="progress-sample">{result.sample}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>
            Select a chart point or choose a day to see its pass rates and
            counts.
          </p>
        )}
      </div>
    </section>
  )
}
