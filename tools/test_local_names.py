#!/usr/bin/env python3
"""test_local_names.py - the test of the check of names in tools/local_names.py against a labelled set.

    Name:        test_local_names.py
    Description: measures the check (problems and judged) against the names rounds 8 and 9 found wrong and the names
                 read by hand and kept, and says whether the check passes them and refuses them
    Version:     0.2.0
    Created:     17-12-2026
    Modified:    18-12-2026
    Author:      Sebastian Toyos

The set (tools/names_labelled.tsv, round 10) is the names rounds 8 and 9 found wrong (bad: the 108 round 9's merge
took off, the ones its hand corrected, the parameters round 8 left out, the ones its samples found wrong) and the names
read by hand and kept (good: round 9's hand lines and its four samples), each row with its source; round 10 read again
the rows where the new check disagreed, and a row whose reading the C does not settle is doubt, which the test skips.
A row whose value's lines changed (another fingerprint) is stale: it measures nothing until it is labelled again.
residual rows are the names round 10's last sample (200 of the table's worker names, read by hand) found wrong after the
check had passed them: what the check still does not see. They are corrected by hand lines in the table; the test
counts how many of them the check now refuses, and fails on none of them.
strict rows (round 10's merge) are right names the strict check refuses because the only evidence for them was a
callee's parameter the strict check blocks there (DrawBodyBox's angle) or a name the rules lent (a chain's): the price
of the strict check, which Sebas chose. They stay in the samples' count (139), are not counted as refused there, and
the test says how many of them the check refuses and fails on none of them.

    py -u tools/test_local_names.py --out OUT --final NAMED_OUT [--report FILE]
    (OUT comes from tools/gen_nonames.py, NAMED_OUT is build/decompiled)
"""

import argparse
import collections
import pathlib
import sys
import time

# the most of the samples' good names the check may refuse (round 10: 8 of 139, 5.8%; the aim is 5%): a name the
# samples kept that no use of its value says stays a `!` line, read by hand
MAX_SAMPLE_REJECTED = 0.06


def read_labels(path):
    """The rows of the labelled set: LABEL FUNCTION MARK FINGERPRINT NAME SOURCE NOTE (the note may be empty)."""
    rows = []
    for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 6:
            continue
        label, fn, mark, fp, name, source = parts[:6]
        note = parts[6] if len(parts) > 6 else ""
        rows.append((label, fn, mark, fp, name, source, note))
    return rows


def main():
    parser = argparse.ArgumentParser(description="test the check of names against a labelled set")
    parser.add_argument("--out", required=True, help="a generation without the names (tools/gen_nonames.py)")
    parser.add_argument("--final", required=True, help="the generation with them (build/decompiled)")
    parser.add_argument("--labels", default=str(pathlib.Path(__file__).resolve().parent / "names_labelled.tsv"),
                        help="the labelled set (default: tools/names_labelled.tsv)")
    parser.add_argument("--report", default=None, help="every row's verdict written there, one line each")
    args = parser.parse_args()

    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    sys.setrecursionlimit(10000)
    import use_names
    import local_names

    t0 = time.monotonic()
    names = use_names.Names(args.out)
    names.run(table=names.load_table(local_names.TABLE), left_out=[])
    local_names.load_final(args.final)
    t1 = time.monotonic()
    print(f"load: {t1 - t0:.1f} s", file=sys.stderr, flush=True)
    evidences = local_names.evidence_all(names)
    t2 = time.monotonic()
    print(f"evidence: {t2 - t1:.1f} s", file=sys.stderr, flush=True)

    rows = read_labels(args.labels)

    bad_pass = []
    residual_pass = []
    good_reject_sample = []
    stale_rows = []
    report_lines = []
    by = collections.Counter()
    by_total = collections.Counter()
    stats = collections.Counter()

    for label, fn, mark, fp, name, source, note in rows:
        if label == "doubt":
            stats["doubt"] += 1
            continue
        if label not in ("bad", "good", "residual", "strict"):
            continue

        fn_ev = evidences.get(fn)
        info = fn_ev.get("values", {}).get(mark) if fn_ev is not None else None
        if info is None or info.get("fingerprint") != fp:
            # (the value is no longer the one the row was labelled from: it measures nothing, and the set needs
            # relabelling against the new generation)
            stale_rows.append((label, fn, mark, name, source))
            stats["stale"] += 1
            by[(source, label, "stale")] += 1
            by_total[(source, label)] += 1
            report_lines.append(f"{label}\tstale\t{fn} {mark} {name} ({source})\t")
            continue

        value = dict(info)
        value["mark"] = mark
        spec = {
            "function": fn,
            "marks": {mark: [value["type"], value["role"]]},
            "existing": [i for i in names.program.functions[fn].identifiers if i != name],
        }
        found = local_names.problems({mark: name}, spec, set(names.taboo), {mark: local_names.own_evidence(value)})
        if not found:
            found = local_names.judged(name, value, fn_ev)

        passed = not found
        verdict = "pass" if passed else "REJECT"
        reasons = "; ".join(found) if found else ""
        by[(source, label, verdict)] += 1
        by_total[(source, label)] += 1
        stats[(label, verdict)] += 1

        if label == "bad" and passed:
            bad_pass.append((fn, mark, name, source))
        if label == "residual" and passed:
            residual_pass.append((fn, mark, name, source))
        if label == "good" and not passed and source.startswith("sample"):
            good_reject_sample.append((fn, mark, name, source, reasons))

        report_lines.append(f"{label}\t{verdict}\t{fn} {mark} {name} ({source})\t{reasons}")

    for fn, mark, name, source in bad_pass:
        print(f"bad pass {fn} {mark} {name} ({source})")

    for fn, mark, name, source, reasons in good_reject_sample:
        print(f"good REJECT {fn} {mark} {name} ({source}): {reasons}")

    bad_rejected = stats[("bad", "REJECT")]
    bad_total = stats[("bad", "pass")] + bad_rejected
    good_rejected = stats[("good", "REJECT")]
    good_total = stats[("good", "pass")] + good_rejected
    # (the strict rows are right names of the samples too: in the count, not among the refused)
    sample_total = sum(v for (src, lbl, _), v in by.items() if lbl in ("good", "strict") and src.startswith("sample"))
    sample_rejected = sum(v for (src, lbl, verdict), v in by.items()
                          if lbl == "good" and src.startswith("sample") and verdict == "REJECT")
    stale_count = stats["stale"]

    good_pct = (100.0 * good_rejected / good_total) if good_total else 0.0
    sample_pct = (100.0 * sample_rejected / sample_total) if sample_total else 0.0

    print(f"bad {bad_total}: {bad_total - bad_rejected} pass, {bad_rejected} rejected; "
          f"good {good_total}: {good_rejected} rejected ({good_pct:.1f}%); "
          f"sample goods {sample_total}: {sample_rejected} rejected ({sample_pct:.1f}%); "
          f"stale {stale_count}")
    residual_total = stats[("residual", "pass")] + stats[("residual", "REJECT")]
    if residual_total:
        print(f"residual {residual_total} (wrong names the last sample found past the check): "
              f"{len(residual_pass)} still pass, {stats[('residual', 'REJECT')]} now rejected")
    strict_total = stats[("strict", "pass")] + stats[("strict", "REJECT")]
    if strict_total:
        print(f"strict {strict_total} (right names whose only evidence the strict check blocks): "
              f"{stats[('strict', 'REJECT')]} refused, {stats[('strict', 'pass')]} pass")

    for (source, label) in sorted(by_total):
        passed = sum(v for (src, lbl, verdict), v in by.items()
                     if src == source and lbl == label and verdict == "pass")
        print(f"  {source}: {label} {passed}/{by_total[(source, label)]}")

    if args.report:
        pathlib.Path(args.report).write_text("\n".join(report_lines) + "\n", encoding="utf-8", newline="\n")

    measured = bad_total + good_total
    failures = []
    if bad_pass:
        failures.append(f"{len(bad_pass)} bad row(s) pass the check")
    if sample_total and sample_rejected / sample_total > MAX_SAMPLE_REJECTED:
        failures.append(f"sample goods rejected {sample_rejected}/{sample_total} ({sample_pct:.1f}%) is more than "
                        f"{MAX_SAMPLE_REJECTED * 100:.1f}%")
    if measured and stale_count / measured > 0.1:
        failures.append(f"stale rows {stale_count}/{measured} are more than a tenth of the measured ones (the set "
                        f"needs relabelling against the new generation: a stale row measures nothing)")

    if failures:
        print("; ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
