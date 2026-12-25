#!/usr/bin/env python3
"""Refresh the AI Legislation page from the OIF AI Legislation Tracker (standard library only).

Source: https://legislationtracker.ai/ (Open Intelligence Foundation). Its JSON feeds are
listed at https://legislationtracker.ai/llms.txt and described at
https://legislationtracker.ai/llms-full.txt.

Usage (from the repository root):
    python3 tools/build_ai_legislation.py                 # download the feeds, write data/ai-legislation.json and ai-legislation.html
    python3 tools/build_ai_legislation.py --from-dir DIR  # same, but read the feed files from DIR (offline)
    python3 tools/build_ai_legislation.py --render-only   # rebuild ai-legislation.html from data/ai-legislation.json
    python3 tools/build_ai_legislation.py --check         # exit 1 if ai-legislation.html is out of date with the JSON

ai-legislation.html is generated. Do not edit it by hand.
"""
import argparse
import html
import json
import sys
import urllib.request
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "ai-legislation.json"
OUT = ROOT / "ai-legislation.html"
BASE = "https://legislationtracker.ai/data/"
FEEDS = ["states.json", "states-meta.json", "state-people.json", "people-meta.json",
         "bills.json", "meta.json", "people.json", "legal.json", "legal-meta.json"]

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

SCORE_LABELS = OrderedDict([
    ("-2", "Direct threat"),
    ("-1", "Friction"),
    ("0", "No material effect"),
    ("1", "Helpful"),
    ("2", "Champions open AI"),
    ("unrated", "Not yet rated"),
])
STATE_BASIS = {
    "full-text": "Read clause by clause",
    "screen": "Automated screen of the full text",
    "summary": "Screened from the official summary only (no text published)",
    "unreviewed": "Flagged and not rated",
}
FED_BASIS = {
    "full-text": "Full text read",
    "sections": "A very long bill, read in its AI sections",
    "title-only": "Title only (not rated)",
}
LEGAL_BASIS = {
    "ruling": "Based on a ruling",
    "settlement": "Based on a settlement",
    "at-stake": "What could follow while the case is pending",
}


def long_date(iso):
    if not iso:
        return ""
    y, m, d = iso.split("-")
    return f"{MONTHS[int(m) - 1]} {int(d)}, {y}"


def e(text):
    return html.escape("" if text is None else str(text), quote=True)


def load_feeds(from_dir):
    feeds = {}
    for name in FEEDS:
        if from_dir:
            feeds[name] = json.loads((Path(from_dir) / name).read_text(encoding="utf-8"))
        else:
            req = urllib.request.Request(BASE + name, headers={"User-Agent": "DesertSunlightProject-sync/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                feeds[name] = json.loads(r.read().decode("utf-8"))
    return feeds


def rating_key(rated, score):
    """OIF rule: rated false, or os.score null, means not yet rated. Never treat it as 0."""
    if rated is False or score is None:
        return "unrated"
    return str(score)


def score_counts(keys):
    c = Counter(keys)
    return OrderedDict((k, c.get(k, 0)) for k in SCORE_LABELS)


def build_data(f):
    states, smeta = f["states.json"], f["states-meta.json"]
    speople = f["state-people.json"]
    bills, meta, people = f["bills.json"], f["meta.json"], f["people.json"]
    legal, lmeta = f["legal.json"], f["legal-meta.json"]
    status_labels = meta.get("status", {})

    # ---- Arizona state measures
    az = [s for s in states if s.get("st") == "AZ"]
    sp_by_id = {p["id"]: p for p in speople}
    state_bills = []
    for s in sorted(az, key=lambda s: (-s["year"], s["num"].split()[0], int(s["num"].split()[1]))):
        os_ = s.get("os") or {}
        rk = rating_key(s.get("rated"), os_.get("score") if s.get("os") else None)
        author = sp_by_id.get(s.get("sponsor"))
        rec = OrderedDict()
        rec["id"] = s["id"]
        rec["num"] = s["num"]
        rec["year"] = s["year"]
        rec["session"] = s.get("session")
        rec["title"] = s.get("title", "")
        if s.get("short"):
            rec["short"] = s["short"]
        rec["code"] = s.get("code")
        rec["status_label"] = status_labels.get(s.get("code"), s.get("code"))
        rec["status_text"] = s.get("statusText", "")
        rec["reached"] = s.get("reached")
        rec["dead"] = s.get("dead")
        rec["intro"] = s.get("intro", "")
        rec["last"] = s.get("last", "")
        rec["effective"] = s.get("effective", "")
        rec["sponsor_line"] = s.get("sponsorFull", "")
        rec["sponsor_id"] = s.get("sponsor") or ""
        rec["sponsor_name"] = author["name"] if author else ""
        rec["summary"] = s.get("summary", "")
        rec["history"] = s.get("hist") or []
        rec["source_url"] = s.get("url", "")
        rec["tracker_url"] = "https://legislationtracker.ai/states?bill=" + s["id"]
        rec["oif"] = OrderedDict([
            ("rating", rk),
            ("rating_label", SCORE_LABELS[rk]),
            ("score", None if rk == "unrated" else os_.get("score")),
            ("basis", s.get("basis", "")),
            ("basis_label", STATE_BASIS.get(s.get("basis"), s.get("basis", ""))),
            ("verdict", s.get("verdict", "")),
            ("why", os_.get("why", "")),
        ])
        if s.get("headline"):
            rec["oif"]["headline"] = s["headline"]
        if s.get("findings"):
            rec["oif"]["findings"] = [OrderedDict((k, fd.get(k)) for k in ("section", "quote", "effect", "severity"))
                                     for fd in s["findings"]]
        if s.get("safeguards"):
            rec["oif"]["safeguards"] = [OrderedDict((k, sg.get(k)) for k in ("section", "quote", "strength"))
                                       for sg in s["safeguards"]]
        state_bills.append(rec)

    # ---- Arizona state legislators who authored tracked measures
    az_ids = {s["id"] for s in az}
    legislators = []
    for p in speople:
        if p.get("state") != "AZ":
            continue
        authored = [i for i in (p.get("sp") or []) if i in az_ids]
        if not authored:
            continue
        legislators.append(OrderedDict([
            ("id", p["id"]),
            ("name", p.get("name", "")),
            ("party", p.get("party", "")),
            ("chamber", p.get("chamber", "")),
            ("body", p.get("body", "")),
            ("district", p.get("district", "")),
            ("current", p.get("current")),
            ("official_url", p.get("url", "")),
            ("tracker_url", "https://legislationtracker.ai/legislators?person=" + p["id"]),
            ("authored", authored),
        ]))
    legislators.sort(key=lambda p: p["name"].split()[-1].lower())

    # ---- Federal bills sponsored or cosponsored by Arizona members of Congress
    az_members = [p for p in people if p.get("state") == "AZ"]
    azm_ids = {p["id"] for p in az_members}
    pname = {p["id"]: p for p in people}
    federal = []
    for b in bills:
        sponsor_az = b.get("sponsor") in azm_ids
        az_cos = [c for c in (b.get("cos") or []) if c[0] in azm_ids]
        mentions = "Arizona" in json.dumps(b, ensure_ascii=False)
        if not (sponsor_az or az_cos or mentions):
            continue
        os_ = b.get("os") or {}
        rk = rating_key(b.get("rated"), os_.get("score"))
        sp = pname.get(b.get("sponsor"))
        audit = b.get("audit") or {}
        federal.append(OrderedDict([
            ("key", b["key"]),
            ("cite", b.get("cite", "")),
            ("congress", b.get("congress")),
            ("year", b.get("year")),
            ("kind", b.get("kind", "")),
            ("title", b.get("title", "")),
            ("official_title", b.get("official", "")),
            ("intro", b.get("intro", "")),
            ("status", b.get("status", "")),
            ("status_label", status_labels.get(b.get("status"), b.get("status"))),
            ("status_sentence", b.get("statusLabel", "")),
            ("dead", b.get("dead")),
            ("latest", b.get("latest") or []),
            ("relevance", b.get("relevance", "")),
            ("sponsor", OrderedDict([
                ("id", b.get("sponsor", "")),
                ("name", sp["name"] if sp else ""),
                ("state", sp.get("state", "") if sp else ""),
                ("party", sp.get("party", "") if sp else ""),
                ("arizona", sponsor_az),
            ])),
            ("arizona_cosponsors", [OrderedDict([
                ("id", c[0]), ("name", pname[c[0]]["name"]), ("joined", c[1]),
            ]) for c in az_cos]),
            ("cosponsor_count", len(b.get("cos") or [])),
            ("mentions_arizona", mentions),
            ("summary", b.get("summary", "")),
            ("congress_gov_url", b.get("url", "")),
            ("tracker_url", "https://legislationtracker.ai/federal?bill=" + b["key"]),
            ("oif", OrderedDict([
                ("rating", rk),
                ("rating_label", SCORE_LABELS[rk]),
                ("score", None if rk == "unrated" else os_.get("score")),
                ("basis", audit.get("basis", "")),
                ("basis_label", FED_BASIS.get(audit.get("basis"), audit.get("basis", ""))),
                ("verdict", audit.get("verdict", "")),
                ("why", os_.get("why", "") if rk != "unrated" else ""),
            ])),
        ]))
    federal.sort(key=lambda b: (b["intro"], b["key"]), reverse=True)

    fed_keys = {b["key"] for b in federal}
    members = []
    for p in az_members:
        sp = [k for k in (p.get("sp") or []) if k in fed_keys]
        co = [k for k in (p.get("co") or []) if k in fed_keys]
        if not sp and not co:
            continue
        members.append(OrderedDict([
            ("id", p["id"]),
            ("name", p.get("name", "")),
            ("party", p.get("party", "")),
            ("chamber", p.get("chamber", "")),
            ("district", p.get("district", "")),
            ("current", p.get("current")),
            ("official_url", p.get("url", "")),
            ("tracker_url", "https://legislationtracker.ai/legislators?person=" + p["id"]),
            ("sponsored", sp),
            ("cosponsored", co),
        ]))
    members.sort(key=lambda p: (not p["current"], p["chamber"], p["name"].split()[-1]))

    # ---- Legal actions filed in Arizona courts
    labels = lmeta.get("labels", {})
    cases = []
    for c in legal:
        if c.get("state") != "AZ":
            continue
        os_ = c.get("os") or {}
        rk = rating_key(None, os_.get("score"))
        cases.append(OrderedDict([
            ("id", c["id"]),
            ("caption", c.get("caption", "")),
            ("short", c.get("short", "")),
            ("court", c.get("court", "")),
            ("level", c.get("level", "")),
            ("docket", c.get("docket") or ""),
            ("filed", c.get("filed") or ""),
            ("type", c.get("type", "")),
            ("type_label", labels.get("type", {}).get(c.get("type"), c.get("type", ""))),
            ("category", c.get("category", "")),
            ("category_label", labels.get("category", {}).get(c.get("category"), c.get("category", ""))),
            ("status", c.get("status", "")),
            ("status_label", labels.get("status", {}).get(c.get("status"), c.get("status", ""))),
            ("status_note", c.get("statusNote", "")),
            ("summary", c.get("summary", "")),
            ("related_law", c.get("relatedLaw") or []),
            ("sources", c.get("sources") or []),
            ("confidence", c.get("confidence", "")),
            ("verified", c.get("verified", "")),
            ("parent", c.get("parent")),
            ("tracker_url", "https://legislationtracker.ai/legal?case=" + c["id"]),
            ("oif", OrderedDict([
                ("rating", rk),
                ("rating_label", SCORE_LABELS[rk]),
                ("score", None if rk == "unrated" else os_.get("score")),
                ("basis", os_.get("basis", "")),
                ("basis_label", LEGAL_BASIS.get(os_.get("basis"), os_.get("basis", ""))),
                ("why", os_.get("why", "")),
            ])),
        ]))
    cases.sort(key=lambda c: c["filed"] or "", reverse=True)

    # ---- Counts
    sb_2026 = [b for b in state_bills if b["year"] == 2026]
    fb_119 = [b for b in federal if b["congress"] == 119]
    counts = OrderedDict([
        ("state_bills", len(state_bills)),
        ("state_bills_by_year", OrderedDict((str(y), n) for y, n in sorted(Counter(b["year"] for b in state_bills).items()))),
        ("state_bills_2026", len(sb_2026)),
        ("state_enacted", sum(1 for b in state_bills if b["code"] == "law")),
        ("state_active", sum(1 for b in state_bills if not b["dead"] and b["code"] != "law")),
        ("state_by_status", OrderedDict(sorted(Counter(b["status_label"] for b in state_bills).items()))),
        ("state_by_rating", score_counts(b["oif"]["rating"] for b in state_bills)),
        ("state_by_basis", OrderedDict(sorted(Counter(b["oif"]["basis"] for b in state_bills).items()))),
        ("state_legislators", len(legislators)),
        ("federal_bills", len(federal)),
        ("federal_sponsored_by_arizona", sum(1 for b in federal if b["sponsor"]["arizona"])),
        ("federal_by_congress", OrderedDict((str(k), n) for k, n in sorted(Counter(b["congress"] for b in federal).items()))),
        ("federal_119", len(fb_119)),
        ("federal_119_introduced_2026", sum(1 for b in fb_119 if b["year"] == 2026)),
        ("federal_119_sponsored_by_arizona", sum(1 for b in fb_119 if b["sponsor"]["arizona"])),
        ("federal_became_law", sum(1 for b in federal if b["status"] in ("law", "agreed"))),
        ("federal_by_status", OrderedDict(sorted(Counter(b["status_label"] for b in federal).items()))),
        ("federal_by_rating", score_counts(b["oif"]["rating"] for b in federal)),
        ("federal_members", len(members)),
        ("legal_actions", len(cases)),
        ("legal_by_rating", score_counts(c["oif"]["rating"] for c in cases)),
    ])

    return OrderedDict([
        ("about", "Arizona subset of the OIF AI Legislation Tracker (https://legislationtracker.ai/), operated by the Open Intelligence Foundation. "
                  "Bill numbers, titles, status, sponsors and dates are the tracker's copy of the legislative record; check the linked official source. "
                  "Every OIF rating is the foundation's own reading of how a measure could affect open-source and open-weight AI. It is not part of the legislative record and not legal advice."),
        ("sources", OrderedDict([
            ("tracker", "https://legislationtracker.ai/"),
            ("data_guide", "https://legislationtracker.ai/llms-full.txt"),
            ("state_measures_source", smeta.get("source", "")),
            ("federal_sources", meta.get("sources", [])),
        ])),
        ("refreshed", OrderedDict([
            ("states_generated", smeta.get("generated", "")),
            ("states_status_checked", smeta.get("statusChecked", "")),
            ("states_as_of", smeta.get("asOf", "")),
            ("federal_generated", meta.get("generated", "")),
            ("federal_as_of", meta.get("asOf", "")),
            ("people_generated", f["people-meta.json"].get("generated", "")),
            ("legal_generated", lmeta.get("generated", "")),
            ("legal_as_of", lmeta.get("asOf", "")),
        ])),
        ("status_labels", status_labels),
        ("rating_labels", SCORE_LABELS),
        ("counts", counts),
        ("state_bills", state_bills),
        ("state_legislators", legislators),
        ("federal_bills", federal),
        ("federal_members", members),
        ("legal_actions", cases),
    ])


# ---------------------------------------------------------------- rendering

NAV = ('<nav aria-label="Main"><ul><li><a href="/">Home</a></li><li><a href="/about.html">About</a></li>'
       '<li><a href="/tools.html">Tools</a></li><li><a href="/search.html">Search</a></li><li><a href="/civic-watch.html">Civic Watch</a></li>'
       '<li><a href="/public-dollars.html">Public Dollars</a></li>'
       '<li><a href="/ai-legislation.html" aria-current="page">AI Legislation</a></li>'
       '<li><a href="/errors-and-questions.html">Errors and Questions</a></li>'
       '<li><a href="/support.html">Support</a></li><li><a href="/contact.html">Contact</a></li></ul></nav>')


def link(url, label):
    if not url:
        return ""
    return f'<a href="{e(url)}" rel="noopener">{e(label)}</a>'


def rating_badge(o):
    return f'<span class="rate r-{e(o["rating"])}">{e(o["rating_label"])}</span>'


def search_text(*parts):
    out = []
    for p in parts:
        if isinstance(p, (list, tuple)):
            out.extend(str(x) for x in p if x)
        elif p:
            out.append(str(p))
    return " ".join(out).lower()


def options(values, labels=None):
    return "".join(f'<option value="{e(v)}">{e(labels.get(v, v) if labels else v)}</option>' for v in values)


def rating_options():
    return "".join(f'<option value="{e(k)}">{e(v)}</option>' for k, v in SCORE_LABELS.items())


def kpi(label, value, small=""):
    s = f"<small>{e(small)}</small>" if small else ""
    return f"<div><dt>{e(label)}</dt><dd>{e(value)}{s}</dd></div>"


def rating_line(counts):
    return " · ".join(f"{SCORE_LABELS[k]}: {v}" for k, v in counts.items())


def oif_block(o, extra_findings=True):
    L = ['<div class="oif">',
         f'<p class="oif-h">OIF rating (Open Intelligence Foundation analysis): {rating_badge(o)}</p>',
         '<dl class="facts">']
    if o.get("basis_label"):
        L.append(f'<div><dt>How the rating was reached</dt><dd>{e(o["basis_label"])}</dd></div>')
    if o.get("verdict") and o["rating"] != "unrated":
        L.append(f'<div><dt>OIF verdict</dt><dd>{e(o["verdict"])}</dd></div>')
    L.append('</dl>')
    if o["rating"] == "unrated":
        L.append('<p>Not yet rated by OIF. This is not a finding of no effect.</p>')
    if o.get("headline"):
        L.append(f'<p>{e(o["headline"])}</p>')
    if o.get("why"):
        L.append(f'<p>{e(o["why"])}</p>')
    if extra_findings and o.get("findings"):
        L.append('<p class="sub-h">Clauses OIF quoted</p><ul class="quotes">')
        for fd in o["findings"]:
            L.append(f'<li><span class="sec">{e(fd.get("section"))}</span> <q>{e(fd.get("quote"))}</q>'
                     + (f'<span class="eff">{e(fd.get("effect"))}</span>' if fd.get("effect") else "") + '</li>')
        L.append('</ul>')
    if extra_findings and o.get("safeguards"):
        L.append('<p class="sub-h">Safeguards OIF quoted</p><ul class="quotes">')
        for sg in o["safeguards"]:
            L.append(f'<li><span class="sec">{e(sg.get("section"))}</span> <q>{e(sg.get("quote"))}</q></li>')
        L.append('</ul>')
    L.append('</div>')
    return "\n".join(L)


def render_state_bill(b, leg_by_id):
    anchor = "az-" + b["id"].lower()
    num = b["num"]
    L = [f'<li class="rec" id="{anchor}" data-session="{b["year"]}" data-status="{e(b["code"])}" data-rating="{e(b["oif"]["rating"])}" '
         f'data-search="{e(search_text(num, b["title"], b.get("short"), b["sponsor_line"], b["summary"], b["year"]))}">',
         '<details class="dsp">',
         f'<summary><h5>{e(num)} ({b["year"]}): {e(b["title"])}</h5>'
         f'<span class="sumline"><span>{e(b["status_text"] or b["status_label"])}</span> · '
         f'<span>{e(b["sponsor_line"])}</span> · <span class="st">OIF rating: {e(b["oif"]["rating_label"])}</span></span></summary>',
         '<div class="dsp-body">',
         '<p class="rec-h">Legislative record (as listed by the tracker)</p>',
         '<dl class="facts">',
         f'<div><dt>Measure</dt><dd>{e(num)}, {b["year"]} session</dd></div>',
         f'<div><dt>Status</dt><dd>{e(b["status_label"])}' + (f' ({e(b["status_text"])})' if b["status_text"] and b["status_text"] != b["status_label"] else "") + '</dd></div>',
         f'<div><dt>Sponsor</dt><dd>{e(b["sponsor_line"]) or "Not listed"}</dd></div>',
         f'<div><dt>Introduced</dt><dd>{e(long_date(b["intro"])) or "Not listed"}</dd></div>',
         f'<div><dt>Last action</dt><dd>{e(long_date(b["last"])) or "Not listed"}</dd></div>']
    if b.get("effective"):
        L.append(f'<div><dt>Effective</dt><dd>{e(b["effective"])}</dd></div>')
    L.append('</dl>')
    if b.get("short"):
        L.append(f'<p><strong>Tracker name:</strong> {e(b["short"])}</p>')
    if b.get("summary"):
        L.append(f'<p><strong>Tracker summary:</strong> {e(b["summary"])}</p>')
    if b.get("history"):
        L.append('<p class="sub-h">Last recorded actions</p><ul class="hist">')
        for d, t in b["history"]:
            L.append(f'<li><time datetime="{e(d)}">{e(long_date(d))}</time>: {e(t)}</li>')
        L.append('</ul>')
    L.append(oif_block(b["oif"]))
    links = [link(b["source_url"], "Measure record (State Net, as linked by the tracker)"),
             link(b["tracker_url"], "OIF tracker page")]
    leg = leg_by_id.get(b.get("sponsor_id"))
    if leg:
        links.append(f'<a href="#leg-{e(leg["id"])}">Sponsor: {e(leg["name"])}</a>')
    L.append('<p class="src">Links: ' + ' · '.join(x for x in links if x) + '</p>')
    L.append(f'<p class="permalink"><a href="#{anchor}">Link to this measure</a></p>')
    L.append('</div></details></li>')
    return "\n".join(L)


def render_federal(b):
    anchor = "fed-" + b["key"]
    sp = b["sponsor"]
    sp_txt = sp["name"] + (f' ({sp["party"]}-{sp["state"]})' if sp["state"] else "")
    az_co = ", ".join(c["name"] for c in b["arizona_cosponsors"])
    role = "Sponsored by an Arizona member" if sp["arizona"] else "Cosponsored by an Arizona member"
    L = [f'<li class="rec" id="{anchor}" data-congress="{b["congress"]}" data-year="{b["year"]}" data-status="{e(b["status"])}" '
         f'data-rating="{e(b["oif"]["rating"])}" data-role="{"sponsored" if sp["arizona"] else "cosponsored"}" '
         f'data-search="{e(search_text(b["cite"], b["title"], b["official_title"], sp["name"], [c["name"] for c in b["arizona_cosponsors"]], b["summary"]))}">',
         '<details class="dsp">',
         f'<summary><h5>{e(b["cite"])} ({b["congress"]}th Congress): {e(b["title"])}</h5>'
         f'<span class="sumline"><span>{e(b["status_label"])}</span> · <span>Sponsor: {e(sp_txt)}</span>'
         + (f' · <span>Arizona cosponsors: {e(az_co)}</span>' if az_co else "")
         + f' · <span class="st">OIF rating: {e(b["oif"]["rating_label"])}</span></span></summary>',
         '<div class="dsp-body">',
         '<p class="rec-h">Legislative record (as listed by the tracker)</p>',
         '<dl class="facts">',
         f'<div><dt>Bill</dt><dd>{e(b["cite"])}, {b["congress"]}th Congress</dd></div>',
         f'<div><dt>Status</dt><dd>{e(b["status_sentence"] or b["status_label"])}</dd></div>',
         f'<div><dt>Sponsor</dt><dd>{e(sp_txt)}</dd></div>',
         f'<div><dt>Introduced</dt><dd>{e(long_date(b["intro"]))}</dd></div>',
         f'<div><dt>Arizona tie</dt><dd>{e(role)}' + (f'; Arizona cosponsors: {e(az_co)}' if az_co else "") + f'; {b["cosponsor_count"]} cosponsors in all</dd></div>']
    if b.get("latest"):
        L.append(f'<div><dt>Latest action</dt><dd>{e(long_date(b["latest"][0]))}: {e(b["latest"][1])}</dd></div>')
    L.append('</dl>')
    if b.get("official_title"):
        L.append(f'<p><strong>Official title:</strong> {e(b["official_title"])}</p>')
    if b.get("summary"):
        L.append(f'<p><strong>Tracker summary:</strong> {e(b["summary"])}</p>')
    L.append(oif_block(b["oif"], extra_findings=False))
    links = [link(b["congress_gov_url"], "Congress.gov"), link(b["tracker_url"], "OIF tracker page")]
    L.append('<p class="src">Links: ' + ' · '.join(x for x in links if x) + '</p>')
    L.append(f'<p class="permalink"><a href="#{anchor}">Link to this bill</a></p>')
    L.append('</div></details></li>')
    return "\n".join(L)


def render_case(c):
    anchor = "case-" + c["id"]
    L = [f'<li class="rec" id="{anchor}">', '<details class="dsp">',
         f'<summary><h5>{e(c["short"] or c["caption"])}</h5>'
         f'<span class="sumline"><span>{e(c["court"])}</span> · <span>{e(c["status_label"])}</span>'
         + (f' · <span>Filed {e(long_date(c["filed"]))}</span>' if c["filed"] else "")
         + f' · <span class="st">OIF rating: {e(c["oif"]["rating_label"])}</span></span></summary>',
         '<div class="dsp-body">',
         '<p class="rec-h">Court record (as listed by the tracker)</p>',
         '<dl class="facts">',
         f'<div><dt>Caption</dt><dd>{e(c["caption"])}</dd></div>',
         f'<div><dt>Court</dt><dd>{e(c["court"])}</dd></div>',
         f'<div><dt>Docket</dt><dd>{e(c["docket"]) or "Not listed"}</dd></div>',
         f'<div><dt>Filed</dt><dd>{e(long_date(c["filed"])) or "Not listed"}</dd></div>',
         f'<div><dt>Type</dt><dd>{e(c["type_label"])}</dd></div>',
         f'<div><dt>Subject</dt><dd>{e(c["category_label"])}</dd></div>',
         f'<div><dt>Status</dt><dd>{e(c["status_label"])}</dd></div>',
         '</dl>']
    if c.get("status_note"):
        L.append(f'<p><strong>Where it stands (tracker note):</strong> {e(c["status_note"])}</p>')
    if c.get("summary"):
        L.append(f'<p><strong>Tracker summary:</strong> {e(c["summary"])}</p>')
    if c.get("related_law"):
        L.append(f'<p><strong>Laws invoked:</strong> {e("; ".join(c["related_law"]))}</p>')
    L.append(oif_block(c["oif"], extra_findings=False))
    srcs = [link(s.get("url"), s.get("label")) for s in c.get("sources", [])]
    srcs.append(link(c["tracker_url"], "OIF tracker page"))
    L.append('<p class="src">Sources listed by the tracker: ' + ' · '.join(x for x in srcs if x) + '</p>')
    if c.get("verified"):
        L.append(f'<p class="src">Tracker last checked this record: {e(long_date(c["verified"]))}. Tracker confidence: {e(c["confidence"])}.</p>')
    L.append(f'<p class="permalink"><a href="#{anchor}">Link to this case</a></p>')
    L.append('</div></details></li>')
    return "\n".join(L)


def render(d):
    c = d["counts"]
    r = d["refreshed"]
    leg_by_id = {p["id"]: p for p in d["state_legislators"]}
    bills_by_id = {b["id"]: b for b in d["state_bills"]}
    fed_by_key = {b["key"]: b for b in d["federal_bills"]}
    L = []
    A = L.append
    A('<!doctype html>')
    A('<html lang="en">')
    A('<head>')
    A('<meta charset="utf-8">')
    A('<meta name="viewport" content="width=device-width, initial-scale=1">')
    A('<title>AI Legislation | Desert Sunlight Project</title>')
    A('<meta name="description" content="Arizona AI bills in the state legislature and Congress, the Arizona legislators who backed them, and AI lawsuits in Arizona courts, from the OIF AI Legislation Tracker.">')
    A('<link rel="canonical" href="https://desertsunlightproject.org/ai-legislation.html">')
    A('<meta name="theme-color" content="#1f1d3d">')
    A('<link rel="icon" href="/favicon.svg" type="image/svg+xml">')
    A('<link rel="icon" href="/favicon-32.png" sizes="32x32" type="image/png">')
    A('<link rel="apple-touch-icon" href="/apple-touch-icon.png">')
    A('<meta property="og:type" content="website">')
    A('<meta property="og:site_name" content="Desert Sunlight Project">')
    A('<meta property="og:title" content="AI Legislation | Desert Sunlight Project">')
    A('<meta property="og:description" content="Arizona AI bills, legislators and AI lawsuits, from the OIF AI Legislation Tracker.">')
    A('<meta property="og:url" content="https://desertsunlightproject.org/ai-legislation.html">')
    A('<meta property="og:image" content="https://desertsunlightproject.org/img/og.jpg">')
    A('<meta name="twitter:card" content="summary_large_image">')
    A('<link rel="stylesheet" href="/site.css">')
    A('<link rel="stylesheet" href="/ai-legislation/ai-legislation.css">')
    A('</head>')
    A('<body id="top">')
    A('<a class="skip" href="#main">Skip to main content</a>')
    A('<header class="site"><div class="wrap bar">')
    A('<a class="brand" href="/"><img src="/favicon.svg" alt="" width="34" height="34">Desert Sunlight Project</a>')
    A(NAV)
    A('</div></header>')
    A('')
    A('<div class="page-head"><div class="wrap"><h1>AI Legislation</h1><p>Arizona AI bills in the state legislature and in Congress, the Arizona legislators who backed them, and AI lawsuits in Arizona courts.</p></div></div>')
    A('')
    A('<main id="main" class="wrap ail">')
    A('<nav class="jump-local" aria-label="On this page"><ul>')
    A('<li><a href="#overview">Overview</a></li>')
    A('<li><a href="#state-bills">Arizona state bills</a></li>')
    A('<li><a href="#state-legislators">Arizona state legislators</a></li>')
    A('<li><a href="#federal-bills">Arizona in Congress</a></li>')
    A('<li><a href="#legal">Arizona AI lawsuits</a></li>')
    A('<li><a href="#sources">Sources and method</a></li>')
    A('</ul></nav>')
    A('')
    A('<aside class="caveat" aria-labelledby="caveat-h">')
    A('<h2 id="caveat-h">Read this first</h2>')
    A('<p>This page is built from the <a href="https://legislationtracker.ai/" rel="noopener">OIF AI Legislation Tracker</a>, a public record of AI legislation and litigation operated by the <a href="https://openintelligence.foundation/" rel="noopener">Open Intelligence Foundation</a>. The tracker covers AI-related measures only.</p>')
    A('<p><strong>Two kinds of information are kept apart on every record.</strong> The <em>legislative record</em> or <em>court record</em> is the bill number, title, status, sponsor, dates and docket, as the tracker lists them from its sources. The <em>OIF rating</em> is the foundation\'s own reading of what the text could mean for open-source and open-weight AI. A rating is not part of the official record, not legal advice, and not a statement about what a sponsor intended.</p>')
    A('<p>Many state ratings come from an automated screen of the bill text rather than a clause-by-clause reading. Each record says how its rating was reached. A record marked <strong>Not yet rated</strong> has no rating; it is not a finding of no effect.</p>')
    A('<p>The tracker links each Arizona state measure to its State Net record, not to azleg.gov. Check the official record before relying on a status.</p>')
    A('</aside>')
    A('')
    A('<section id="overview" aria-labelledby="overview-h">')
    A('<h2 id="overview-h">Arizona at a glance</h2>')
    A('<dl class="kpis">')
    A(kpi("Arizona state AI measures", c["state_bills"], "since 2019"))
    A(kpi("2026 session", c["state_bills_2026"], "state measures"))
    A(kpi("Enacted state laws", c["state_enacted"]))
    A(kpi("Active state measures", c["state_active"], "not enacted and not dead"))
    A(kpi("Arizona state legislators", c["state_legislators"], "authored a tracked measure"))
    A(kpi("Federal AI bills", c["federal_bills"], "sponsored or cosponsored by Arizona members"))
    A(kpi("119th Congress", c["federal_119"], f'{c["federal_119_introduced_2026"]} introduced in 2026'))
    A(kpi("Arizona AI lawsuits", c["legal_actions"], "filed in Arizona courts"))
    A('</dl>')
    A(f'<p class="note">OIF ratings of the {c["state_bills"]} Arizona state measures: {e(rating_line(c["state_by_rating"]))}.</p>')
    A(f'<p class="note">OIF ratings of the {c["federal_bills"]} federal bills: {e(rating_line(c["federal_by_rating"]))}.</p>')
    A(f'<p class="note">Data dates: state measures built {e(long_date(r["states_generated"]))}, statuses checked {e(long_date(r["states_status_checked"]))}; '
      f'federal bills built {e(long_date(r["federal_generated"]))}, newest action {e(long_date(r["federal_as_of"]))}; '
      f'legal actions built {e(long_date(r["legal_generated"]))}, newest event {e(long_date(r["legal_as_of"]))}.</p>')
    A('</section>')

    # State bills
    A('')
    A('<section id="state-bills" aria-labelledby="state-bills-h">')
    A('<h2 id="state-bills-h">Arizona state bills</h2>')
    years = ", ".join(f"{y}: {n}" for y, n in c["state_bills_by_year"].items())
    stats = ", ".join(f"{k}: {v}" for k, v in c["state_by_status"].items())
    A(f'<p>{c["state_bills"]} Arizona measures on the tracker\'s state AI lists, 2019 on. By session year: {e(years)}. By status: {e(stats)}.</p>')
    A('<div class="controls filters" data-controls="state">')
    A('<div><label for="s-search">Search number, title, sponsor or summary</label><input type="search" id="s-search" autocomplete="off"></div>')
    A('<div><label for="s-session">Session year</label><select id="s-session"><option value="">All years</option>' + options(sorted({str(b["year"]) for b in d["state_bills"]}, reverse=True)) + '</select></div>')
    st_codes = sorted({b["code"] for b in d["state_bills"]})
    A('<div><label for="s-status">Status</label><select id="s-status"><option value="">Any status</option>' + options(st_codes, d["status_labels"]) + '</select></div>')
    A('<div><label for="s-rating">OIF rating</label><select id="s-rating"><option value="">Any rating</option>' + rating_options() + '</select></div>')
    A('</div>')
    A(f'<p class="status" id="s-count" aria-live="polite">Showing {c["state_bills"]} of {c["state_bills"]} measures.</p>')
    A('<ol class="recs" id="s-list">')
    for b in d["state_bills"]:
        A(render_state_bill(b, leg_by_id))
    A('</ol>')
    A('</section>')

    # Legislators
    A('')
    A('<section id="state-legislators" aria-labelledby="state-legislators-h">')
    A('<h2 id="state-legislators-h">Arizona state legislators</h2>')
    A(f'<p>{c["state_legislators"]} Arizona legislators are listed by the tracker as the author of at least one tracked AI measure. The tracker lists one author per state measure and does not list cosponsors. "In office" is the tracker\'s flag for current service.</p>')
    A('<div class="table-wrap" tabindex="0" role="region" aria-label="Arizona state legislators, scroll horizontally for more columns">')
    A('<table><caption class="sr-only">Arizona state legislators who authored tracked AI measures</caption>')
    A('<thead><tr><th scope="col">Legislator</th><th scope="col">Party</th><th scope="col">Chamber</th><th scope="col">District</th><th scope="col">In office</th><th scope="col">Authored measures</th><th scope="col">Links</th></tr></thead><tbody>')
    for p in d["state_legislators"]:
        authored = ", ".join(
            f'<a href="#az-{e(i.lower())}">{e(bills_by_id[i]["num"])} ({bills_by_id[i]["year"]})</a>'
            for i in sorted(p["authored"], key=lambda i: (-bills_by_id[i]["year"], bills_by_id[i]["num"])))
        links = " · ".join(x for x in [link(p["official_url"], "azleg.gov"), link(p["tracker_url"], "OIF")] if x)
        chamber = {"H": "House", "S": "Senate"}.get(p["chamber"], p["chamber"])
        A(f'<tr id="leg-{e(p["id"])}"><td>{e(p["name"])}</td><td>{e(p["party"])}</td><td>{e(chamber)}</td><td>{e(p["district"])}</td>'
          f'<td>{"Yes" if p["current"] else "No"}</td><td>{authored}</td><td>{links}</td></tr>')
    A('</tbody></table></div>')
    A('</section>')

    # Federal
    A('')
    A('<section id="federal-bills" aria-labelledby="federal-bills-h">')
    A('<h2 id="federal-bills-h">Arizona in Congress</h2>')
    by_c = ", ".join(f"{k}th: {v}" for k, v in c["federal_by_congress"].items())
    fst = ", ".join(f"{k}: {v}" for k, v in c["federal_by_status"].items())
    A(f'<p>{c["federal_bills"]} tracked federal AI bills and resolutions were sponsored or cosponsored by a member of Arizona\'s congressional delegation, 2017 on. '
      f'{c["federal_sponsored_by_arizona"]} were sponsored by an Arizona member. By Congress: {e(by_c)}. '
      f'In the 119th Congress (2025–2026): {c["federal_119"]} bills, {c["federal_119_introduced_2026"]} of them introduced in 2026, and {c["federal_119_sponsored_by_arizona"]} sponsored by an Arizona member. '
      f'Became law or agreed to: {c["federal_became_law"]}. By status: {e(fst)}.</p>')
    A('<div class="controls filters" data-controls="federal">')
    A('<div><label for="f-search">Search bill, title, sponsor or summary</label><input type="search" id="f-search" autocomplete="off"></div>')
    A('<div><label for="f-congress">Congress</label><select id="f-congress"><option value="">All Congresses</option>' + "".join(f'<option value="{k}">{k}th Congress</option>' for k in sorted(c["federal_by_congress"], reverse=True)) + '</select></div>')
    A('<div><label for="f-year">Year introduced</label><select id="f-year"><option value="">All years</option>' + options(sorted({str(b["year"]) for b in d["federal_bills"]}, reverse=True)) + '</select></div>')
    fcodes = sorted({b["status"] for b in d["federal_bills"]})
    A('<div><label for="f-status">Status</label><select id="f-status"><option value="">Any status</option>' + options(fcodes, d["status_labels"]) + '</select></div>')
    A('<div><label for="f-rating">OIF rating</label><select id="f-rating"><option value="">Any rating</option>' + rating_options() + '</select></div>')
    A('<div><label for="f-role">Arizona role</label><select id="f-role"><option value="">Sponsored or cosponsored</option><option value="sponsored">Sponsored by an Arizona member</option><option value="cosponsored">Cosponsored only</option></select></div>')
    A('</div>')
    A(f'<p class="status" id="f-count" aria-live="polite">Showing {c["federal_bills"]} of {c["federal_bills"]} bills.</p>')
    A('<ol class="recs" id="f-list">')
    for b in d["federal_bills"]:
        A(render_federal(b))
    A('</ol>')

    A('<h3 id="federal-members">Arizona members of Congress on the tracker</h3>')
    A(f'<p>{c["federal_members"]} Arizona members, current and former, sponsored or cosponsored at least one tracked AI bill.</p>')
    A('<div class="table-wrap" tabindex="0" role="region" aria-label="Arizona members of Congress, scroll horizontally for more columns">')
    A('<table><caption class="sr-only">Arizona members of Congress and their tracked AI bills</caption>')
    A('<thead><tr><th scope="col">Member</th><th scope="col">Party</th><th scope="col">Seat</th><th scope="col">In office</th><th scope="col">Sponsored</th><th scope="col">Cosponsored</th><th scope="col">Links</th></tr></thead><tbody>')
    for p in d["federal_members"]:
        def bl(keys):
            return ", ".join(f'<a href="#fed-{e(k)}">{e(fed_by_key[k]["cite"])} ({fed_by_key[k]["congress"]}th)</a>'
                             for k in sorted(keys, key=lambda k: fed_by_key[k]["intro"], reverse=True)) or "None"
        seat = "Senate" if p["chamber"] == "S" else f'House, district {e(p["district"])}'
        links = " · ".join(x for x in [link(p["official_url"], "Official site"), link(p["tracker_url"], "OIF")] if x)
        A(f'<tr id="mem-{e(p["id"])}"><td>{e(p["name"])}</td><td>{e(p["party"])}</td><td>{seat}</td><td>{"Yes" if p["current"] else "No"}</td>'
          f'<td>{bl(p["sponsored"])}</td><td>{bl(p["cosponsored"])}</td><td>{links}</td></tr>')
    A('</tbody></table></div>')
    A('</section>')

    # Legal
    A('')
    A('<section id="legal" aria-labelledby="legal-h">')
    A('<h2 id="legal-h">Arizona AI lawsuits and enforcement actions</h2>')
    A(f'<p>{c["legal_actions"]} actions on the tracker were filed in Arizona courts. The tracker says its legal docket is curated by research, not drawn from a feed, so it is not exhaustive. '
      f'OIF ratings of these actions: {e(rating_line(c["legal_by_rating"]))}.</p>')
    A('<ol class="recs" id="l-list">')
    for x in d["legal_actions"]:
        A(render_case(x))
    A('</ol>')
    A('</section>')

    # Sources
    A('')
    A('<section id="sources" aria-labelledby="sources-h">')
    A('<h2 id="sources-h">Sources and method</h2>')
    A('<ul class="sources">')
    A('<li><a href="https://legislationtracker.ai/" rel="noopener">OIF AI Legislation Tracker</a>, operated by the Open Intelligence Foundation. <a href="https://legislationtracker.ai/llms-full.txt" rel="noopener">Data guide</a>.</li>')
    A(f'<li>State measures: {e(d["sources"]["state_measures_source"])}.</li>')
    for s in d["sources"]["federal_sources"]:
        A(f'<li>Federal bills: {e(s)}.</li>')
    A('<li>Legal actions: sources are listed on each case as the tracker gives them.</li>')
    A('<li>The compact data file behind this page: <a href="/data/ai-legislation.json">data/ai-legislation.json</a>.</li>')
    A('</ul>')
    A('<p>OIF rating scale for open-source and open-weight AI: −2 Direct threat; −1 Friction; 0 No material effect; +1 Helpful; +2 Champions open AI; no score means Not yet rated.</p>')
    A('<p>Errors in a tracker record can be reported to the foundation at <a href="https://openintelligence.foundation/contact-us/" rel="noopener">openintelligence.foundation/contact-us</a>.</p>')
    A('</section>')
    A('</main>')
    A('')
    A('<footer class="site"><div class="wrap row">')
    A('<p>Desert Sunlight Project is being organized as an Arizona nonprofit corporation. It is not yet recognized as tax-exempt by the IRS.</p>')
    A('<p>Mesa, Arizona · Founded by D.A. Williams</p>')
    A('</div></footer>')
    A('<a class="to-top" href="#top" aria-label="Back to top" title="Back to top"><span class="arw" aria-hidden="true">&#8593;</span><span class="lbl">Back to top</span></a>')
    A('<script src="/site.js" defer></script>')
    A('<script src="/ai-legislation/ai-legislation.js" defer></script>')
    A('</body>')
    A('</html>')
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-dir", help="read the OIF feed files from this directory instead of downloading")
    ap.add_argument("--render-only", action="store_true", help="rebuild the page from data/ai-legislation.json")
    ap.add_argument("--check", action="store_true", help="exit 1 if ai-legislation.html is out of date")
    a = ap.parse_args()

    if not (a.render_only or a.check):
        d = build_data(load_feeds(a.from_dir))
        DATA.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {DATA.relative_to(ROOT)}")
    d = json.loads(DATA.read_text(encoding="utf-8"))
    page = render(d)
    if a.check:
        if OUT.exists() and OUT.read_text(encoding="utf-8") == page:
            print("ai-legislation.html is up to date")
            return
        sys.exit("ai-legislation.html is out of date; run python3 tools/build_ai_legislation.py --render-only")
    OUT.write_text(page, encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}")
    print(json.dumps(d["counts"], indent=1))


if __name__ == "__main__":
    main()
