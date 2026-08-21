#!/usr/bin/env python3
"""
SignalDesk weekly trust check.

Answers one question for the product team:
  "Which rows in this export can I actually base a decision on this week,
   and does throwing out the bad ones change the answer?"

Run:  python3 signaldesk_check.py
      python3 signaldesk_check.py --csv path/to/product_usage_events.csv

Standard library only, no install step, no network. That is deliberate:
this is meant to be pasted into a repo and run by a teammate in one command.
"""

import argparse
import csv
import sys
from collections import defaultdict

# --- severities -------------------------------------------------------------
# EXCLUDE  : row must not be counted in weekly metrics
# CAUTION  : row can be counted, but the flagged field is unreliable
# NOTE     : worth a human glance, does not change the math
EXCLUDE, CAUTION, NOTE = "EXCLUDE", "CAUTION", "NOTE"

FUNNEL_INTS = ("sessions", "completed", "accepted_output", "flagged_for_review")
SMALL_SAMPLE_SESSIONS = 10


def load(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


def num(value):
    """Parse a number, or return None. Never raises, never silently returns 0."""
    if value is None:
        return None
    value = value.strip()
    if value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None  # e.g. the literal string "n/a"


def check(rows):
    """Return findings keyed by row index. Each finding is (severity, code, message)."""
    findings = defaultdict(list)

    # --- structural: exact duplicate export rows ---------------------------
    # Compare on the identity + funnel columns only. `notes` is excluded on
    # purpose: the duplicate pair in this export differs ONLY in its note,
    # so keying on notes would hide it.
    seen = {}
    for i, r in enumerate(rows):
        key = (r["date"], r["team"].strip().lower(), r["workflow"].strip().lower(),
               r["source"].strip().lower()) + tuple(r[c] for c in FUNNEL_INTS)
        if key in seen:
            findings[i].append((EXCLUDE, "DUPLICATE_ROW",
                                f"identical funnel numbers to row {seen[key] + 2} "
                                f"in the CSV; counting both double-counts the day"))
        else:
            seen[key] = i

    # --- per-row checks ----------------------------------------------------
    label_variants = defaultdict(set)
    for r in rows:
        label_variants[r["team"].strip().lower()].add(r["team"])

    for i, r in enumerate(rows):
        note = (r.get("notes") or "").lower()

        # Traffic that is not real usage. This is the one that most changes
        # the answer: a demo account inflates sessions AND every rate.
        if "demo account" in note:
            findings[i].append((EXCLUDE, "NON_HUMAN_TRAFFIC",
                                "notes say this is a demo account, so it is not "
                                "representative internal usage"))

        # A policy change part-way through a day makes that day non-comparable
        # to full days before it. The day is real, it is just not like-for-like.
        if "mid-day" in note or "mid day" in note:
            findings[i].append((EXCLUDE, "PARTIAL_PERIOD",
                                "a policy changed part-way through this day, so it "
                                "is a mix of two regimes and is not comparable to "
                                "full days"))

        # Funnel integrity. Should never fire on clean data; cheap insurance.
        vals = {c: num(r[c]) for c in FUNNEL_INTS}
        if any(v is None for v in vals.values()):
            missing = [c for c, v in vals.items() if v is None]
            findings[i].append((EXCLUDE, "MISSING_FUNNEL",
                                f"cannot compute rates, missing: {', '.join(missing)}"))
        else:
            if vals["completed"] > vals["sessions"]:
                findings[i].append((EXCLUDE, "IMPOSSIBLE_FUNNEL",
                                    "completed > sessions"))
            if vals["accepted_output"] > vals["completed"]:
                findings[i].append((EXCLUDE, "IMPOSSIBLE_FUNNEL",
                                    "accepted_output > completed"))
            if vals["sessions"] < SMALL_SAMPLE_SESSIONS:
                findings[i].append((NOTE, "SMALL_SAMPLE",
                                    f"{int(vals['sessions'])} sessions; rates here are "
                                    f"directional only"))

        # Text where a number belongs. Silent NaN is how bad averages happen.
        if num(r["median_confidence"]) is None:
            findings[i].append((CAUTION, "UNPARSEABLE_NUMBER",
                                f"median_confidence is {r['median_confidence']!r}, "
                                f"not a number"))
        if num(r["user_rating"]) is None:
            findings[i].append((CAUTION, "MISSING_VALUE",
                                "user_rating is blank; excluded from rating averages"))

        # Same team, different spelling, splits every group-by.
        variants = label_variants[r["team"].strip().lower()]
        if len(variants) > 1:
            findings[i].append((CAUTION, "INCONSISTENT_LABEL",
                                f"team appears as {sorted(variants)}; normalised "
                                f"before grouping"))

    # --- cross-row: a workflow-day missing a source it normally has --------
    sources_by_wf = defaultdict(set)
    for r in rows:
        sources_by_wf[r["workflow"]].add(r["source"])
    present = defaultdict(set)
    for r in rows:
        present[(r["date"], r["workflow"])].add(r["source"])

    for i, r in enumerate(rows):
        expected = sources_by_wf[r["workflow"]]
        got = present[(r["date"], r["workflow"])]
        missing = expected - got
        if missing:
            findings[i].append((CAUTION, "INCOMPLETE_DAY",
                                f"no {', '.join(sorted(missing))} row for this "
                                f"workflow on this date; day totals are not "
                                f"comparable to other days"))
    return findings


def excluded(findings, i):
    return any(sev == EXCLUDE for sev, _, _ in findings.get(i, []))


def summarise(rows, idxs):
    """Aggregate by workflow over the given row indices."""
    agg = defaultdict(lambda: defaultdict(float))
    for i in idxs:
        r = rows[i]
        wf = r["workflow"]
        a = agg[wf]
        for c in FUNNEL_INTS:
            a[c] += num(r[c]) or 0
        # avg_minutes_saved is PER COMPLETED SESSION, so it must be weighted by
        # completed, not averaged across rows. Averaging the averages would let
        # a 4-session row count as much as a 126-session row.
        mins, comp = num(r["avg_minutes_saved"]), num(r["completed"])
        if mins is not None and comp is not None:
            a["minutes_total"] += mins * comp
        rating, sess = num(r["user_rating"]), num(r["sessions"])
        if rating is not None and sess is not None:
            a["rating_weighted"] += rating * sess
            a["rating_sessions"] += sess
    return agg


def rates(a):
    sess, comp = a["sessions"], a["completed"]
    return {
        "sessions": int(sess),
        "completion": a["completed"] / sess if sess else None,
        # acceptance is of COMPLETED runs, not of all sessions. A run that never
        # finished was never offered to a human to accept.
        "acceptance": a["accepted_output"] / comp if comp else None,
        "flag_rate": a["flagged_for_review"] / comp if comp else None,
        "hours_saved": a["minutes_total"] / 60.0,
        "rating": (a["rating_weighted"] / a["rating_sessions"]
                   if a["rating_sessions"] else None),
    }


def pct(x):
    return "  n/a" if x is None else f"{x * 100:5.1f}%"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default="product_usage_events.csv")
    ap.add_argument("--show-clean", action="store_true",
                    help="also list rows with no findings")
    args = ap.parse_args()

    try:
        rows = load(args.csv)
    except FileNotFoundError:
        sys.exit(f"Could not find {args.csv}. Pass --csv <path>.")

    findings = check(rows)
    all_idx = list(range(len(rows)))
    trusted = [i for i in all_idx if not excluded(findings, i)]
    dropped = [i for i in all_idx if excluded(findings, i)]

    W = 78
    print("=" * W)
    print("SIGNALDESK WEEKLY TRUST CHECK".center(W))
    dates = sorted({r["date"] for r in rows})
    print(f"{dates[0]} to {dates[-1]}   ·   {len(rows)} rows in export".center(W))
    print("=" * W)

    # ---- 1. what we are throwing away and why ----------------------------
    print(f"\n1. ROWS EXCLUDED FROM THE NUMBERS  ({len(dropped)} of {len(rows)})\n")
    if not dropped:
        print("   none")
    for i in dropped:
        r = rows[i]
        print(f"   CSV row {i + 2}: {r['date']}  {r['team']:<8} {r['workflow']:<20} {r['source']}")
        for sev, code, msg in findings[i]:
            if sev == EXCLUDE:
                print(f"      -> {code}: {msg}")

    # Group cautions by code. A systemic issue affecting 12 rows is ONE finding
    # a teammate needs to act on, not 12 lines to scroll past.
    cautions = defaultdict(list)
    for i in trusted:
        for sev, code, msg in findings.get(i, []):
            if sev == CAUTION:
                cautions[code].append((i, msg))

    print(f"\n2. KEPT, BUT ONE FIELD IS UNRELIABLE  ({len(cautions)} issues)\n")
    if not cautions:
        print("   none")
    for code, hits in sorted(cautions.items()):
        idxs, msg = [i for i, _ in hits], hits[0][1]
        print(f"   {code}  ({len(hits)} row{'s' if len(hits) > 1 else ''})")
        print(f"      {msg}")
        label = ", ".join(str(i + 2) for i in idxs[:8])
        if len(idxs) > 8:
            label += f", +{len(idxs) - 8} more"
        print(f"      CSV rows: {label}\n")

    # ---- 3. the summary, on trusted rows ---------------------------------
    print(f"\n3. WEEKLY SUMMARY  (trusted rows only, n={len(trusted)})\n")
    hdr = f"   {'workflow':<21}{'sess':>6}{'compl':>8}{'accept':>8}{'flag':>7}{'hrs saved':>11}{'rating':>8}"
    print(hdr)
    print("   " + "-" * (len(hdr) - 3))
    clean = summarise(rows, trusted)
    for wf in sorted(clean, key=lambda w: -clean[w]["sessions"]):
        m = rates(clean[wf])
        rating = "  n/a" if m["rating"] is None else f"{m['rating']:5.2f}"
        print(f"   {wf:<21}{m['sessions']:>6}{pct(m['completion']):>8}"
              f"{pct(m['acceptance']):>8}{pct(m['flag_rate']):>7}"
              f"{m['hours_saved']:>10.1f}h{rating:>8}")

    # ---- 4. does cleaning change the answer? -----------------------------
    print("\n4. DOES DROPPING THOSE ROWS CHANGE THE ANSWER?\n")
    dirty = summarise(rows, all_idx)
    print(f"   {'workflow':<21}{'acceptance raw':>16}{'acceptance clean':>18}{'delta':>9}")
    print("   " + "-" * 61)
    for wf in sorted(clean, key=lambda w: -clean[w]["sessions"]):
        d, c = rates(dirty[wf]), rates(clean[wf])
        if d["acceptance"] is None or c["acceptance"] is None:
            continue
        delta = (c["acceptance"] - d["acceptance"]) * 100
        print(f"   {wf:<21}{pct(d['acceptance']):>16}{pct(c['acceptance']):>18}"
              f"{delta:>+8.1f}pp")

    # ---- 5. the one judgement call ---------------------------------------
    print("\n5. THE METRIC TO TRUST LEAST THIS WEEK: median_confidence\n")
    print("   Evidence, Reply draft (Support), 08-06 -> 08-07 queue:")
    for i, r in enumerate(rows):
        if (r["workflow"] == "Reply draft" and r["source"] == "queue"
                and r["date"] in ("2026-08-06", "2026-08-07")):
            comp, sess = num(r["completed"]), num(r["sessions"])
            acc = num(r["accepted_output"])
            print(f"      {r['date']}  confidence {r['median_confidence']}"
                  f"   completion {comp / sess * 100:.0f}%"
                  f"   acceptance {acc / comp * 100:.0f}%"
                  f"   rating {r['user_rating']}")
    print("\n   Model confidence went UP while completion, acceptance and human")
    print("   rating all fell sharply. Confidence is not tracking quality here,")
    print("   so it should not be used to decide what to roll out.")
    print("\n   (That 08-07 row is excluded above as a partial period. It is still")
    print("   the most interesting row in the export and is worth a human look.)")

    print("\n" + "=" * W)
    print("Next: see README.md for what I would investigate first.")
    print("=" * W)


if __name__ == "__main__":
    main()
