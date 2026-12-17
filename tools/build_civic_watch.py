#!/usr/bin/env python3
"""Build civic-watch.html from data/civic-watch.json (standard library only).

Usage (from the repository root):
    python3 tools/build_civic_watch.py          # write civic-watch.html
    python3 tools/build_civic_watch.py --check  # exit 1 if civic-watch.html is out of date
"""
import html
import json
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "civic-watch.json"
OUT = ROOT / "civic-watch.html"

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def month_name(ym):
    y, m = ym.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def attr(url):
    return html.escape(url, quote=True)


def bodies_in_display_order(items, border):
    """Bodies present in a month, ordered by their latest dispatch date, newest first."""
    present = [b for b in border if any(d["body"] == b for d in items)]
    present.sort(key=lambda b: max(d["date"] for d in items if d["body"] == b), reverse=True)
    return present


def render_dispatch(d):
    L = []
    L.append(f'<li class="dispatch" id="{d["id"]}" data-body="{d["body"]}">')
    L.append('<details class="dsp">')
    L.append(
        f'<summary><h5>{d["title"]}</h5>'
        f'<span class="sumline"><span>Item {d["item"]}</span> · <span>{d["amount"]}</span> · '
        f'<span class="st">{d["status"]}</span></span></summary>')
    L.append('<div class="dsp-body">')
    L.append(f'<p class="dateline"><time datetime="{d["date"]}">{d["date_display"]}</time> · {d["meeting"]}</p>')
    L.append('<dl class="facts">')
    L.append(f'<div><dt>Decided by</dt><dd>{d["decided_by"]}</dd></div>')
    L.append(f'<div><dt>Item</dt><dd>{d["item"]}</dd></div>')
    L.append(f'<div><dt>Amount</dt><dd>{d["amount"]}</dd></div>')
    L.append(f'<div><dt>Status</dt><dd>{d["status"]}</dd></div>')
    L.append('</dl>')
    for p in d["summary_paragraphs"]:
        L.append(f'<p>{p}</p>')
    if d.get("subitems"):
        L.append('<ul class="subitems">')
        for s in d["subitems"]:
            L.append(f'<li>{s}</li>')
        L.append('</ul>')
    links = ' · '.join(f'<a href="{attr(s["url"])}" rel="noopener">{s["label"]}</a>' for s in d["sources"])
    L.append(f'<p class="src">{d["sources_label"]}: {links}</p>')
    L.append(f'<p class="permalink"><a href="#{d["id"]}">Link to this dispatch</a></p>')
    L.append('</div>')
    L.append('</details>')
    L.append('</li>')
    return "\n".join(L)


def build(data):
    page = data["page"]
    bodies = data["bodies"]
    bname = {b["key"]: b["name"] for b in bodies}
    border = [b["key"] for b in bodies]
    keep = int(data.get("recent_months_shown", 3))
    ds = data["dispatches"]

    ids = [d["id"] for d in ds]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        sys.exit(f"Duplicate dispatch ids: {dup}")
    for d in ds:
        if d["body"] not in bname:
            sys.exit(f"Unknown body '{d['body']}' in {d['id']}")
        if not d["sources"]:
            sys.exit(f"{d['id']} has no source link")

    months = OrderedDict()
    for m in sorted({d["month"] for d in ds}, reverse=True):  # newest month first
        months[m] = None
    month_keys = list(months)
    recent, older = month_keys[:keep], month_keys[keep:]

    def in_month(m):
        return [d for d in ds if d["month"] == m]

    def body_anchor(m, b):
        return f"{b}-{m}"

    # Jump menu: every month (newest first) with its bodies
    J = ['<nav class="jump" aria-labelledby="jump-h"><div class="wrap">',
         '<p class="jump-h" id="jump-h">Jump to</p>', '<ul class="jump-months">']
    for m in month_keys:
        items = in_month(m)
        J.append(f'<li class="jm"><a href="#m-{m}">{month_name(m)} <span class="cnt">({len(items)})</span></a>')
        J.append('<ul>')
        for b in bodies_in_display_order(items, border):
            n = sum(1 for d in items if d["body"] == b)
            if n:
                J.append(f'<li data-body="{b}"><a href="#{body_anchor(m, b)}">{bname[b]} <span class="cnt">({n})</span></a></li>')
        J.append('</ul></li>')
    if older:
        J.append('<li class="jm"><a href="#archive">Archive</a></li>')
    J.append('</ul>')
    # Filter chips (progressive enhancement: shown only when JS runs)
    J.append('<div class="filters" role="group" aria-labelledby="filter-h" hidden>')
    J.append('<p class="jump-h" id="filter-h">Show</p><ul>')
    J.append('<li><button type="button" data-filter="all" aria-pressed="true">All</button></li>')
    for b in bodies:
        J.append(f'<li><button type="button" data-filter="{b["key"]}" aria-pressed="false">{b["chip"]}</button></li>')
    J.append('</ul></div>')
    J.append('</div></nav>')

    def render_month(m):
        items = in_month(m)
        M = [f'<section class="month" aria-labelledby="m-{m}">',
             f'<h3 class="month-h" id="m-{m}"><time datetime="{m}">{month_name(m)}</time> <span class="cnt">({len(items)})</span></h3>']
        # bodies ordered by their latest dispatch date in the month, newest first
        present = bodies_in_display_order(items, border)
        for b in present:
            group = sorted([d for d in items if d["body"] == b], key=lambda d: d["date"], reverse=True)
            a = body_anchor(m, b)
            M.append('')
            M.append(f'<section class="body-sec" aria-labelledby="{a}" data-body="{b}">')
            M.append(f'<h4 class="body-h" id="{a}">{bname[b]}</h4>')
            M.append('<ol class="dispatches">')
            for i, d in enumerate(group):
                if i:
                    M.append('')
                M.append(render_dispatch(d))
            M.append('</ol>')
            M.append('</section>')
        M.append('</section>')
        return "\n".join(M)

    D = ['<section aria-labelledby="dispatches">', '<h2 id="dispatches">Dispatches</h2>', '']
    D.append("\n".join(render_month(m) for m in recent) if recent else '<p>No dispatches yet.</p>')
    if older:
        D.append('')
        D.append('<section class="archive" aria-labelledby="archive">')
        D.append('<h3 class="month-h" id="archive">Archive: earlier months</h3>')
        for m in older:
            n = len(in_month(m))
            D.append(f'<details class="archive-month"><summary>{month_name(m)} <span class="cnt">({n})</span></summary>')
            D.append(render_month(m))
            D.append('</details>')
        D.append('</section>')
    D.append('</section>')

    parts = [page["head"], page["header"], '', page["page_head"], '', "\n".join(J),
             '<main id="main"><div class="wrap">', page["intro"], '', "\n".join(D), '',
             page["footer"], '']
    return "\n".join(parts)


def main():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    out = build(data)
    if "--check" in sys.argv:
        cur = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if cur != out:
            print("civic-watch.html is out of date; run python3 tools/build_civic_watch.py")
            sys.exit(1)
        print("civic-watch.html is up to date")
        return
    OUT.write_text(out, encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(data['dispatches'])} dispatches)")


if __name__ == "__main__":
    main()
