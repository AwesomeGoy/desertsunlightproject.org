#!/usr/bin/env python3
"""Build the client-side search index for search.html.

Reads only files already in this repository and writes search/index.json:
  - public-dollars/data/medicare.json   CMS 2024 Medicare DMEPOS suppliers (Arizona)
  - public-dollars/data/grants.json     USASpending FY2024-FY2025 federal assistance awards (Arizona)
  - data/civic-watch.json               Civic Watch dispatches
  - errors-and-questions.html           Errors and Questions entries
  - data/ai-legislation.json            Arizona AI Legislation records
  - tools.html / index.html             Desert Sunlight Project tools and sections (Projects)

Usage:
  python3 tools/build_search_index.py          # write search/index.json
  python3 tools/build_search_index.py --check  # exit 1 if search/index.json is out of date
"""
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "search" / "index.json"


def clean(s):
    """Strip tags and unescape entities, collapse whitespace."""
    if s is None:
        return ""
    s = re.sub(r"<[^>]+>", " ", str(s))
    s = html.unescape(s)
    return " ".join(s.split())


def clip(s, n=240):
    s = clean(s)
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


def money(v):
    if v is None:
        return ""
    sign = "-" if v < 0 else ""
    return sign + "${:,.0f}".format(abs(v)) if abs(v) >= 100 else sign + "${:,.2f}".format(abs(v))


MATCH = {
    "within": "Building match: inside a footprint",
    "nearest_5m": "Building match: nearest footprint within 5 m",
    "unmatched": "Building match: none",
}


def dollars_in(text):
    """First dollar figure written in a Civic Watch amount field, for sorting only."""
    m = re.search(r"\$\s?([0-9][0-9,]*(?:\.[0-9]+)?)", text or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def public_dollars(path, dataset):
    d = json.loads((ROOT / path).read_text())
    counties = d["counties"]
    out = []
    for s in d["suppliers"]:
        county = counties.get(s.get("county") or "", "")
        county_label = (county + " County") if county else ""
        rid = s.get("id") or s["npi"]
        if dataset == "medicare":
            ds_q = ""
            label = "Medicare DMEPOS"
            amount_label = "2024 Medicare payments"
            ident = "NPI " + s["npi"]
            extra = [s.get("specialty"), s.get("supplier_group"), s.get("chain"), s["npi"]]
            bits = [s.get("specialty") or ""]
            if s.get("chain"):
                bits.append("Chain: " + s["chain"])
        else:
            ds_q = "dataset=grants&"
            label = "USASpending"
            amount_label = "FY2024–FY2025 award amount"
            ident = "UEI " + s["uei"] if s.get("uei") else ""
            agencies = [a.get("name") for a in (s.get("agencies") or []) if a.get("name")]
            items = [t.get("text") for t in (s.get("top_items") or []) if t.get("text")]
            extra = [s.get("specialty"), s.get("uei")] + agencies + items
            bits = [s.get("specialty") or ""]
            if s.get("awards") is not None:
                bits.append("{:,} award{}".format(s["awards"], "" if s["awards"] == 1 else "s"))
        snippet = s.get("context") or ". ".join(b for b in bits if b)
        sqft = s.get("sqft")
        rec = {
            "d": dataset,
            "dl": label,
            "t": clean(s["name"]),
            "a": clean(s.get("address")),
            "c": clean(s.get("city")),
            "z": clean(s.get("zip")),
            "co": county_label,
            "id": ident,
            "amt": s.get("payment"),
            "al": amount_label,
            "bm": MATCH.get(s.get("building_match"), ""),
            "sn": clip(snippet),
            "u": "/public-dollars.html?{}q={}#table-section".format(ds_q, rid),
            "ul": "View in the Public Dollars table",
        }
        if sqft is not None and s.get("building_match") != "unmatched":
            rec["bm"] += " · about {:,} sq ft footprint".format(round(sqft))
        hay = [rec["t"], rec["a"], rec["c"], rec["z"], county_label, county, rid] + [clean(x) for x in extra if x]
        rec["k"] = " ".join(h for h in hay if h).lower()
        out.append(rec)
    return out, d


def civic():
    d = json.loads((ROOT / "data" / "civic-watch.json").read_text())
    bodies = {b["key"]: b["name"] for b in d["bodies"]}
    out = []
    for x in d["dispatches"]:
        body = bodies.get(x["body"], x.get("decided_by", ""))
        paras = [clean(p) for p in x.get("summary_paragraphs", [])]
        subs = [clean(p) for p in x.get("subitems", []) or []]
        src = (x.get("sources") or [{}])[0]
        amount = clean(x.get("amount"))
        rec = {
            "d": "civic",
            "dl": "Civic Watch",
            "t": clean(x["title"]),
            "m": " · ".join(p for p in [clean(x.get("date_display")), body, ("Item " + clean(x["item"])) if x.get("item") else ""] if p),
            "amt": dollars_in(amount),
            "at": amount,
            "st": clean(x.get("status")),
            "sn": clip(paras[0] if paras else "", 260),
            "u": "/civic-watch.html#" + x["id"],
            "ul": "Read the Civic Watch dispatch",
        }
        if src.get("url"):
            rec["p"] = src["url"]
            rec["pl"] = clean(src.get("label")) or "Source record"
        hay = [rec["t"], body, x.get("decided_by"), x.get("item"), amount, x.get("status"), x.get("date_display")] + paras + subs
        rec["k"] = " ".join(clean(h) for h in hay if h).lower()
        out.append(rec)
    return out


def errors_questions():
    src = (ROOT / "errors-and-questions.html").read_text()
    out = []
    for m in re.finditer(r'<li class="dispatch" id="(eq-[^"]+)">(.*?)\n</li>', src, re.S):
        eid, block = m.group(1), m.group(2)
        title = clean(re.search(r"<h5>(.*?)</h5>", block, re.S).group(1))
        sl = re.search(r'<span class="sumline">(.*?)</span></summary>', block, re.S)
        meta = clean(sl.group(1)) if sl else ""
        body = block.split('<div class="dsp-body">', 1)[-1]
        paras = [clean(x) for x in re.findall(r"<p(?![^>]*dateline)(?![^>]*permalink)[^>]*>(.*?)</p>", body, re.S)]
        paras = [x for x in paras if x]
        links = re.findall(r'href="(https?://[^"]+)"', block)
        rec = {
            "d": "civic",
            "dl": "Errors and Questions",
            "t": title,
            "m": meta,
            "sn": clip(paras[0] if paras else "", 260),
            "u": "/errors-and-questions.html#" + eid,
            "ul": "Read the Errors and Questions entry",
        }
        if links:
            rec["p"] = html.unescape(links[0])
            rec["pl"] = "Linked record"
        rec["k"] = clean(block).lower()
        out.append(rec)
    if not out:
        raise SystemExit("errors-and-questions.html: no entries found")
    return out


def ai_legislation():
    d = json.loads((ROOT / "data" / "ai-legislation.json").read_text())
    out = []

    def add(rec, hay):
        rec["d"] = "ai"
        rec["k"] = " ".join(clean(h) for h in hay if h).lower()
        out.append(rec)

    for b in d["state_bills"]:
        anchor = "az-" + b["id"].lower()
        rec = {
            "dl": "AI Legislation · Arizona bill",
            "t": "{} ({}) — {}".format(clean(b["num"]), b["session"], clean(b["title"])),
            "m": " · ".join(p for p in [clean(b.get("status_label")), ("Sponsor: " + clean(b["sponsor_line"])) if b.get("sponsor_line") else ""] if p),
            "sn": clip(b.get("summary")),
            "u": "/ai-legislation.html#" + anchor,
            "ul": "View on AI Legislation",
        }
        if b.get("source_url"):
            rec["p"] = b["source_url"]
            rec["pl"] = "Source record"
        add(rec, [b["num"], b["id"], b["title"], b.get("summary"), b.get("sponsor_line"), b.get("sponsor_name"),
                  b.get("status_label"), b.get("status_text"), "Arizona legislature state bill"]
            + [h[1] for h in b.get("history", [])])
    for b in d["federal_bills"]:
        sp = b.get("sponsor") or {}
        cos = [c.get("name") if isinstance(c, dict) else c for c in (b.get("arizona_cosponsors") or [])]
        rec = {
            "dl": "AI Legislation · Federal bill",
            "t": "{} ({}th Congress) — {}".format(clean(b["cite"]), b["congress"], clean(b["title"])),
            "m": " · ".join(p for p in [clean(b.get("status_label")), ("Sponsor: " + clean(sp.get("name")) + (" (" + sp["state"] + ")" if sp.get("state") else "")) if sp.get("name") else ""] if p),
            "sn": clip(b.get("summary") or b.get("official_title")),
            "u": "/ai-legislation.html#fed-" + b["key"].lower(),
            "ul": "View on AI Legislation",
        }
        if b.get("congress_gov_url"):
            rec["p"] = b["congress_gov_url"]
            rec["pl"] = "Congress.gov"
        add(rec, [b["cite"], b["key"], b["title"], b.get("official_title"), b.get("summary"), sp.get("name"),
                  b.get("status_label"), b.get("status_sentence"), "Congress federal bill"] + cos)
    bills_by_id = {b["id"]: b for b in d["state_bills"]}
    for p in d["state_legislators"]:
        ch = {"H": "House", "S": "Senate"}.get(p.get("chamber"), p.get("chamber"))
        authored = [bills_by_id[i]["num"] for i in p.get("authored", []) if i in bills_by_id]
        rec = {
            "dl": "AI Legislation · Arizona legislator",
            "t": clean(p["name"]),
            "m": " · ".join(x for x in [clean(p.get("body")), ("District " + str(p["district"])) if p.get("district") else "",
                                        ("{} bill{} authored".format(len(authored), "" if len(authored) == 1 else "s"))] if x),
            "sn": ("Authored: " + ", ".join(authored)) if authored else "",
            "u": "/ai-legislation.html#leg-" + p["id"],
            "ul": "View on AI Legislation",
        }
        add(rec, [p["name"], p.get("body"), "legislator", ch] + authored)
    for p in d["federal_members"]:
        ch = {"H": "U.S. House", "S": "U.S. Senate"}.get(p.get("chamber"), p.get("chamber"))
        n_s, n_c = len(p.get("sponsored", []) or []), len(p.get("cosponsored", []) or [])
        rec = {
            "dl": "AI Legislation · Arizona member of Congress",
            "t": clean(p["name"]),
            "m": " · ".join(x for x in [ch, ("District " + str(p["district"])) if p.get("district") else ""] if x),
            "sn": "{} sponsored, {} cosponsored among the federal AI bills listed on AI Legislation.".format(n_s, n_c),
            "u": "/ai-legislation.html#mem-" + p["id"],
            "ul": "View on AI Legislation",
        }
        add(rec, [p["name"], ch, "member of Congress"])
    for c in d["legal_actions"]:
        rec = {
            "dl": "AI Legislation · Court case",
            "t": clean(c.get("short") or c["caption"]),
            "m": " · ".join(x for x in [clean(c.get("court")), ("Docket " + clean(c["docket"])) if c.get("docket") else "", clean(c.get("status_label"))] if x),
            "sn": clip(c.get("summary")),
            "u": "/ai-legislation.html#case-" + c["id"],
            "ul": "View on AI Legislation",
        }
        srcs = c.get("sources") or []
        if srcs and srcs[0].get("url"):
            rec["p"] = srcs[0]["url"]
            rec["pl"] = clean(srcs[0].get("label")) or "Source record"
        add(rec, [c.get("short"), c["caption"], c.get("court"), c.get("docket"), c.get("summary"), c.get("type_label"), c.get("category_label"), "lawsuit court case"])
    return out


def projects():
    tools = (ROOT / "tools.html").read_text()
    found = {}
    for m in re.finditer(r'<article class="tool"[^>]*>.*?<h2[^>]*>(.*?)</h2><p>(.*?)</p>.*?<a class="btn" href="(http[^"]+)"', tools, re.S):
        found[clean(m.group(1))] = (clean(m.group(2)), m.group(3))
    tags = {"ZombieLaws.org": "Laws", "Dangerous Munitions Near Me": "Hazards", "Buried Risk Reports": "Data"}
    out = []
    for name, tag in tags.items():
        if name not in found:
            raise SystemExit("tools.html: could not find tool " + name)
        desc, url = found[name]
        out.append({"d": "projects", "dl": "Projects · " + tag, "t": name, "sn": desc,
                    "u": url, "ul": "Open " + name, "ext": True,
                    "k": (name + " " + tag + " " + desc + " desert sunlight project tool").lower()})
    sections = [
        ("Public Dollars vs. Physical Reality", "/public-dollars.html",
         "Arizona public payment records set beside the buildings at the listed addresses, from CMS Medicare DMEPOS files and USASpending federal assistance awards."),
        ("Civic Watch", "/civic-watch.html", None),
        ("AI Legislation", "/ai-legislation.html", None),
        ("Errors and Questions", "/errors-and-questions.html", None),
    ]
    for name, url, desc in sections:
        page = (ROOT / url.lstrip("/")).read_text()
        if desc is None:
            m = re.search(r'<meta name="description" content="([^"]*)"', page)
            desc = clean(m.group(1)) if m else ""
        out.append({"d": "projects", "dl": "Projects · Desert Sunlight Project section", "t": name, "sn": desc,
                    "u": url, "ul": "Open " + name,
                    "k": (name + " " + desc + " desert sunlight project").lower()})
    return out


def build():
    med, mfull = public_dollars("public-dollars/data/medicare.json", "medicare")
    gra, gfull = public_dollars("public-dollars/data/grants.json", "grants")
    cw = civic()
    eq = errors_questions()
    ai = ai_legislation()
    pr = projects()
    records = med + gra + cw + eq + ai + pr
    counts = {
        "medicare": len(med), "grants": len(gra), "civic": len(cw) + len(eq),
        "civic_dispatches": len(cw), "errors_questions": len(eq),
        "ai": len(ai), "projects": len(pr), "all": len(records),
    }
    mari = {
        "medicare": sum(1 for s in mfull["suppliers"] if s.get("county") == "013"),
        "grants": sum(1 for s in gfull["suppliers"] if s.get("county") == "013"),
    }
    index = {
        "generated_from": {
            "medicare": "public-dollars/data/medicare.json (generated {})".format(mfull.get("generated")),
            "grants": "public-dollars/data/grants.json (generated {})".format(gfull.get("generated")),
            "civic": "data/civic-watch.json",
            "errors_questions": "errors-and-questions.html",
            "ai": "data/ai-legislation.json",
            "projects": "tools.html and the section pages",
        },
        "counts": counts,
        "maricopa_counts": mari,
        "records": records,
    }
    return json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n"


def main():
    text = build()
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("search/index.json is out of date")
            return 1
        print("search/index.json is up to date")
        return 0
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text)
    data = json.loads(text)
    print("wrote", OUT.relative_to(ROOT), json.dumps(data["counts"]), "maricopa", json.dumps(data["maricopa_counts"]), OUT.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
