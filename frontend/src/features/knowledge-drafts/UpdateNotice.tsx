import { Button, Panel } from '../../components/controls'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from '../../components/ui/dialog'
import { formatDate } from '../../lib/dates'
import { useSubmission } from '../../lib/useSubmission'
import type { KnowledgeDraft, KnowledgeReviewApi, KnowledgeUpdateNotice } from '../../types/knowledge'

type Choice = 'keep' | 'revert'

type Props = {
  notice: KnowledgeUpdateNotice
  entry: KnowledgeDraft
  api: KnowledgeReviewApi
  managerId: string
  canReview: boolean
  onDecided: (entry: KnowledgeDraft) => void
}

// Shown on an answer an import published over an older one, because the calls
// changed. It's already in use; the Manager can keep it or bring the old one back.
export function UpdateNotice({ notice, entry, api, managerId, canReview, onDecided }: Props) {
  const { submit, saving, failed } = useSubmission<Choice>()
  const review = canReview ? api.reviewUpdate : undefined

  async function choose(choice: Choice) {
    if (!review || saving) return
    await submit(choice, async () => onDecided(await review(managerId, entry.id, choice, entry.version)))
  }

  return (
    <Panel title="Updated automatically" className="knowledge-update-notice">
      <p>
        Since {formatDate(notice.callsChangedAt)}, {notice.support} of {notice.total} calls
        give this answer, so it replaced the previous one. Agents already see it.
      </p>
      <p className="metadata-line">Previous answer: {notice.replacedAnswer}</p>
      {review && (
        <div className="knowledge-review-actions flex-center">
          <Button
            loading={saving === 'keep'}
            loadingLabel="Keeping…"
            disabled={saving !== null}
            onClick={() => void choose('keep')}
          >
            Keep update
          </Button>
          <Dialog>
            <DialogTrigger asChild>
              <Button variant="secondary" disabled={saving !== null}>Revert</Button>
            </DialogTrigger>
            <DialogContent>
              <DialogTitle>Revert this update?</DialogTitle>
              <DialogDescription>
                Agents will see the previous answer again, and this one will be rejected so
                later imports don't bring it back.
              </DialogDescription>
              <div className="knowledge-review-actions flex-center">
                <DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose>
                <Button
                  loading={saving === 'revert'}
                  loadingLabel="Reverting…"
                  disabled={saving !== null}
                  onClick={() => void choose('revert')}
                >
                  Revert
                </Button>
              </div>
            </DialogContent>
          </Dialog>
        </div>
      )}
      {failed && <p role="alert">The update could not be saved. Reload and try again.</p>}
    </Panel>
  )
}
