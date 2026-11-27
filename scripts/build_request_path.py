#!/usr/bin/env python3
"""Generate dashboards/exchange/exchange-request-path.json (one Grafana 12.1 Canvas panel).

    python3 scripts/build_request_path.py           # write the JSON
    python3 scripts/build_request_path.py --check   # exit 1 if the committed JSON differs from this script

This script is the source of that dashboard: change the layout or a query here, never in the Grafana UI.
A UI edit pulled with pull.sh would be overwritten by the next run of this script.
"""
import json
import pathlib
import sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "dashboards" / "exchange" / "exchange-request-path.json"
CHECK = "--check" in sys.argv[1:]
DS = {"type": "prometheus", "uid": "VictoriaMetrics"}
RATE = "[$__rate_interval]"
NOT_ACTUATOR = 'uri!~"/actuator.*"'


def up_guard(job):
    # Empty (n/a) while the app is down, so a lazily created counter shows 0 only when the app runs.
    return f'and on() (count(up{{job="{job}"}} == 1) > 0)'


queries = []


BIDDERS = ("alpha", "beta", "gamma")
MISSING = -1  # every real value is >= 0; the value mapping shows -1 as "n/a"


def query(legend, expr):
    # A Canvas element whose field is absent shows "Field not found", and noValue doesn't apply. So every
    # query always returns its series: the sentinel fills in exactly the series the real query lacks.
    if "{{bidder}}" in legend:
        fallback = " or ".join(f'label_replace(vector({MISSING}), "bidder", "{bidder}", "", "")' for bidder in BIDDERS)
    else:
        fallback = f"vector({MISSING})"
    queries.append({"datasource": DS, "expr": f"({expr}) or {fallback}", "legendFormat": legend, "instant": True,
                    "range": False, "refId": f"Q{len(queries)}"})


for job in ("exchange", "bidders"):
    selector = f'job="{job}", {NOT_ACTUATOR}'
    query(f"{job} up", f'count(up{{job="{job}"}} == 1)')
    query(f"{job} rps", f"sum(rate(http_server_requests_seconds_count{{{selector}}}{RATE})) {up_guard(job)}")
    query(f"{job} p99", f"histogram_quantile(0.99, sum by (le) (rate(http_server_requests_seconds_bucket{{{selector}}}{RATE})))")
    query(f"{job} cpu", f'sum(process_cpu_usage{{job="{job}"}} * on(instance) system_cpu_count{{job="{job}"}})')
    query(f"{job} memory", f'sum(jvm_memory_used_bytes{{job="{job}"}})')
    query(f"{job} mongo rate", f'sum(rate(mongodb_driver_commands_seconds_count{{job="{job}"}}{RATE})) {up_guard(job)}')
    query(f"{job} mongo avg", f'sum(rate(mongodb_driver_commands_seconds_sum{{job="{job}"}}{RATE})) '
                              f'/ (sum(rate(mongodb_driver_commands_seconds_count{{job="{job}"}}{RATE})) > 0)')

for legend, metric in (("bid", "exchange_wins_total"), ("no bid", "exchange_nobid_total"),
                       ("rejected", "exchange_reject_total")):
    query(legend, f"(sum(rate({metric}{RATE})) or vector(0)) {up_guard('exchange')}")

calls = f"sum by (bidder) (rate(exchange_bidder_requests_total{RATE}))"
query("{{bidder}} calls", calls)
query("{{bidder}} timeout",
      f'(sum by (bidder) (rate(exchange_bidder_requests_total{{outcome="TIMEOUT"}}{RATE})) or 0 * {calls}) / {calls}')
query("{{bidder}} win share",
      f"(sum by (bidder) (rate(exchange_wins_total{RATE})) or 0 * {calls}) "
      f"/ ignoring(bidder) group_left() (sum(rate(exchange_wins_total{RATE})) > 0)")
query("bidder calls total", f"sum(rate(exchange_bidder_requests_total{RATE})) {up_guard('exchange')}")
query("mongo wait queue", 'max(mongodb_driver_pool_waitqueuesize{job=~"exchange|bidders"})')

# ---------------------------------------------------------------- field units and thresholds
def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": "text", "value": None}]
            + [{"color": color, "value": value} for color, value in pairs]}


def override(matcher, unit, decimals=None, thresholds=None, by_regex=False):
    properties = [{"id": "unit", "value": unit}]
    if decimals is not None:
        properties.append({"id": "decimals", "value": decimals})
    if thresholds is not None:
        properties.append({"id": "thresholds", "value": thresholds})
    return {"matcher": {"id": "byRegexp" if by_regex else "byName", "options": matcher}, "properties": properties}


latency_steps = steps(("orange", 0.25), ("red", 0.35))  # the auction deadlines are 250-350 ms
overrides = [
    override(".* up$", "none", 0, by_regex=True),
    override(".* rps$|^bid$|^no bid$|^rejected$|.* calls$|^bidder calls total$", "reqps", 1, by_regex=True),
    override(".* p99$", "s", 0, latency_steps, by_regex=True),
    override(".* cpu$", "suffix: cores", 2, by_regex=True),
    override(".* memory$", "decbytes", 0, by_regex=True),
    override(".* mongo rate$", "ops", 2, by_regex=True),
    override(".* mongo avg$", "s", 2, by_regex=True),
    override(".* timeout$", "percentunit", 1, steps(("orange", 0.05), ("red", 0.20)), by_regex=True),
    override(".* win share$", "percentunit", 1, by_regex=True),
    override("mongo wait queue", "none", 0),
]

# ---------------------------------------------------------------- canvas elements
elements = []
BORDER = "#8e8e8e"


def placement(left, top, width, height):
    return {"left": left, "top": top, "width": width, "height": height, "rotation": 0}


def base(kind, name, left, top, width, height, config, background="transparent", border_width=0, connections=None):
    element = {
        "type": kind, "name": name, "config": config,
        "background": {"color": {"fixed": background}},
        "border": {"color": {"fixed": BORDER}, "width": border_width, "radius": 8},
        "constraint": {"horizontal": "left", "vertical": "top"},
        "placement": placement(left, top, width, height),
        "links": [], "oneClickMode": "off",
    }
    if connections:
        element["connections"] = connections
    elements.append(element)


def box(name, left, top, width, height, connections=None):
    base("rectangle", name, left, top, width, height,
         {"align": "center", "valign": "middle", "color": {"fixed": "text"}, "size": 14,
          "text": {"mode": "fixed", "fixed": ""}},
         background="transparent", border_width=2, connections=connections)


def text(name, value, left, top, width, height=24, size=14, align="left", weight_title=False):
    base("text", name, left, top, width, height,
         {"align": align, "valign": "middle", "color": {"fixed": "text"}, "size": size + (4 if weight_title else 0),
          "text": {"mode": "fixed", "fixed": value}})


def value(field, left, top, width, height=24, size=14, align="right"):
    base("metric-value", f"value {field}", left, top, width, height,
         {"align": align, "valign": "middle", "color": {"fixed": "text", "field": field}, "size": size,
          "text": {"mode": "field", "field": field, "fixed": ""}})


def arrow(target, source_y=0.0, target_x=-1.0, target_y=0.0, source_x=1.0):
    return {"source": {"x": source_x, "y": source_y}, "target": {"x": target_x, "y": target_y},
            "targetName": target, "color": {"fixed": BORDER}, "size": {"fixed": 2, "min": 1, "max": 10},
            "path": "straight"}


def labelled_rows(prefix_left, top, width, rows, label_width=150):
    for index, (label, field) in enumerate(rows):
        row_top = top + index * 28
        text(f"label {field}", label, prefix_left, row_top, label_width)
        value(field, prefix_left + label_width, row_top, width - label_width)


# Clients and gateway: boxes without numbers.
box("Clients", 20, 120, 170, 120, [arrow("Gateway")])
text("title clients", "Clients", 30, 140, 150, 30, align="center", weight_title=True)
text("note clients", "load generator, no metrics", 30, 180, 150, 40, size=12, align="center")

box("Gateway", 270, 120, 170, 120, [arrow("Exchange", source_y=0.33, target_y=0.66)])
text("title gateway", "API gateway", 280, 140, 150, 30, align="center", weight_title=True)
text("note gateway", "kind: Envoy, EKS: ALB, local: none. Not scraped", 280, 175, 150, 55, size=12, align="center")
value("exchange rps", 192, 150, 76, 24, size=13, align="center")  # on the arrow from the clients: what the exchange received

# Exchange.
EX_LEFT, EX_TOP, EX_WIDTH = 560, 40, 330
box("Exchange", EX_LEFT, EX_TOP, EX_WIDTH, 310, [arrow("Bidders", source_y=0.6, target_y=0.75),
                                                  arrow("MongoDB", source_x=0.0, source_y=-1.0, target_x=-0.5, target_y=1.0)])
text("title exchange", "Exchange", EX_LEFT + 15, EX_TOP + 8, 300, 30, weight_title=True)
labelled_rows(EX_LEFT + 15, EX_TOP + 44, EX_WIDTH - 30, [
    ("instances up", "exchange up"),
    ("requests", "exchange rps"),
    ("p99 latency", "exchange p99"),
    ("200 with a bid", "bid"),
    ("204 no bid", "no bid"),
    ("rejected", "rejected"),
    ("CPU", "exchange cpu"),
    ("memory (JVM)", "exchange memory"),
])
value("bidder calls total", 905, 100, 110, 24, size=13, align="center")  # on the arrow into the bidders

# Bidders.
BI_LEFT, BI_TOP, BI_WIDTH = 1030, 40, 470
box("Bidders", BI_LEFT, BI_TOP, BI_WIDTH, 310, [arrow("MongoDB", source_x=0.0, source_y=-1.0, target_x=0.5, target_y=1.0)])
text("title bidders", "Bidders", BI_LEFT + 15, BI_TOP + 8, 300, 30, weight_title=True)
labelled_rows(BI_LEFT + 15, BI_TOP + 44, 300, [
    ("instances up", "bidders up"),
    ("requests", "bidders rps"),
    ("p99 latency", "bidders p99"),
    ("CPU", "bidders cpu"),
    ("memory (JVM)", "bidders memory"),
])
TABLE_TOP = BI_TOP + 44 + 5 * 28 + 6
columns = [("bidder", 90), ("calls", 120), ("timeout", 110), ("win share", 110)]
column_left = BI_LEFT + 15
for header, width in columns:
    text(f"header {header}", header, column_left, TABLE_TOP, width, size=12, align="left" if header == "bidder" else "right")
    column_left += width
for row_index, bidder in enumerate(("alpha", "beta", "gamma")):
    row_top = TABLE_TOP + 26 + row_index * 26
    text(f"name {bidder}", bidder, BI_LEFT + 15, row_top, 90)
    value(f"{bidder} calls", BI_LEFT + 15 + 90, row_top, 120)
    value(f"{bidder} timeout", BI_LEFT + 15 + 210, row_top, 110)
    value(f"{bidder} win share", BI_LEFT + 15 + 320, row_top, 110)

# MongoDB, under both apps.
MO_LEFT, MO_TOP, MO_WIDTH = 760, 420, 520
box("MongoDB", MO_LEFT, MO_TOP, MO_WIDTH, 170)
text("title mongo", "MongoDB (as the apps' drivers see it)", MO_LEFT + 15, MO_TOP + 8, 490, 30, weight_title=True)
text("header mongo rate", "commands", MO_LEFT + 165, MO_TOP + 44, 160, size=12, align="right")
text("header mongo avg", "avg time", MO_LEFT + 325, MO_TOP + 44, 170, size=12, align="right")
for row_index, job in enumerate(("exchange", "bidders")):
    row_top = MO_TOP + 70 + row_index * 28
    text(f"mongo name {job}", job, MO_LEFT + 15, row_top, 150)
    value(f"{job} mongo rate", MO_LEFT + 165, row_top, 160)
    value(f"{job} mongo avg", MO_LEFT + 325, row_top, 170)
text("label mongo wait queue", "pool wait queue (max)", MO_LEFT + 15, MO_TOP + 128, 250)
value("mongo wait queue", MO_LEFT + 325, MO_TOP + 128, 170)

canvas = {
    "id": 1, "type": "canvas", "title": "Request path", "datasource": DS,
    "description": "Clients → gateway → exchange → bidders, with MongoDB under both apps. Every query filters on `job` "
                   "only, so it works on the laptop, kind and EKS. n/a = the part does not run or has no data.",
    "gridPos": {"h": 17, "w": 24, "x": 0, "y": 0},
    "targets": queries,
    "fieldConfig": {"defaults": {"noValue": "n/a", "thresholds": steps(), "color": {"mode": "thresholds"},
                                 "mappings": [{"type": "value", "options": {str(MISSING): {"text": "n/a", "index": 0}}}]},
                    "overrides": overrides},
    "options": {
        "inlineEditing": False, "showAdvancedTypes": True, "panZoom": False, "infinitePan": False,
        "root": {
            "type": "frame", "name": "Element root", "elements": elements,
            "background": {"color": {"fixed": "transparent"}},
            "border": {"color": {"fixed": "dark-green"}},
            "constraint": {"horizontal": "left", "vertical": "top"},
            "placement": {"left": 0, "top": 0, "width": 100, "height": 100, "rotation": 0},
        },
    },
}

dashboard = {
    "uid": "exchange-request-path", "title": "Exchange request path",
    "description": "The SSP request path as boxes and arrows with live numbers (Canvas). "
                   "Source: ssp-ming-monitoring/dashboards/exchange/exchange-request-path.json",
    "tags": ["exchange", "bidders", "ssp-ming"], "editable": True, "graphTooltip": 0,
    "time": {"from": "now-15m", "to": "now"}, "refresh": "10s", "timezone": "browser",
    "schemaVersion": 41, "templating": {"list": []}, "annotations": {"list": []}, "links": [],
    "panels": [canvas],
}
rendered = json.dumps(dashboard, indent=2) + "\n"
if CHECK:
    if not OUT.exists() or OUT.read_text() != rendered:
        print(f"{OUT.name} differs from scripts/build_request_path.py. Run the script without --check.", file=sys.stderr)
        sys.exit(1)
    print(f"{OUT.name} matches the script.")
else:
    OUT.write_text(rendered)
    print(f"{len(queries)} queries, {len(elements)} elements → {OUT.relative_to(OUT.parents[2])}")
