import type { Viewer } from '../../types/viewer'
import type { ProgressApi } from '../../types/progress'
import {
  Button,
  Panel,
  SelectField,
  TextField,
} from '../../components/controls'
import { ResourceNotice } from '../../components/ResourceNotice'
import { useProgress } from './controller'
import { ProgressChart } from './ProgressChart'
import './ProgressScreen.css'

export function ProgressScreen({
  viewer,
  api,
}: {
  viewer: Viewer
  api: ProgressApi | null
}) {
  const { draft, topics, state, validation, change, apply, hasSelection } =
    useProgress(viewer, api)
  const topicReady = topics.status === 'ready' && topics.data.length > 0
  return (
    <div className="progress-screen">
      <header>
        <h1>My progress</h1>
        <p>See how your assessment results change over time for a topic.</p>
      </header>
      <form
        aria-label="Progress filters"
        onSubmit={(e) => {
          e.preventDefault()
          apply()
        }}
      >
        <div className="progress-date-ranges">
          <fieldset>
            <legend>Date range</legend>
            <TextField
              id="progress-from"
              label="Start date"
              type="date"
              required
              value={draft.from}
              onChange={(e) => change('from', e.target.value)}
            />
            <TextField
              id="progress-to"
              label="End date"
              type="date"
              required
              value={draft.to}
              onChange={(e) => change('to', e.target.value)}
            />
          </fieldset>
        </div>
        <div className="progress-filter-actions">
          <SelectField
            id="progress-topic"
            label="Topic"
            required
            value={draft.topicId || ''}
            onChange={(e) => change('topicId', Number(e.target.value))}
            disabled={!topicReady}
          >
            <option value="" disabled>
              Choose a topic
            </option>
            {topics.status === 'ready' &&
              topics.data.map((topic) => (
                <option key={topic.id} value={topic.id}>
                  {topic.name} ({topic.sourceDataset})
                </option>
              ))}
          </SelectField>
          <Button type="submit" disabled={!!validation || !topicReady}>
            Show progress
          </Button>
        </div>
        <p className="progress-note">
          Both dates are included. Results are combined by conversation day in
          UTC.
        </p>
        {validation && draft.topicId !== 0 && <p role="alert">{validation}</p>}
      </form>
      <p className="progress-provenance">
        Synthetic dates · UTC. Dates are generated for exploration. Pass rates
        describe persisted findings, with cannot-assess counted separately.
      </p>
      {topics.status === 'error' ? (
        <ResourceNotice
          state={topics}
          loading="Loading topics…"
          errorTitle="Topics unavailable"
          error="Topic options could not be loaded. Try again to choose a topic."
          unavailableTitle="Topics unavailable"
          unavailable=""
        />
      ) : topics.status === 'loading' ? (
        <p role="status">Loading topics…</p>
      ) : null}
      {!api ? (
        <ResourceNotice
          state={state}
          loading="Loading progress…"
          errorTitle="Unable to load progress"
          error="Progress could not be loaded."
          unavailableTitle="Progress unavailable"
          unavailable="Progress is not connected for this workspace yet."
        />
      ) : !hasSelection ? (
        <Panel
          title={
            topics.status === 'ready' && topics.data.length === 0
              ? 'No topics available'
              : 'Choose a topic to view progress'
          }
        >
          <p>
            {topics.status === 'ready' && topics.data.length === 0
              ? 'There are no topics available for your organization yet.'
              : 'Choose a topic and date range, then select Show progress.'}
          </p>
        </Panel>
      ) : state.status === 'ready' ? (
        <>
          <p className="progress-context" aria-label="Applied filters">
            {state.data.context}
          </p>
          {state.data.empty ? (
            <Panel title="No conversations in this date range">
              <p>
                Choose different dates or a topic with conversations. Missing
                results have no pass rate.
              </p>
            </Panel>
          ) : !state.data.hasResults ? (
            <Panel title="No assessable results yet">
              <p>
                Conversations awaiting assessment and cannot-assess findings do
                not count as failures.
              </p>
            </Panel>
          ) : null}
          <ProgressChart
            key={`${state.data.context}:${state.data.range}`}
            view={state.data}
          />
          <section aria-labelledby="progress-comparison-heading">
            <h2 id="progress-comparison-heading">Category comparison</h2>
            <p className="progress-note">
              Change compares each category’s first and last assessed days in
              this date range, in percentage points (pp). At least two assessed
              days are needed. Counts show how much evidence each rate uses.
            </p>
            <div
              className="progress-table-scroll"
              role="region"
              aria-label="Scrollable category comparison"
              tabIndex={0}
            >
              <table aria-label="Category comparison">
                <thead>
                  <tr>
                    <th scope="col">Category</th>
                    <th scope="col">First assessed day</th>
                    <th scope="col">Last assessed day</th>
                    <th scope="col">Change</th>
                  </tr>
                </thead>
                <tbody>
                  {state.data.rows.map((row) => (
                    <tr key={row.id}>
                      <th scope="row">{row.title}</th>
                      <td>
                        <span>{row.firstDate}</span>
                        <strong className="progress-rate">
                          {row.firstRate}
                        </strong>
                        <span className="progress-sample">
                          {row.firstSample}
                        </span>
                      </td>
                      <td>
                        <span>{row.lastDate}</span>
                        <strong className="progress-rate">
                          {row.lastRate}
                        </strong>
                        <span className="progress-sample">
                          {row.lastSample}
                        </span>
                      </td>
                      <td
                        className={`progress-change progress-change--${row.direction}`}
                      >
                        {row.change}
                        {row.direction !== 'unavailable' && (
                          <span className="progress-sample">
                            {row.direction}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : (
        <ResourceNotice
          state={state}
          loading="Loading progress…"
          errorTitle="Unable to load progress"
          error="Progress could not be loaded. Try again or choose different dates."
          unavailableTitle="Progress unavailable"
          unavailable="Progress is not connected for this workspace yet."
        />
      )}
    </div>
  )
}
