#!/usr/bin/env python3
# quiz_timeline.py - Render an SVG timeline of a Moodle quiz attempt from a log export.
#
# Copyright (C) 2026 Stephan Robotta <stephan.robotta@bfh.ch>
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""Read a Moodle quiz log CSV and draw, for every quiz attempt it contains, an
SVG chart of the pages the user visited over time.

The x-axis is the timeline (quiz start .. submit), the y-axis is the quiz page
the user was on.  Every datapoint carries a hover tooltip with the exact time,
IP address(es) and action(s).  Log entries that share the very same timestamp
are merged into one datapoint and their actions are concatenated.

An attempt is detected via the ``attempt with id 'N'`` reference that Moodle
writes into the event description, so unrelated rows (access denied, course
module viewed, ...) are ignored automatically.  The attempt is bounded by the
"started" and "submitted" events.

Usage:
    python3 -I quiz_timeline.py logs_XYZ.csv [-o out.svg]
"""

import argparse
import csv
import html
import re
import sys
from datetime import datetime

# --------------------------------------------------------------------------- #
# Per-language configuration of the Moodle log export.
#
# To support another language of the Moodle interface, add one entry below -
# nothing else in the script needs to change:
#   * "columns" maps the (lower-cased) column header of that language to the
#     logical column we need.
#   * "months"  maps that language's month names to a number, for exports that
#     spell the date out ("26. November 2026, ..."). Leave it empty for
#     languages that use a purely numeric date ("26/11/26, ...").
# --------------------------------------------------------------------------- #
LANGUAGES = {
    "english": {
        "columns": {
            "time": "time",
            "event": "event name",
            "description": "description",
            "ip": "ip address",
        },
        "months": {
            "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
            "june": 6, "july": 7, "august": 8, "september": 9, "october": 10,
            "november": 11, "december": 12,
        },
    },
    "german": {
        "columns": {
            "time": "zeit",
            "event": "ereignisname",
            "description": "beschreibung",
            "ip": "ip-adresse",
        },
        "months": {
            "januar": 1, "februar": 2, "märz": 3, "marz": 3, "april": 4,
            "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9,
            "oktober": 10, "november": 11, "dezember": 12,
        },
    },
    "french": {
        "columns": {
            "time": "heure",
            "event": "nom de l’événement",
            "description": "description",
            "ip": "adresse ip",
        },
        "months": {
            "janv.": 1, "févr.": 2, "mars": 3, "avr.": 4, "mai": 5,
            "juin": 6, "juil.": 7, "août": 8, "sept.": 9, "oct.": 10,
            "nov.": 11, "déc.": 12,
        },
    },
}

# Derived lookups collected from every configured language.
COLUMN_ALIASES = {name: key
                  for lang in LANGUAGES.values()
                  for key, name in lang["columns"].items()}
MONTH_NAMES = {name: num
               for lang in LANGUAGES.values()
               for name, num in lang["months"].items()}

# These regexes are applied to the event *description*, which Moodle always
# keeps in English - even in a localised export - so they are language
# independent and need no per-language variants.
RE_ATTEMPT = re.compile(r"attempt with id '(\d+)'")
RE_PAGE = re.compile(r"page '(\d+)'")
RE_STARTED = re.compile(r"has started the attempt", re.IGNORECASE)
RE_SUBMITTED = re.compile(r"has submitted the attempt", re.IGNORECASE)

# Palette (colour-blind friendly) for multiple attempts in one file.
SERIES_COLORS = [
    "#2563eb", "#d97706", "#059669", "#db2777", "#7c3aed", "#0891b2",
]


def parse_time(value):
    """Parse a Moodle timestamp in either exported layout.

    Spelled-out month (e.g. German/English long format):
        '26. November 2026, 09:02:46'
    Spelled-out month, no day period, 2-digit year (e.g. French short format):
        '26 nov. 26, 09:02:46'
    Numeric day/month/year (e.g. English short format):
        '26/11/26, 08:32:45'  or  '26/11/2026 08:32:45'
    """
    value = value.strip()

    # Spelled-out month name. The period after the day is optional (German
    # writes '26.', French writes '26') and the year may be 2- or 4-digit.
    m = re.match(
        r"(\d{1,2})\.?\s+([^\d\s]+)\s+(\d{2,4})[,\s]+(\d{1,2}):(\d{2}):(\d{2})",
        value,
    )
    if m:
        day, month_name, year, hh, mm, ss = m.groups()
        month = MONTH_NAMES.get(month_name.strip().lower())
        if month is None:
            raise ValueError(f"unknown month name: {month_name!r}")
        year = int(year)
        if year < 100:
            year += 2000
        return datetime(year, month, int(day), int(hh), int(mm), int(ss))

    # Numeric day/month/year (two- or four-digit year, '/' or '.' separators).
    m = re.match(
        r"(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})[,\s]+(\d{1,2}):(\d{2}):(\d{2})",
        value,
    )
    if m:
        day, month, year, hh, mm, ss = (int(x) for x in m.groups())
        if year < 100:
            year += 2000
        return datetime(year, month, day, hh, mm, ss)

    raise ValueError(f"unrecognised timestamp: {value!r}")


def find_columns(header):
    """Map the columns we need, tolerating any configured language's headers."""
    lowered = [h.strip().lower().lstrip("﻿") for h in header]
    idx = {}
    for i, h in enumerate(lowered):
        key = COLUMN_ALIASES.get(h)
        if key is not None and key not in idx:
            idx[key] = i
    # Sensible positional fallback for the canonical Moodle export layout.
    defaults = {"time": 0, "event": 5, "description": 6, "ip": 8}
    for key, default in defaults.items():
        idx.setdefault(key, default)
    return idx


def read_events(path):
    """Return the list of attempt-related events grouped by attempt id."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        rows = list(reader)
    if not rows:
        raise SystemExit("empty file")

    cols = find_columns(rows[0])
    attempts = {}
    for row in rows[1:]:
        if len(row) <= max(cols.values()):
            continue
        desc = row[cols["description"]]
        m = RE_ATTEMPT.search(desc)
        if not m:
            continue  # not part of an attempt (e.g. access denied / module view)
        attempt_id = m.group(1)
        try:
            when = parse_time(row[cols["time"]])
        except ValueError:
            continue
        page_m = RE_PAGE.search(desc)
        event = {
            "time": when,
            "event": row[cols["event"]].strip(),
            "ip": row[cols["ip"]].strip(),
            "page": int(page_m.group(1)) if page_m else None,
            # Detected from the (always English) description, not the localised
            # event-name column.
            "is_start": bool(RE_STARTED.search(desc)),
            "is_end": bool(RE_SUBMITTED.search(desc)),
        }
        attempts.setdefault(attempt_id, []).append(event)
    return attempts


def build_datapoints(events):
    """Merge events that share a timestamp and carry the page forward.

    Returns a list of datapoints sorted by time, each with:
    time, page, ips (list), actions (list), is_start, is_end.
    """
    events = sorted(events, key=lambda e: e["time"])

    # Group by exact timestamp, concatenating actions / ips.
    groups = []
    for ev in events:
        if groups and groups[-1]["time"] == ev["time"]:
            g = groups[-1]
        else:
            g = {"time": ev["time"], "pages": [], "ips": [], "actions": [],
                 "is_start": False, "is_end": False}
            groups.append(g)
        if ev["page"] is not None:
            g["pages"].append(ev["page"])
        if ev["ip"] and ev["ip"] not in g["ips"]:
            g["ips"].append(ev["ip"])
        g["actions"].append(ev["event"])
        if ev["is_start"]:
            g["is_start"] = True
        if ev["is_end"]:
            g["is_end"] = True

    # Resolve the page for each group: explicit page wins, otherwise carry the
    # last known page forward (submit / grading events have no page number).
    last_page = None
    points = []
    for g in groups:
        if g["pages"]:
            page = max(g["pages"])
        elif last_page is not None:
            page = last_page
        else:
            page = 1  # first event has no page yet -> assume page 1
        last_page = page
        points.append({
            "time": g["time"],
            "page": page,
            "ips": g["ips"],
            "actions": g["actions"],
            "is_start": g["is_start"],
            "is_end": g["is_end"],
        })
    return points


# --------------------------------------------------------------------------- #
# SVG rendering
# --------------------------------------------------------------------------- #

WIDTH = 1100
HEIGHT = 560
MARGIN_L = 70
MARGIN_R = 40
MARGIN_T = 70
MARGIN_B = 90
CHAR_W = 6.3          # approx width of one char at the tooltip font size
TIP_FONT = 11
TIP_LINE = 15


def esc(text):
    return html.escape(str(text), quote=True)


def fmt_time(dt):
    return dt.strftime("%H:%M:%S")


def render_svg(attempts, title):
    plot_w = WIDTH - MARGIN_L - MARGIN_R
    plot_h = HEIGHT - MARGIN_T - MARGIN_B

    # Global scales across all attempts so several series share one coordinate
    # system.
    all_points = [p for pts in attempts.values() for p in pts]
    tmin = min(p["time"] for p in all_points)
    tmax = max(p["time"] for p in all_points)
    pmin = min(p["page"] for p in all_points)
    pmax = max(p["page"] for p in all_points)
    span = (tmax - tmin).total_seconds() or 1.0

    def sx(dt):
        return MARGIN_L + (dt - tmin).total_seconds() / span * plot_w

    def sy(page):
        if pmax == pmin:
            return MARGIN_T + plot_h / 2
        return MARGIN_T + (pmax - page) / (pmax - pmin) * plot_h

    out = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
        f'height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'font-family="Segoe UI, Helvetica, Arial, sans-serif">'
    )
    out.append(f"""<style>
    .grid {{ stroke: #e5e7eb; stroke-width: 1; }}
    .axis {{ stroke: #334155; stroke-width: 1.5; }}
    .axlab {{ fill: #475569; font-size: 11px; }}
    .axtitle {{ fill: #334155; font-size: 13px; font-weight: 600; }}
    .title {{ fill: #0f172a; font-size: 18px; font-weight: 700; }}
    .subtitle {{ fill: #64748b; font-size: 12px; }}
    .hit {{ fill: #000; opacity: 0; cursor: pointer; }}
    .halo {{ fill: none; stroke-width: 2.5; opacity: 0; transition: opacity .08s ease; }}
    .pt:hover .halo {{ opacity: 1; }}
    .tip {{ opacity: 0; pointer-events: none; transition: opacity .08s ease; }}
    .pt:hover .tip {{ opacity: 1; }}
    .tipbg {{ fill: #0f172a; opacity: .94; rx: 6; }}
    .tiptxt {{ fill: #f1f5f9; font-size: {TIP_FONT}px; }}
    .tiptxt.k {{ fill: #94a3b8; }}
    </style>""")

    # Title / subtitle.
    out.append(f'<text class="title" x="{MARGIN_L}" y="30">{esc(title)}</text>')
    date_lbl = tmin.strftime("%d.%m.%Y")
    dur = tmax - tmin
    mins = int(dur.total_seconds() // 60)
    secs = int(dur.total_seconds() % 60)
    out.append(
        f'<text class="subtitle" x="{MARGIN_L}" y="50">'
        f'{esc(date_lbl)} &#183; start {esc(fmt_time(tmin))} &#183; '
        f'submit {esc(fmt_time(tmax))} &#183; duration {mins}m {secs}s</text>'
    )

    # --- Grid + y-axis (pages, integer ticks) ---
    for page in range(pmin, pmax + 1):
        y = sy(page)
        out.append(f'<line class="grid" x1="{MARGIN_L}" y1="{y:.1f}" '
                   f'x2="{MARGIN_L + plot_w}" y2="{y:.1f}"/>')
        out.append(f'<text class="axlab" x="{MARGIN_L - 10}" y="{y + 4:.1f}" '
                   f'text-anchor="end">{page}</text>')

    # --- x-axis (time ticks) ---
    n_ticks = 8
    for i in range(n_ticks):
        frac = i / (n_ticks - 1)
        secs_at = span * frac
        dt = tmin.fromtimestamp(tmin.timestamp() + secs_at)
        x = MARGIN_L + frac * plot_w
        out.append(f'<line class="grid" x1="{x:.1f}" y1="{MARGIN_T}" '
                   f'x2="{x:.1f}" y2="{MARGIN_T + plot_h}"/>')
        out.append(f'<text class="axlab" x="{x:.1f}" y="{MARGIN_T + plot_h + 20:.1f}" '
                   f'text-anchor="middle">{esc(fmt_time(dt))}</text>')

    # Axis lines.
    out.append(f'<line class="axis" x1="{MARGIN_L}" y1="{MARGIN_T}" '
               f'x2="{MARGIN_L}" y2="{MARGIN_T + plot_h}"/>')
    out.append(f'<line class="axis" x1="{MARGIN_L}" y1="{MARGIN_T + plot_h}" '
               f'x2="{MARGIN_L + plot_w}" y2="{MARGIN_T + plot_h}"/>')
    # Axis titles.
    out.append(f'<text class="axtitle" x="{MARGIN_L + plot_w / 2:.0f}" '
               f'y="{HEIGHT - 45}" text-anchor="middle">Time</text>')
    out.append(f'<text class="axtitle" transform="translate(20,'
               f'{MARGIN_T + plot_h / 2:.0f}) rotate(-90)" '
               f'text-anchor="middle">Quiz page</text>')

    multi = len(attempts) > 1
    # The hover targets and tooltips are collected into a separate top layer so
    # that every tooltip paints in front of every datapoint (SVG has no
    # z-index; paint order is document order).
    tips = []

    for s_idx, (attempt_id, points) in enumerate(attempts.items()):
        color = SERIES_COLORS[s_idx % len(SERIES_COLORS)]

        # Connecting line.
        pts_str = " ".join(f"{sx(p['time']):.1f},{sy(p['page']):.1f}" for p in points)
        out.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" '
                   f'stroke-linejoin="round" points="{pts_str}"/>')

        # Visible datapoints (bottom layer: painted below every tooltip).
        for p in points:
            x, y = sx(p["time"]), sy(p["page"])
            if p["is_start"]:
                fill, r = "#16a34a", 6
            elif p["is_end"]:
                fill, r = "#dc2626", 6
            else:
                fill, r = color, 4.5

            lines = [
                ("Time", fmt_time(p["time"])),
                ("Page", str(p["page"])),
                ("IP", ", ".join(p["ips"]) or "-"),
                ("Action", "; ".join(p["actions"])),
            ]
            native = "\n".join(f"{k}: {v}" for k, v in lines)

            out.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" '
                f'stroke="#ffffff" stroke-width="1.5"/>'
            )

            # Tooltip geometry.
            text_lines = [f"{k}: {v}" for k, v in lines]
            box_w = int(max(len(t) for t in text_lines) * CHAR_W) + 20
            box_h = len(lines) * TIP_LINE + 12
            tx = x + 12
            if tx + box_w > WIDTH - 5:
                tx = x - 12 - box_w
            ty = y - box_h - 10
            if ty < MARGIN_T:
                ty = y + 14

            # Top layer: transparent hit area + hover halo + tooltip. The hit
            # circle (slightly larger, pointer-events=all) catches the hover and
            # drives the tooltip and the emphasis halo via CSS.
            pt = [
                '<g class="pt">',
                f'<circle class="hit" cx="{x:.1f}" cy="{y:.1f}" r="{max(r, 9):.1f}" '
                f'pointer-events="all"><title>{esc(native)}</title></circle>',
                f'<circle class="halo" cx="{x:.1f}" cy="{y:.1f}" r="{r + 3:.1f}" '
                f'stroke="{fill}"/>',
                '<g class="tip">',
                f'<rect class="tipbg" x="{tx:.1f}" y="{ty:.1f}" '
                f'width="{box_w}" height="{box_h}" rx="6"/>',
            ]
            for li, (k, v) in enumerate(lines):
                row_y = ty + 20 + li * TIP_LINE
                pt.append(
                    f'<text class="tiptxt" x="{tx + 10:.1f}" y="{row_y:.1f}">'
                    f'<tspan class="k">{esc(k)}: </tspan>{esc(v)}</text>'
                )
            pt.append('</g></g>')
            tips.append("".join(pt))

    out.extend(tips)

    # Start/submit marker key, right-aligned above the plot.
    legend_y = MARGIN_T - 18
    items = [("#16a34a", "start"), ("#dc2626", "submit")]
    total = sum(len(lab) * 6.5 + 26 for _, lab in items)
    cx = MARGIN_L + plot_w - total
    for col, lab in items:
        out.append(f'<circle cx="{cx:.1f}" cy="{legend_y:.1f}" r="5" fill="{col}"/>')
        out.append(f'<text class="axlab" x="{cx + 10:.1f}" y="{legend_y + 4:.1f}">'
                   f'{esc(lab)}</text>')
        cx += len(lab) * 6.5 + 26

    if multi:
        ly = MARGIN_T - 36
        out.append(f'<text class="axlab" x="{MARGIN_L}" y="{ly:.1f}">Attempts:</text>')
        cx = MARGIN_L + 60
        for s_idx, attempt_id in enumerate(attempts):
            col = SERIES_COLORS[s_idx % len(SERIES_COLORS)]
            out.append(f'<circle cx="{cx:.1f}" cy="{ly - 4:.1f}" r="5" fill="{col}"/>')
            lab = f"#{attempt_id}"
            out.append(f'<text class="axlab" x="{cx + 10:.1f}" y="{ly:.1f}">{esc(lab)}</text>')
            cx += len(lab) * 6.5 + 26

    out.append("</svg>")
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Render an SVG timeline of Moodle quiz attempts from a log CSV.")
    parser.add_argument("csv", help="Moodle quiz log export (CSV).")
    parser.add_argument("-o", "--output",
                        help="Output SVG path (default: <input>.svg).")
    parser.add_argument("-t", "--title", default="Quiz attempt timeline",
                        help="Chart title.")
    args = parser.parse_args(argv)

    attempts_raw = read_events(args.csv)
    if not attempts_raw:
        raise SystemExit("No quiz attempt events found in the log.")

    attempts = {}
    for attempt_id, events in attempts_raw.items():
        points = build_datapoints(events)
        if points:
            attempts[attempt_id] = points

    # Order attempts by their start time for a stable legend / colouring.
    attempts = dict(sorted(attempts.items(), key=lambda kv: kv[1][0]["time"]))

    svg = render_svg(attempts, args.title)

    out_path = args.output
    if not out_path:
        out_path = re.sub(r"\.csv$", "", args.csv, flags=re.IGNORECASE) + ".svg"
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(svg)

    n_pts = sum(len(p) for p in attempts.values())
    print(f"Wrote {out_path}  ({len(attempts)} attempt(s), {n_pts} datapoints)")


if __name__ == "__main__":
    sys.exit(main())
