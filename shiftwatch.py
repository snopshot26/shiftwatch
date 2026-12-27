"""Compare two CSV snapshots using distributional distances and missingness."""

import argparse
import csv
import html
import json
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile


def read(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        keys = next(rows, [])
        if not keys or not all(k.strip() for k in keys) or len(set(keys)) != len(keys):
            raise ValueError("Expected a header with unique nonempty names")
        columns = {key: [] for key in keys}
        for number, row in enumerate(rows, 2):
            if len(row) != len(keys):
                raise ValueError(f"Wrong field count at record {number}")
            for key, item in zip(keys, row):
                columns[key].append(item.strip())
        if not columns[keys[0]]:
            raise ValueError("No records")
        return columns


def distance(left, right, numeric):
    """KS for numeric samples, total variation for categorical samples."""

    def counts(values):
        if not numeric:
            return Counter(values)
        numbers = Counter()
        for value in values:
            # Decimal silently removes underscores even outside digit groups.
            if isinstance(value, str) and re.search(r"(?<!\d)_|_(?!\d)", value):
                raise ValueError("Invalid number")
            try:
                number = Decimal(value)
            except InvalidOperation as exc:
                raise ValueError("Invalid number") from exc
            if not number.is_finite():
                raise ValueError("Non-finite number")
            numbers[number] += 1
        return numbers

    a, b = counts(left), counts(right)
    if not a or not b:
        return None
    n, m = len(left), len(right)
    keys = a.keys() | b.keys()
    if not numeric:
        return sum(abs(a[x] * m - b[x] * n) for x in keys) / (2 * n * m)
    delta = peak = 0
    for x in sorted(keys):
        delta += a[x] * m - b[x] * n
        peak = max(peak, abs(delta))
    return peak / (n * m)


def compare(base, current, numeric, threshold):
    if base.keys() != current.keys() or not set(numeric) <= base.keys():
        raise ValueError("Column mismatch or unknown numeric field")
    if not 0 < threshold <= 1:
        raise ValueError("Threshold must be in (0, 1]")
    results = []
    for key, old in base.items():
        new = current[key]
        a, b = [x for x in old if x], [x for x in new if x]
        # Compare proportions before rounding so threshold ties stay exact.
        change = len(a) * len(new) - len(b) * len(old)
        gap = abs(change) / (len(old) * len(new))
        direction = "unchanged"
        if change:
            direction = "increased" if change > 0 else "decreased"
        score = distance(a, b, key in numeric)
        results.append(
            dict(
                column=key,
                metric="KS" if key in numeric else "TV",
                distance=score,
                baseline_missing_rate=(len(old) - len(a)) / len(old),
                current_missing_rate=(len(new) - len(b)) / len(new),
                missing_direction=direction,
                missing_gap=gap,
                status=(
                    "review" if score is None or max(score, gap) >= threshold else "ok"
                ),
            )
        )
    return dict(
        baseline=len(next(iter(base.values()))),
        current=len(next(iter(current.values()))),
        threshold=threshold,
        features=results,
    )


def render(report):
    def cell(x):
        if x is None:
            return "No sample"
        return f'<meter min="0" max="1" value="{x}"></meter> {x:.3f}'

    rows = "".join(
        f"<tr><th>{html.escape(r['column'])}</th><td>{r['metric']}</td>"
        f"<td>{cell(r['distance'])}</td>"
        f"<td>{r['baseline_missing_rate']:.2%} → {r['current_missing_rate']:.2%}"
        f"<br><small>{r['missing_direction']}</small></td>"
        f"<td>{cell(r['missing_gap'])}</td>"
        f'<td class="{r["status"]}">{r["status"]}</td></tr>'
        for r in report["features"]
    )
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shiftwatch · Drift report</title>
<style>
body{{background:#0b1020;color:#f3f2ff;font:16px system-ui;margin:7vw auto;width:min(90%,940px)}}
h1{{font-size:clamp(32px,6vw,64px);letter-spacing:-.05em;margin:.3em 0}}
p,thead,small{{color:#b9c3df}}strong,.ok{{color:#61ebc0}}.review{{color:#ffb380}}
div{{overflow:auto}}table{{border-collapse:collapse;width:100%;white-space:nowrap}}
th,td{{text-align:left;padding:20px 12px;border-bottom:1px solid #313956;font-variant-numeric:tabular-nums}}
meter{{width:8em;accent-color:#82aaff}}td:last-child{{font-weight:bold}}
</style><strong>SHIFTWATCH / DATA QUALITY</strong><h1>Feature drift</h1>
<p>{report["baseline"]} baseline rows &nbsp; / &nbsp; {report["current"]} current rows &nbsp; / &nbsp; review at {report["threshold"]}</p>
<div><table><thead><tr><th>Field</th><th>Metric</th><th>Distance</th><th>Missing<br>Baseline → current</th><th>Missing gap</th><th>Status</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p>KS compares cumulative numeric distributions. TV compares category shares.
The missing gap is the absolute change in the fraction of empty values.
A missing sample always needs review.</p></html>"""


def write_report(path, report, inputs):
    # Follow report symlinks, then check file identity for hard links too.
    try:
        path = path.resolve()
    except RuntimeError as exc:  # Symlink loop on Python < 3.13
        raise ValueError("Cannot resolve report path") from exc
    if path.is_symlink():
        raise ValueError("Cannot resolve report path")
    if path.exists():
        if any(path.samefile(source) for source in inputs):
            raise ValueError("Report path must differ from input files")
        if not path.is_file():
            raise ValueError("Expected a regular report file")

    stream = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    )
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(render(report))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--numeric", action="append", default=[], metavar="COLUMN")
    parser.add_argument("--threshold", type=float, default=0.2)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(
            read(args.baseline), read(args.current), args.numeric, args.threshold
        )
        if args.html:
            write_report(args.html, result, (args.baseline, args.current))
        print(json.dumps(result, indent=2))
        return int(any(row["status"] == "review" for row in result["features"]))
    except (OSError, csv.Error, ValueError) as exc:
        print(f"shiftwatch: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
