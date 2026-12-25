"""Summarize offline pair JSONL without publishing utterances, host names or file paths."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import mean

CACHE = Path(__file__).resolve().parents[1] / ".hf_cache-bench"
MEANING = {"T1": 35, "T2": 37, "T6": 37}
PAIRS = [speech + translator for speech in ("S1", "S2", "S3", "S8") for translator in MEANING]
TARGETS = ("zh-CN", "en")
EXPECTED = [(pair, target) for pair in PAIRS for target in TARGETS]
LIMIT = 7_000_000_000
STATUSES = {"done", "ASR filtered", "ASR failed", "skipped: language uncertain",
            "skipped: already target", "skipped: track not selected", "error",
            "dropped: translator behind", "stopped: capture ended", "evicted: left the live window"}
ERRORS = {"timeout", "translator failed", "malformed backend output",
          "translation too long", "empty translation"}


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Expected a finite measurement")
    return value


def validate(row, pair):
    if (row["speech"] != pair[:2] or row["translation"] != pair[2:] or
            row["target"] not in TARGETS or row["mode"] not in ("paced", "realtime")):
        raise ValueError(f"{pair} has incompatible run metadata")
    if number(row["duration_s"]) < 600:
        raise ValueError(f"{pair} is shorter than ten minutes")
    if number(row["peak"]) <= 0:
        raise ValueError(f"{pair} has invalid footprint")
    for field in ("swap", "cpu", "load"):
        number(row[field])
    if row["gpu"] is not None:
        number(row["gpu"])
    for track in "AB":
        raw, normalized = row["cer"][track]
        if min(number(raw), number(normalized)) < 0:
            raise ValueError("Negative CER")
    for turn in row["turns"]:
        if (turn["track"] not in ("A", "B") or turn["status"] not in STATUSES or
                number(turn["audio_s"]) < 0):
            raise ValueError(f"{pair} has unexpected turn metadata")
    done = sum(t["status"] == "done" for t in row["turns"])
    eligible = sum(t.get("eligible") is True for t in row["turns"])
    if done != row["translated"] or eligible != row["eligible"] or done > eligible:
        raise ValueError(f"{pair} has inconsistent turn counts")
    if done:
        median, tail = row["delay"]
        if not 0 <= number(median) <= number(tail):
            raise ValueError("Invalid delay distribution")


def read_rows(cache=CACHE, complete=False):
    rows = {}
    for pair in PAIRS:
        path = cache / f"{pair}.jsonl"
        if not path.exists():
            continue
        if path.is_symlink() or path.resolve().parent != cache.resolve():
            raise ValueError("Unexpected link in pair cache")
        with path.open(encoding="utf8") as handle:
            for line in handle:
                if not line.startswith("{"):
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    if not complete and not line.endswith("\n"):
                        continue  # The active writer may not have finished the final row yet.
                    raise ValueError(f"{pair} contains incomplete JSON") from None
                validate(row, pair)
                key = pair, row["target"]
                if key in rows:
                    raise ValueError(f"{pair} has a duplicate target")
                rows[key] = row
    if len({r["mode"] for r in rows.values()}) > 1:
        raise ValueError("Do not combine paced and real-time measurements")
    if complete and len(rows) != len(EXPECTED):
        raise ValueError(f"Expected 24 pair-target rows, found {len(rows)}")
    return rows


def table(rows):
    yield "## Pair measurements"
    yield ""
    if rows:
        mode = next(iter(rows.values()))["mode"]
        yield ("Paced replay skips idle gaps. Delays estimate end-of-speech to final subtitle "
               "and cannot establish live performance." if mode == "paced" else
               "Real-time replay measures end-of-speech to final subtitle.")
        yield ""
    yield ("CER shows raw / script-normalized percentages per track. Coverage counts completed "
           "translations over turns admitted by the gate. CPU is driver utilization, GPU is "
           "device-wide. Peak sums driver and helper peak footprints. GB is decimal.")
    yield ""
    yield ("| Pair | Target | A CER % | B CER % | Coverage | Load s | p50 / p95 s | "
           "Peak GB | % of 16 GB | Swap Δ MiB | CPU / GPU % | <7 GB |")
    yield "|---|---|---|---|---|---|---|---|---|---|---|---|"
    for pair, target in EXPECTED:
        if (pair, target) not in rows:
            continue
        r = rows[pair, target]
        a, b = (" / ".join(f"{100*x:.2f}" for x in r["cer"][t]) for t in "AB")
        coverage = f"{r['translated']}/{r['eligible']}"
        delay = " / ".join(f"{x:.3f}" for x in r["delay"]) if r["translated"] else "—"
        gpu = f"{r['gpu']:.1f}" if r["gpu"] is not None else "—"
        yield (f"| {pair} | {target} | {a} | {b} | {coverage} | {r['load']:.2f} | {delay} | "
               f"{r['peak']/1e9:.3f} | {r['peak']/16e9:.2%} | {r['swap']:+.1f} | "
               f"{r['cpu']:.1f} / {gpu} | {'yes' if r['peak'] < LIMIT else 'no'} |")


def exceptions(rows):
    yield "## Skipped and failed turns"
    yield ""
    yield "Each group lists the track and exact last voiced frame times in seconds."
    for pair, target in EXPECTED:
        if (pair, target) not in rows:
            continue
        grouped = defaultdict(lambda: defaultdict(list))
        for turn in rows[pair, target]["turns"]:
            reason = turn["status"]
            if reason == "done":
                continue
            if reason == "error" and turn.get("reason") in ERRORS:
                reason += " (" + turn["reason"] + ")"
            grouped[reason][turn["track"]].append(turn["audio_s"])
        yield ""
        yield f"### {pair} · {target}"
        yield ""
        if not grouped:
            yield "None."
        for reason, tracks in sorted(grouped.items()):
            groups = [f"{key} " + ", ".join(map(str, sorted(times)))
                      for key, times in sorted(tracks.items())]
            yield f"- **{reason}** · " + " · ".join(groups)


def metrics(pair, rows):
    both = [rows[pair, target] for target in TARGETS]
    if any(r["peak"] >= LIMIT or not r["translated"] for r in both):
        return None
    return dict(cer=mean(row["cer"][t][1] for row in both for t in "AB"),
                peak=max(r["peak"] for r in both), median=max(r["delay"][0] for r in both),
                tail=max(r["delay"][1] for r in both), meaning=MEANING[pair[2:]],
                coverage=tuple(r["translated"]/r["eligible"] for r in both))


def dominates(a, b):
    lower = ("cer", "peak", "median")
    return (all(a[k] <= b[k] for k in lower) and any(a[k] < b[k] for k in lower)
            and a["meaning"] >= b["meaning"]
            and all(x >= y for x, y in zip(a["coverage"], b["coverage"])))


def pareto(rows):
    yield "## Pair comparison"
    yield ""
    yield ("A pair dominates another if its mean normalized CER across both tracks and targets, "
           "worst peak and worst median are all no higher and at least one is lower. It must "
           "also preserve at least as many Round 1 meanings and match or improve coverage "
           "on each target. Worst p95 is shown separately. Only pairs below 7 GB with "
           "completed translations in both directions enter this comparison.")
    yield ""
    results = {p: metrics(p, rows) for p in PAIRS if all((p, t) in rows for t in TARGETS)}
    yield ("| Pair | Mean CER | Worst peak GB | Worst p50 s | Worst p95 s | "
           "Round 1 meaning | Coverage zh-CN / en | Dominated by |")
    yield "|---|---|---|---|---|---|---|---|"
    for p, m in results.items():
        if not m:
            yield f"| {p} | — | — | — | — | — | — | excluded |"
            continue
        better = [q for q, other in results.items() if other and dominates(other, m)]
        coverage = " / ".join(f"{value:.2%}" for value in m["coverage"])
        yield (f"| {p} | {m['cer']:.3%} | {m['peak']/1e9:.3f} | {m['median']:.3f} | "
               f"{m['tail']:.3f} | {m['meaning']}/40 | {coverage} | {', '.join(better) or 'none'} |")


SECTIONS = {"table": table, "pareto": pareto, "turns": exceptions}


def render(rows, section="all"):
    blocks = []
    missing = [f"{p}/{t}" for p, t in EXPECTED if (p, t) not in rows]
    if missing:
        blocks.append(f"**Partial results ({len(rows)}/24).** Missing " + ", ".join(missing) + ".")
    for name, function in SECTIONS.items():
        if section in ("all", name):
            blocks.append("\n".join(function(rows)))
    return "\n\n".join(blocks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--complete", action="store_true", help="Require all 24 measurements")
    parser.add_argument("--section", choices=["all", *SECTIONS], default="all")
    args = parser.parse_args()
    try:
        print(render(read_rows(complete=args.complete), args.section))
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.error(str(error) if type(error) is ValueError else "Invalid pair data")
