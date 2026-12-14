# Alert Triage Dashboard

Turn a normalized JSON Lines alert export into a static HTML queue. Use it to
spot which asset and rule need attention first without contacting any systems.
It does not fetch, acknowledge, close, or send alerts.

Python 3.10+, no dependencies. Try it with fictional data:

```sh
python dashboard.py alerts.example.jsonl triage.html
python dashboard.py alerts.example.jsonl triage-high.html --min-severity high
python -m unittest -v
```

Open the HTML locally. The default queue has three matching alerts in two
groups out of four unique alerts. The older database backup group still ranks
above the later API alert because it contains a critical alert. It has two
matching records, one open and one acknowledged; the repeated input line
does not inflate it. Filtering at high drops the medium record even though
it shares that rule.

## Export format and ordering

Each line is a JSON object with exactly six string fields: **id**, **observed_at**
(ISO timestamp with timezone), **asset**, **rule**, **severity**
(low, medium, high, critical), and **state** (open, acknowledged, closed).
This is a snapshot format. An ID repeated with equivalent parsed fields is
counted once; conflicting repetitions fail with a line number. Normalize
historical state changes to a single selected state before exporting.

Filters apply to individual alerts before grouping by the exact asset/rule
pair. Open and acknowledged are included by default; use repeated
`--state` flags to choose others. Optional `--since 2026-12-14T09:12:00Z`
is inclusive and compares UTC instants. Groups sort by their highest
matching severity, latest matching time, then asset and rule name. An
empty queue is a valid report. Invalid input or a write failure exits 2;
existing files are not replaced.

HTML escapes all input and contains no scripts or external resources. It
includes asset names and IDs, so keep real reports private and don't put
sensitive alert payloads into the six fields.

## Exercise

Run the sample with `--state closed` and confirm only the disk warning appears.
Then append a new open high alert for another asset with a later timestamp
than the API record. Generate a new report. The database should still lead,
but the new high group should appear above the original high group.
