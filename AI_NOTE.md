# AI Note

**Did I use AI?** Yes, throughout. It is how I normally work, and the brief says
it is expected.

## How

I picked Track A and made the framing call myself: not to answer "which
workflow is winning," but to build the thing that has to come first — a check on
which rows are safe to base that answer on. Ranking three workflows off this
export uncleaned gives you a confident wrong number, and I would rather hand a
teammate a trustworthy denominator than a fast ranking.

I fed the model the **full domain packet**, not just the CSV. That mattered more
than any prompt wording. The important constraints live in the prose —
`completed` does not mean good, `flagged_for_review` is ambiguous by design,
confidence is not correctness. Given only the CSV, a model will happily rank the
workflows by `median_confidence` and hand you something clean and wrong. I used
it for drafting the check functions and the output formatting, and iterated on
the structure myself.

## One moment it helped

Cross-referencing the 08-05 rows. I had spotted the duplicate; prompting through
the row-level notes is what surfaced that the *same* row is also demo-account
traffic. Two defects stacked on one row, and only the second one moves the
number — it is worth 6.9pp of Lead summary's acceptance rate, which is the
entire raw-vs-clean delta in section 4.

## What I decided or corrected myself

- **Weighting.** The draft averaged `avg_minutes_saved` across rows. That is
  wrong — it is a per-completed-session figure, so a 4-session row would count
  as much as a 126-session one. Weighted by `completed` instead.
- **Acceptance denominator.** Changed from sessions to *completed*. A run that
  never finished was never offered to a human to accept, so counting it as a
  rejection understates the workflow.
- **Keeping 08-07 out of the math but in the report.** The instinct was to
  include it with a caveat. It is not bad data, it is a different regime, and
  those need different handling — so it is excluded from the totals and
  promoted to the headline finding instead.
- **Output length.** One line per label warning meant twelve near-identical
  lines. A systemic issue is one thing to act on, not twelve to scroll past, so
  findings are grouped by type.
