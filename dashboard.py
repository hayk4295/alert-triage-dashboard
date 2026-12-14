"""Turn a normalized JSON Lines alert export into an offline triage queue."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import sys

RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
STATES = ("open", "acknowledged", "closed")
FIELDS = {"id", "observed_at", "asset", "rule", "severity", "state"}


@dataclass(frozen=True)
class Alert:
    id: str
    observed_at: datetime
    asset: str
    rule: str
    severity: str
    state: str


def instant(value):
    if "T" not in value:
        raise ValueError("timestamp must contain T and a timezone")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return result.astimezone(timezone.utc)


def load(path):
    alerts = {}
    duplicate_count = 0
    with path.open(encoding="utf-8") as incoming:
        for number, line in enumerate(incoming, 1):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                if not isinstance(data, dict) or data.keys() != FIELDS:
                    raise ValueError("expected exactly " + ", ".join(sorted(FIELDS)))
                if any(not isinstance(v, str) or not v.strip() for v in data.values()):
                    raise ValueError("all fields must be nonempty strings")
                if data["severity"] not in RANK or data["state"] not in STATES:
                    raise ValueError("unknown severity or state")
                data["observed_at"] = instant(data["observed_at"])
                alert = Alert(**data)
                if alert.id in alerts:
                    if alerts[alert.id] != alert:
                        raise ValueError("same ID has conflicting fields")
                    duplicate_count += 1
                else:
                    alerts[alert.id] = alert
            except (ValueError, OverflowError, TypeError) as exc:
                raise ValueError(f"line {number}: {exc}") from exc
    return list(alerts.values()), duplicate_count


def group(alerts, min_severity, states, since):
    groups = defaultdict(list)
    matched = 0
    for a in alerts:
        if a.state not in states or RANK[a.severity] < RANK[min_severity]:
            continue
        if since is not None and a.observed_at < since:
            continue
        groups[a.asset, a.rule].append(a)
        matched += 1
    # Priority belongs to the highest-severity matching alert, not the newest alert.
    ordered = sorted(groups.items())
    # Stable sorts keep asset and rule alphabetical within time/priority ties.
    ordered.sort(key=lambda pair: max(a.observed_at for a in pair[1]), reverse=True)
    ordered.sort(key=lambda pair: max(RANK[a.severity] for a in pair[1]), reverse=True)
    return [rows for _, rows in ordered], matched


def render(groups, matched, total, duplicates, filters):
    table = []
    for rows in groups:
        severity = max(rows, key=lambda a: RANK[a.severity]).severity
        newest = max(a.observed_at for a in rows)
        states = Counter(a.state for a in rows)
        memberships = ", ".join(f"{s}: {states[s]}" for s in STATES if states[s])
        ids = ", ".join(sorted(a.id for a in rows))
        first = rows[0]
        cells = (severity, first.asset, first.rule, str(len(rows)),
                 newest.isoformat(), memberships, ids)
        table.append("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in cells) + "</tr>")
    body = "\n".join(table) or '<tr><td colspan="7">No alerts match these filters.</td></tr>'
    label = "group" if len(groups) == 1 else "groups"
    return f"""<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Alert Triage Dashboard</title>
<style>
body {{font: 1rem system-ui; margin: 2rem; color: #182330; background: #f4f7fb}}
main {{max-width: 75rem; margin: auto}}
.queue {{overflow-x: auto}}
table {{border-collapse: collapse; width: 100%; background: white}}
th, td {{padding: .65rem; text-align: left; border-bottom: 1px solid #cad5e0; overflow-wrap: anywhere}}
th {{background: #203452; color: white}}
</style>
<main><h1>Alert Triage Dashboard</h1>
<p>{matched} matching of {total} unique alerts in {len(groups)} {label}.
Repeated records ignored: {duplicates}.</p>
<p>{escape(filters)}</p>
<div class="queue"><table>
<caption>Queue ordered by severity, then most recent alert</caption>
<thead><tr><th scope="col">Priority</th><th scope="col">Asset</th><th scope="col">Rule</th>
<th scope="col">Count</th><th scope="col">Last seen (UTC)</th><th scope="col">States</th>
<th scope="col">Alert IDs</th></tr></thead>
<tbody>{body}</tbody></table></div></main></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("alerts", type=Path)
    parser.add_argument("output", type=Path, help="new HTML path; will not overwrite")
    parser.add_argument("--min-severity", choices=RANK, default="low")
    parser.add_argument("--state", choices=STATES, action="append",
                        help="repeat to choose several; defaults to open and acknowledged")
    parser.add_argument("--since", help="inclusive timestamp with timezone")
    args = parser.parse_args()
    try:
        since = instant(args.since) if args.since else None
        states = set(args.state or ("open", "acknowledged"))
        alerts, duplicates = load(args.alerts)
        groups, matched = group(alerts, args.min_severity, states, since)
        names = ", ".join(s for s in STATES if s in states)
        filters = f"Minimum severity: {args.min_severity}. States: {names}."
        if since:
            filters += f" Since (inclusive): {since.isoformat()}."
        html = render(groups, matched, len(alerts), duplicates, filters)
        with args.output.open("x", encoding="utf-8") as out:
            out.write(html)
    except (ValueError, OverflowError, OSError) as exc:
        print(f"dashboard: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote dashboard with {len(groups)} grouped rows to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
