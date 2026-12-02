import type { Viewer } from '../../types/viewer'
import type { ProgressApi } from '../../types/progress'
import { Button, Panel, TextField } from '../../components/controls'
import { ResourceNotice } from '../../components/ResourceNotice'
import { MemoriaSelectField } from '../../components/ui/select'
import { useProgress } from './controller'
import { ProgressChart } from './ProgressChart'
import './ProgressScreen.css'

export default function ProgressScreen({
  viewer,
  api,
}: {
  viewer: Viewer
  api: ProgressApi | null
}) {
  const { draft, topics, state, validation, change, apply, hasSelection } =
    useProgress(viewer, api)
  const availableTopics = topics.status === 'ready' ? topics.data : []
  const topicReady = availableTopics.length > 0
  return (
    <div className="progress-screen">
      <h1>My progress</h1>
      <form
        className="progress-filters"
        aria-label="Progress filters"
        onSubmit={(e) => {
          e.preventDefault()
          apply()
        }}
      >
        <MemoriaSelectField
          id="progress-topic"
          label="Topic"
          showLabel
          placeholder="Choose a topic"
          required
          value={draft.topicId ? String(draft.topicId) : ''}
          onValueChange={(value) => change('topicId', Number(value))}
          disabled={!topicReady}
          options={availableTopics.map((topic) => [
            String(topic.id),
            availableTopics.some((other) => other.id !== topic.id && other.name === topic.name)
              ? `${topic.name} (${topic.sourceDataset})`
              : topic.name,
          ])}
        />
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
        <Button type="submit" disabled={!!validation || !topicReady}>
          Show progress
        </Button>
        {validation && draft.topicId !== 0 && <p role="alert">{validation}</p>}
      </form>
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
          <ProgressChart key={state.data.key} view={state.data} />
          <section aria-labelledby="progress-comparison-heading">
            <h2 id="progress-comparison-heading">Category comparison</h2>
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
                      {row.endpoints.map((endpoint, index) => (
                        <td key={index}>
                          {endpoint ? (
                            <strong
                              title={`${endpoint.date} · ${endpoint.sample}`}
                            >
                              {endpoint.rate}
                            </strong>
                          ) : (
                            '—'
                          )}
                        </td>
                      ))}
                      <td
                        className={`progress-change progress-change--${row.direction}`}
                      >
                        {row.change}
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
