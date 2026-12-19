#!/usr/bin/env python3
"""Build the contribution graph and streak cards for the profile README.

Reads the public contribution calendar through the GitHub GraphQL API.
With "Include private contributions on my profile" turned on, the calendar
counts private work too (as numbers only), so the built-in Actions token
is enough. Writes profile/contributions.svg and profile/streak.svg only
after every request has succeeded, so a failed run keeps the last cards.
"""

import datetime as dt
import json
import os
import sys
import urllib.request

USER = os.environ.get("PROFILE_USER") or sys.exit("PROFILE_USER is not set")
TOKEN = os.environ.get("GITHUB_TOKEN") or sys.exit("GITHUB_TOKEN is not set")
OUT = os.environ.get("OUT_DIR", "profile")

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
SHADES = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def graphql(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-cards"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors"):
        sys.exit(f"GraphQL error: {body['errors']}")
    return body["data"]


CALENDAR = """
query($login: String!, $from: DateTime, $to: DateTime) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionYears
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel } }
      }
    }
  }
}"""


def calendar(start=None, end=None):
    data = graphql(CALENDAR, {"login": USER, "from": start, "to": end})
    if not data["user"]:
        sys.exit(f"user {USER} not found")
    return data["user"]["contributionsCollection"]


def fmt_num(n):
    return f"{n:,}"


def fmt_date(d, with_year):
    s = f"{MONTHS[d.month - 1]} {d.day}"
    return f"{s}, {d.year}" if with_year else s


def fmt_range(a, b, today):
    if b >= today - dt.timedelta(days=1):
        return f"{fmt_date(a, a.year != today.year)} – Today"
    return f"{fmt_date(a, a.year != b.year)} – {fmt_date(b, True)}"


def main():
    today = dt.datetime.now(dt.timezone.utc).date()

    # Last year, as shown on the profile page.
    recent = calendar()
    weeks = recent["contributionCalendar"]["weeks"]
    year_total = recent["contributionCalendar"]["totalContributions"]
    recent_days = [d for w in weeks for d in w["contributionDays"]]
    active_days = sum(1 for d in recent_days if d["contributionCount"] > 0)

    # Every year, for the all-time total and streaks.
    counts = {}
    for year in sorted(recent["contributionYears"]):
        coll = calendar(f"{year}-01-01T00:00:00Z", f"{year}-12-31T23:59:59Z")
        for w in coll["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                day = dt.date.fromisoformat(d["date"])
                if day.year == year and day <= today:
                    counts[day] = d["contributionCount"]

    days = sorted(counts)
    total = sum(counts.values())
    first = next((d for d in days if counts[d] > 0), None)

    longest, longest_range, run, run_start = 0, None, 0, None
    for d in days:
        if counts[d] > 0:
            run_start = d if run == 0 else run_start
            run += 1
            if run > longest:
                longest, longest_range = run, (run_start, d)
        else:
            run = 0

    # A streak stays alive until a whole day passes with nothing.
    current, cur_start = 0, None
    for i, d in enumerate(reversed(days)):
        if counts[d] > 0:
            current, cur_start = current + 1, d
        elif i == 0:
            continue
        else:
            break

    os.makedirs(OUT, exist_ok=True)
    graph = render_graph(weeks, year_total)
    streak = render_streak(total, first, current, cur_start, longest, longest_range, active_days, today)
    with open(os.path.join(OUT, "contributions.svg"), "w") as f:
        f.write(graph)
    with open(os.path.join(OUT, "streak.svg"), "w") as f:
        f.write(streak)
    print(f"year={year_total} total={total} current={current} longest={longest} active={active_days}")


def render_graph(weeks, year_total):
    cell, step, label_w = 11, 14, 32
    grid_w = label_w + len(weeks) * step - 3
    width, x0, top = 800, (800 - grid_w) // 2, 64
    height = top + 7 * step - 3 + 38
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="t">',
        f'<title id="t">{fmt_num(year_total)} contributions in the last year</title>',
        f'<style>text{{font-family:{FONT};fill:#8d96a0;font-size:10px}}.h{{font-size:14px;fill:#e6edf3}}</style>',
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="#0d1117" stroke="#30363d"/>',
        f'<text class="h" x="{x0}" y="30"><tspan font-weight="600">{fmt_num(year_total)}</tspan> contributions in the last year</text>',
    ]
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        out.append(f'<text x="{x0}" y="{top + row * step + 9}">{name}</text>')
    prev = None
    gx = x0 + label_w
    for wi, week in enumerate(weeks):
        x = gx + wi * step
        first_day = dt.date.fromisoformat(week["contributionDays"][0]["date"])
        if prev is not None and first_day.month != prev and wi < len(weeks) - 1:
            out.append(f'<text x="{x}" y="{top - 6}">{MONTHS[first_day.month - 1]}</text>')
        prev = first_day.month
        for d in week["contributionDays"]:
            day = dt.date.fromisoformat(d["date"])
            row = (day.weekday() + 1) % 7  # Sunday first
            y = top + row * step
            level = LEVELS.get(d["contributionLevel"], 0)
            out.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{SHADES[level]}"><title>{d["contributionCount"]} on {d["date"]}</title></rect>')
    # Legend, right-aligned under the grid.
    ly = top + 7 * step + 10
    right = gx + len(weeks) * step - 3
    lx = right - 30 - (5 * step - 3)
    out.append(f'<text x="{lx - 6}" y="{ly + 9}" text-anchor="end">Less</text>')
    for i, shade in enumerate(SHADES):
        stroke = ' stroke="#30363d"' if i == 0 else ""
        out.append(f'<rect x="{lx + i * step}" y="{ly}" width="{cell}" height="{cell}" rx="2" fill="{shade}"{stroke}/>')
    out.append(f'<text x="{right}" y="{ly + 9}" text-anchor="end">More</text>')
    out.append("</svg>")
    return "\n".join(out)


def render_streak(total, first, current, cur_start, longest, longest_range, active_days, today):
    width, height = 800, 124
    since = f"{MONTHS[first.month - 1]} {first.year} – Present" if first else "No contributions yet"
    cur_sub = fmt_range(cur_start, today, today) if current else "No current streak"
    long_sub = fmt_range(*longest_range, today) if longest_range else "No streak yet"
    cols = [
        (fmt_num(total), "#a9fef7", "Total contributions", since),
        (f"{current} day{'s' if current != 1 else ''}", "#fe428e", "Current streak", cur_sub),
        (f"{longest} day{'s' if longest != 1 else ''}", "#a9fef7", "Longest streak", long_sub),
        (fmt_num(active_days), "#a9fef7", "Active days", "Past 12 months"),
    ]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="t">',
        '<title id="t">' + "; ".join(f"{label}: {value} ({sub})" for value, _, label, sub in cols) + "</title>",
        f'<style>text{{font-family:{FONT};text-anchor:middle}}</style>',
        f'<rect width="{width}" height="{height}" rx="10" fill="#141321"/>',
    ]
    col_w = width / len(cols)
    for i, (value, color, label, sub) in enumerate(cols):
        cx = col_w * i + col_w / 2
        if i:
            out.append(f'<line x1="{col_w * i}" y1="26" x2="{col_w * i}" y2="{height - 26}" stroke="#3d3a52"/>')
        out.append(f'<text x="{cx}" y="54" font-size="28" font-weight="700" fill="{color}">{value}</text>')
        out.append(f'<text x="{cx}" y="80" font-size="14" fill="#a9fef7">{label}</text>')
        out.append(f'<text x="{cx}" y="100" font-size="12" fill="#8d96a0">{sub}</text>')
    out.append("</svg>")
    return "\n".join(out)


if __name__ == "__main__":
    main()
