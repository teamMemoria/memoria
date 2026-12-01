# When an answer changes

Policies change. If promo codes go from lasting 7 days to 30, Agents start
giving the new answer, and the calls stop agreeing. Counting every call ever
made would treat that as a disagreement for a long time: with 100 old calls
saying 7 days, 30 days needs 234 calls before it has 70% of them. Until then
it's either ignored or flagged as a conflict.

So the Layer 2 pilot doesn't count every call equally. It looks for the point
where the answers changed and only counts the calls since then. If the newer
answer has taken over, that's an **update**, not a conflict: it's published
straight away and flagged for a Manager, who can keep it or revert it.

## How a change is spotted

`backend/src/backend/entities/answer_changes.py` uses ADWIN (adaptive
windowing) from Bifet and Gavaldà, *Learning from Time-Changing Data with
Adaptive Windowing* (SIAM International Conference on Data Mining, 2007).

The calls for a topic go in the order they happened. ADWIN keeps the longest
run of recent calls in which no older part and newer part disagree by more
than chance would explain. Everything before that run is dropped. For a split
into an older part of `n0` calls and a newer part of `n1` calls (`n = n0 + n1`),
the paper's cut is

```
m   = 1 / (1/n0 + 1/n1)
cut = sqrt( ln(4n / delta) / (2m) )
```

and the older part goes once some answer's share differs by at least `cut`
between the two parts.

This is why there's no fixed time frame to pick. How far back to look is
decided by the calls themselves: a sudden switch is caught after a handful of
calls, a slow drift takes longer, and a steady answer keeps all its history.

## The numbers, and where they come from

| Setting | Value | Why |
|---|---|---|
| `delta` | 0.002 | ADWIN's one parameter. Theorem 3.1 in the paper bounds the chance of cutting the window when nothing changed by `delta`, and guarantees a cut once the shares differ by more than `2 * cut`. 0.002 is the default in the common implementations: [river](https://riverml.xyz/latest/api/drift/ADWIN/), [scikit-multiflow](https://scikit-multiflow.readthedocs.io/en/stable/api/generated/skmultiflow.drift_detection.ADWIN.html) and [CapyMOA](https://capymoa.org/api/modules/capymoa.drift.detectors.ADWIN.html). |
| Split across answers | `delta / k` | Each of the topic's `k` answers is tested, so each gets an equal share of `delta` (a Bonferroni correction). That keeps the overall false alarm rate at `delta`. |
| Agreement | 70% of at least 10 calls | Unchanged. These are the same rules as before (`AgreementSettings`), just applied to the calls since the change. |

The "points" are simple: every call since the last change is one point for the
answer it gave, and calls from before the change are worth nothing.

What this looks like in practice (from `tests/test_answer_changes.py` and a
quick run of the same function):

- 100 calls saying 7 days, then 30 days: no change after 6 calls, a change
  after 8. With 20 new calls, 30 days has 71% of the recent window and is
  published.
- 200 random streams with the same mix all the way through: no false changes.
- 600 old calls then 100 new ones: the window starts just before the switch.

## What happens when an answer changes

1. **The import publishes the new answer.** Same rules as any automatic
   approval (promo code facts only, no open conflict, not edited by a Manager).
2. **The old answer is taken out of use.** Its entry is withdrawn, its
   conflicts are closed, and its draft is rejected by the System with a note
   saying since when and how many calls give the new answer.
3. **A Manager is told.** The new answer shows under **Flagged** with an
   "Updated automatically" panel. Agents already see it.
4. **The Manager keeps it or reverts it.** Keep closes the flag. Revert brings
   the old answer back and rejects the new one as the Manager, so later imports
   leave it alone.

If the answer later changes back (30 days back to 7), the old draft comes back
too, as long as only the System rejected it. A Manager's rejection is final.

If a topic already has an approved answer and the calls *didn't* change, a new
answer is never published over it automatically. It waits for a Manager.

## Limits

- Calls need a date. The pilot uses the source's real date, or the generated
  demo date from `assign-synthetic-dates`. A topic with any undated call is
  treated as before, with every call counting.
- Only the promo code fact is published automatically, so only it can be
  updated automatically. Other topics still benefit, since old answers stop
  showing up as conflicts, but a Manager approves the new answer. Approving it
  by hand doesn't withdraw the old one, so unapprove that first.
