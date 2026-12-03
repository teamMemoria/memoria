import type { ComponentProps, ReactNode } from 'react'
import { Link } from 'react-router'
import { WorkspaceTable } from '../../components/WorkspaceTable'
import { percentage } from '../../types/callReview'
import { conversationDate, formatConversationDate, type Conversation } from './conversations'
import { scoreColumns } from './scoreBands'

const dateColumn = { label: 'Date', width: 17 }

function ConversationDateCell({ row }: { row: Conversation }) {
  const date = conversationDate(row)
  return (
    <td>
      {date ? <time dateTime={date}>{formatConversationDate(date)}</time> : formatConversationDate(null)}
      {!row.date && row.syntheticDate && <span className="metadata-note">Synthetic</span>}
    </td>
  )
}

export function ConversationTable<Row extends Conversation>({
  rows, label, caption, columns, scored, showDate = false, link, details,
}: Pick<ComponentProps<typeof WorkspaceTable>, 'label' | 'caption' | 'columns'> & {
  rows: Row[]
  scored: boolean
  showDate?: boolean
  link: (row: Row) => Pick<ComponentProps<typeof Link>, 'to' | 'aria-label' | 'className'>
  details: (row: Row) => ReactNode
}) {
  const baseColumns = scored ? scoreColumns : columns
  const tableColumns = showDate
    ? baseColumns.flatMap((column, index) => {
        const resized = { ...column, width: column.width * (100 - dateColumn.width) / 100 }
        return index === 0 ? [resized, dateColumn] : [resized]
      })
    : baseColumns
  return (
    <>
      <p className="sr-only" role="status">
        {rows.length} {rows.length === 1 ? 'conversation' : 'conversations'} shown
      </p>
      <WorkspaceTable label={label} caption={caption} columns={tableColumns}>
        {rows.map((row) => (
          <tr key={row.id}>
            <td><Link {...link(row)}>{row.sourceId ? `ABCD ${row.sourceId}` : row.id}</Link></td>
            {showDate && <ConversationDateCell row={row} />}
            {scored ? (
              <>
                <td>{row.agentName}</td>
                <td>{row.topic}</td>
                <td>{percentage(row.simulationScore)}</td>
              </>
            ) : details(row)}
          </tr>
        ))}
      </WorkspaceTable>
    </>
  )
}
