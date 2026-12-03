import type { Viewer } from '../../types/viewer'
import type { ManagerProgressApi, ProgressApi } from '../../types/progress'
import { Button, Panel, TextField } from '../../components/controls'
import { ResourceNotice } from '../../components/ResourceNotice'
import { MemoriaSelectField } from '../../components/ui/select'
import { useProgress } from './controller'
import { ProgressChart } from './ProgressChart'
import './ProgressScreen.css'

export default function ProgressScreen({
  viewer,
  api,
  managerApi,
}: {
  viewer: Viewer
  api: ProgressApi | null
  managerApi: ManagerProgressApi | null
}) {
  const team = viewer.role === 'manager'
  const { agents, agentId, selectAgent, available, draft, state, validation, change, apply } =
    useProgress(viewer, api, managerApi)
  const roster = agents.status === 'ready' ? agents.data : []
  return (
    <div className="progress-screen">
      <h1>{team ? 'Team progress' : 'My progress'}</h1>
      <form
        className={team ? 'progress-filters progress-filters--team' : 'progress-filters'}
        aria-label="Progress filters"
        onSubmit={(e) => {
          e.preventDefault()
          apply()
        }}
      >
        {team && (
          <MemoriaSelectField
            id="progress-agent"
            label="Agent"
            showLabel
            value={agentId === null ? 'all' : `agent:${agentId}`}
            onValueChange={(value) =>
              selectAgent(value === 'all' ? null : value.slice('agent:'.length))
            }
            options={[
              ['all', 'All agents'],
              ...roster.map(({ id, name }) => [`agent:${id}`, name] as const),
            ]}
            disabled={agents.status !== 'ready'}
          />
        )}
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
        <Button type="submit" disabled={!!validation || !available}>
          Show progress
        </Button>
        {validation && <p role="alert">{validation}</p>}
      </form>
      {team && agents.status === 'error' && (
        <Panel title="Unable to load agents">
          <Button onClick={agents.retry}>Retry agent list</Button>
        </Panel>
      )}
      {state.status === 'ready' ? (
        <>
          {state.data.empty ? (
            <Panel title="No conversations in this date range">
              <p>
                {team
                  ? 'Choose another date range or agent.'
                  : 'Choose a date range that includes your conversations.'}
              </p>
            </Panel>
          ) : !state.data.hasResults ? (
            <Panel title="No assessable results yet">
              <p>
                {team
                  ? 'Assessed conversations will appear here when results are available.'
                  : 'Your assessed conversations will appear here when results are available.'}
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
