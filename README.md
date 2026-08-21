# SignalDesk Weekly Trust Check

**Track A — Fictional Domain Packet**

```
python3 signaldesk_check.py
```

Standard library only. No install, no network.

## What I built, and for whom

A one-command CLI for the SignalDesk team that answers the question I think
comes *before* "which workflow is working": **which rows can I actually base a
decision on, and does dropping the bad ones change the answer?**

It prints what was excluded and why, what was kept with a caveat, a weekly
summary over trusted rows, and a raw-vs-clean comparison.

## Why this scope

Ranking the workflows on this export without cleaning it first produces a
confident, wrong answer. So I built the thing that makes a ranking
trustworthy rather than the ranking itself.

## What it found

- **The duplicated 08-05 row is also demo-account traffic** — double-counted
  *and* not real usage. It inflates Lead summary's acceptance by **+6.9pp**.
  That is the entire delta in section 4.
- **08-07 Reply draft: confidence rose 0.88 → 0.91 while completion fell
  81% → 57%, acceptance 79% → 47%, rating 4.1 → 2.1.** Confidence is not
  tracking quality. Trust it least.
- `n/a` as text in a numeric column, a blank rating, `Product`/`product`
  casing, a missing Sales `manual` row on 08-07.

## Assumptions

- `avg_minutes_saved` is per *completed* session, so it is weighted by
  completed, not averaged across rows.
- Acceptance is measured against completed runs — an unfinished run was never
  offered to a human.
- 08-07 is excluded as non-comparable, not as bad data.

## Next

1. Ask what changed in the 08-07 review policy.
2. Get a real demo-account flag instead of inferring from free text.
3. Only then compare pre/post the 08-04 prompt change — the demo spike
   currently sits inside the "after" window.
