#!/usr/bin/env python3
"""Builds the website of Snakepit from pages/, decks/ and data/ into docs/.

    python3 build.py            build
    python3 build.py --serve    build, and show it on http://127.0.0.1:8090/ (builds again before each page)
    python3 build.py --slides   build, and make the PDFs and the preview pictures of the slides again, with Chrome or Chromium

Needs Python 3.11 or newer and nothing else. See README.md.
"""

import argparse
import functools
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
from pathlib import Path
from urllib.parse import quote_plus

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
SITE = "http://snakep.it/"  # for search engines, and for the links in the PDFs

NAV = [("snakebite/", "The standard"), ("pipelines/", "Pipelines"), ("snakekeeper/", "Snakekeeper"), ("snakenest/", "Snakenest"),
       ("slides/", "Slides"), ("roadmap/", "Roadmap"), ("about/", "About")]
# Addresses of the old WordPress site, so that links to them still work
OLD = {"overview": "pipelines/", "project-details": "snakebite/", "contact": "about/", "blog": "news/",
       "snakebite-metagenomics": "pipelines/metag/", "snakebite-rnaseq": "pipelines/rnaseq/", "snakebite-mirna": "pipelines/mirna/",
       "snakebite-gbs": "pipelines/", "2026/01/26/metag-self-provided-assemblies": "news/",
       "2026/01/16/eggnog-7-added-to-the-metag-pipeline": "news/", "2023/03/28/release-version-ready": "news/",
       "2023/02/20/webpage-started": "news/"}
PARTS = {"bite": "Snakebite", "keep": "Snakekeeper", "nest": "Snakenest", "pit": "Snakepit"}
STATES = {"use": "In use", "first": "First runs", "simulated": "Tested on simulated data", "dev": "In development", "moving": "Moving to the standard", "retired": "Retired"}
# The words of docs/pipeline.yaml, and how the website says them. The order here is the one on the website
STATE_KEYS = {"in use": "use", "first runs": "first", "simulated data": "simulated", "in development": "dev", "moving": "moving", "retired": "retired"}
DATA = {"shotgun metagenome": "Shotgun metagenomes", "metatranscriptome": "Metatranscriptomes", "amplicon": "Amplicons", "whole genome": "Whole genomes", "GBS": "GBS", "RNA-seq": "RNA-seq",
        "small RNA": "Small RNA", "long reads": "Long reads"}
TOPICS = {"data quality": "Are the data good?", "identity": "Are the samples who they should be?", "community": "Who is in there?", "function": "What can they do?", "genomes": "Which genomes are in there?",
          "variants": "Which variants are there?", "expression": "Which genes are active?"}
PARTS_OF_STANDARD = {"layout": "Shared layout", "containers": "Tools in containers", "escalation": "Retries with more memory", "reports": "Report for each module", "checksums": "Checksums of results",
                     "docs": "Guides", "register": "Runs from Snakekeeper"}
SPELLING = {"kraken2": "Kraken 2", "bowtie2": "Bowtie 2", "samtools": "SAMtools", "metabat2": "MetaBAT 2", "maxbin2": "MaxBin2", "md5sum": "md5sum", "bgzip": "bgzip"}
MARK = ('<svg class="mark" viewBox="0 0 34 34" aria-hidden="true">'
        + "".join(f'<rect x="{x * 7 + .5}" y="{y * 7 + .5}" width="5.6" height="5.6" rx="1.4"{extra}/>' for x, y, extra in
                  [(4, 0, ' class="head"'), (3, 0, ""), (2, 0, ""), (1, 0, ""), (0, 0, ""), (0, 1, ""), (0, 2, ""), (1, 2, ""), (2, 2, ""), (3, 2, ""), (4, 2, ""),
                   (4, 3, ""), (4, 4, ""), (3, 4, ""), (2, 4, ""), (1, 4, ""), (0, 4, "")]) + "</svg>")


def read(path):
    return path.read_text(encoding="utf-8")


def data(name):
    with open(ROOT / "data" / f"{name}.toml", "rb") as f:
        return tomllib.load(f)


def esc(text):
    return html.escape(str(text), quote=True)


def front_matter(text):
    """The lines `key: value` in the comment that a page or deck starts with, and the rest."""
    m = re.match(r"<!--\n(.*?)\n-->\n", text, re.S)
    if not m:
        raise SystemExit("A page has to start with <!-- and its title")
    return dict(line.split(": ", 1) for line in m[1].splitlines() if line.strip()), text[m.end():]


# ---- parts of pages that come from the pipelines, see collect.py ----------------------------------------------------

def md(text):
    """`code`, **bold** and [links](address) in the texts that pipelines write about themselves."""
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(text))
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"\[((?:[^\[\]]|<[^>]+>)+)\]\((https?://[^\s)]+)\)", r'<a href="\2">\1</a>', text)


def paragraphs(items):
    return "".join(f"<p>{md(x)}</p>" for x in items or [])


def bullets(items):
    return f'<ul>{"".join(f"<li>{md(x)}</li>" for x in items)}</ul>' if items else ""


def breakable(text):
    """A path that breaks after a slash and not in the middle of a name."""
    return esc(text).replace("/", "/<wbr>")


def day(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {'January February March April May June July August September October November December'.split()[int(m) - 1]} {y}"


def same(name):
    """Pipelines write the same tool as Kraken2, kraken2 or Kraken 2."""
    key = re.sub(r"[^a-z0-9]", "", name.lower().split("(")[0])
    return key, SPELLING.get(key, name)


def load_pipelines():
    d = data("pipelines")
    collected = ROOT / "data" / "collected"
    for i, entry in enumerate(d["pipeline"]):
        file = collected / f'{entry["id"]}.json'
        if not file.is_file():
            raise SystemExit(f"{file.relative_to(ROOT)} is missing: run collect.py {entry['id']}")
        p = d["pipeline"][i] = json.loads(read(file)) | entry
        p["state"] = STATE_KEYS.get(p["status"]["state"])
        if not p["state"]:
            raise SystemExit(f'{entry["repo"]}: docs/pipeline.yaml has the state "{p["status"]["state"]}", which nobody knows. One of: {", ".join(STATE_KEYS)}')
        for m in p["modules"]:
            for t in m["tools"]:
                t["key"], t["name"] = same(t["name"])
        for key, words in (("data", DATA), ("topics", TOPICS)):
            for x in p[key]:
                if x not in words:
                    raise SystemExit(f'{entry["repo"]}: "{x}" under `{key}` in docs/pipeline.yaml is new. Give it a name in build.py, or take one of: {", ".join(words)}')
        p["tool_count"] = len({t["key"] for m in p["modules"] for t in m["tools"] if not t.get("method")})
    order = list(STATES)
    d["pipeline"].sort(key=lambda p: order.index(p["state"]))
    d["versions"] = {p["id"]: p["version"] for p in d["pipeline"]} | {k: v["version"] for k, v in json.loads(read(collected / "tools.json")).items()}
    return d


def badge(state):
    return f'<span class="state state-{state}">{esc(STATES[state])}</span>'


def where(p):
    """Where the code is, as a link if everybody can open it."""
    if p.get("private"):
        return '<span class="quiet">Not public yet</span>'
    branch = p.get("branch", "main")
    return f'<a href="https://github.com/fischuu/{p["repo"]}{"" if branch == "main" else "/tree/" + branch}">GitHub</a>'


def pipelines_table(d, n=6):
    """The front page: not all, however many there will be."""
    rows = "".join(f'<tr><th scope="row"><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a></th><td>{md(p["question"])}</td><td>{badge(p["state"])}</td></tr>' for p in d["pipeline"][:n])
    return f'<div class="scroll"><table class="pipes"><thead><tr><th>Pipeline</th><th>The question it answers</th><th>State</th></tr></thead><tbody>{rows}</tbody></table></div>'


def start_with(d):
    """Links to the catalogue, one for each kind of data that any pipeline takes."""
    found = {x for p in d["pipeline"] + d["older"] for x in p["data"]}
    return '<ul class="chips">' + "".join(f'<li><a href="/pipelines/?data={quote_plus(k)}">{esc(v)}</a></li>' for k, v in DATA.items() if k in found) + "</ul>"


def strip(p, link=""):
    """A pipeline as a snake: one group for each module, one square for each tool."""
    groups = []
    for m in p["modules"]:
        cells = "".join(f'<i data-tool="{esc(t["name"])}" title="{esc(t["name"])}"></i>' for t in m["tools"] if not t.get("method")) or '<i class="none"></i>'
        groups.append(f'<li{" class=opt" if m["optional"] else ""}><a href="{link}#{m["name"]}" title="{esc(m["question"])}"><span class="cells" aria-hidden="true">{cells}</span><span class="label">{esc(m["name"])}</span></a></li>')
    return f'<ol class="strip" aria-label="The modules of {esc(p["name"])}">{"".join(groups)}</ol>'


def words(*parts):
    return esc(" ".join(str(x) for x in parts if x).lower())


def catalogue(d):
    out = []
    for p in d["pipeline"]:
        text = words(p["name"], p["repo"], p["question"], p["summary"], " ".join(p["data"] + p["topics"]), " ".join(p.get("about") or []), " ".join(f"{k} {v}" for k, v in (p.get("highlights") or {}).items()),
                     " ".join(f'{m["name"]} {m["question"]} {m["does"]}' for m in p["modules"]), " ".join(t["name"] for m in p["modules"] for t in m["tools"]))
        after = [x for x in d["pipeline"] if x["repo"] in (p.get("after") or [])]
        facts = [f'{len(p["modules"])} modules, {p["tool_count"]} tools', f'Version {esc(p["version"])}', where(p)]
        modules = "".join(f'<li><a href="/pipelines/{p["id"]}/#{m["name"]}"><code>{esc(m["name"])}</code></a> {md(m["question"])}{" <em>Optional</em>" if m["optional"] else ""}</li>' for m in p["modules"])
        out.append(f'''<li class="entry" data-data="{esc("|".join(p["data"]))}" data-topics="{esc("|".join(p["topics"]))}" data-text="{text}">
<div class="entry-head"><h3><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a></h3>{badge(p["state"])}<p class="entry-facts">{"".join(f"<span>{x}</span>" for x in facts)}</p></div>
<p class="q">{md(p["question"])}</p>
<p class="measure">{md(p["summary"])}{"".join(f' It comes after <a href="/pipelines/{x["id"]}/">{esc(x["name"])}</a>.' for x in after)}</p>
{strip(p, f"/pipelines/{p['id']}/")}
<p class="hits" hidden></p>
<details><summary>What each module answers</summary><ul class="answers">{modules}</ul></details>
</li>''')
    return f'<ul class="cat">{"".join(out)}</ul>'


def older(d):
    return '<ul class="cat cat-old">' + "".join(
        f'<li class="entry" data-data="{esc("|".join(p["data"]))}" data-topics="{esc("|".join(p["topics"]))}" data-text="{words(p["name"], p["what"], " ".join(p["data"] + p["topics"]))}">'
        f'<h3>{esc(p["name"])}</h3><p>{p["what"]}</p><p class="quiet">{p["plan"]}. {where(p)}</p></li>' for p in d["older"]) + "</ul>"


def finder(d):
    """Chips for what there is, so a new kind of data gets its chip with the first pipeline for it. js/site.js makes them work."""
    everything = d["pipeline"] + d["older"]
    def chips(key, names):
        count = {k: sum(k in p[key] for p in everything) for k in names}
        return "".join(f'<button type="button" aria-pressed="false" data-key="{key}" data-value="{esc(k)}">{esc(v)} <span>{count[k]}</span></button>' for k, v in names.items() if count[k])
    return f'''<form class="finder" role="search" hidden>
<fieldset><legend>What do you have?</legend><div class="chips">{chips("data", DATA)}</div></fieldset>
<fieldset><legend>What do you want to know?</legend><div class="chips">{chips("topics", TOPICS)}</div></fieldset>
<div class="find"><label for="find">Search in pipelines, modules and tools</label><input id="find" type="search" placeholder="for example kraken, assembly or sex" autocomplete="off" spellcheck="false"></div>
<p class="found"><span role="status"></span> <button type="button" class="reset" hidden>Show all</button></p>
</form>'''


def tool_index(d):
    """Every tool in every pipeline, so that nobody has to open all of them to find one."""
    found = {}
    for p in d["pipeline"]:
        for m in p["modules"]:
            for t in m["tools"]:
                x = found.setdefault(t["key"], {"name": t["name"], "purpose": [], "use": {}, "reference": None})
                x["reference"] = x["reference"] or t.get("reference")
                if t["purpose"] not in x["purpose"]:
                    x["purpose"].append(t["purpose"])
                x["use"].setdefault((p["id"], p["name"]), []).append((m["name"], t["version"]))
    rows = []
    for key, x in sorted(found.items()):
        name = f'<a href="{esc(x["reference"])}">{esc(x["name"])}</a>' if x["reference"] else esc(x["name"])
        use = "".join(f'<li><a href="/pipelines/{i}/#{mods[0][0]}">{esc(n)}</a> {", ".join(sorted({v for _, v in mods if v})) or "<span class=quiet>version not given</span>"} '
                      f'<span class="quiet">in {", ".join(f"<code>{esc(m)}</code>" for m, _ in mods)}</span></li>' for (i, n), mods in x["use"].items())
        rows.append(f'<tr data-text="{words(x["name"], key, " ".join(x["purpose"]), " ".join(n for _, n in x["use"]))}"><th scope="row">{name}</th><td>{"; ".join(md(y) for y in x["purpose"][:3])}</td><td><ul>{use}</ul></td></tr>')
    return (f'<div class="find narrow" data-filter="tools" hidden><label for="find-tool">Search in {len(found)} tools</label><input id="find-tool" type="search" placeholder="for example binning or DIAMOND" autocomplete="off" spellcheck="false"><span role="status" class="quiet"></span></div>'
            f'<div class="scroll"><table class="tool-index" id="tools"><thead><tr><th>Tool</th><th>What for</th><th>Where, and in which version</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'), len(found)


def standard_matrix(d):
    """Which pipeline has which part of the standard. One row for each pipeline, so it can grow."""
    head = "".join(f'<th scope="col">{x}</th>' for x in PARTS_OF_STANDARD.values())
    cells = {"yes": '<td class="yes"><span aria-hidden="true">●</span><span class="sr">yes</span></td>', "no": '<td class="no"><span aria-hidden="true">–</span><span class="sr">not yet</span></td>'}
    rows = "".join(f'<tr><th scope="row"><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a>{"" if p["branch"] == "main" else " <small>on a branch</small>"}</th>'
                   + "".join(cells.get(p["has"].get(k, "no")) or f'<td class="part">{esc(p["has"][k])}</td>' for k in PARTS_OF_STANDARD) + "</tr>" for p in d["pipeline"])
    return f'<div class="scroll"><table class="matrix"><thead><tr><td></td>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def get_it(p):
    if p.get("private"):
        return '<p>The repository isn\'t public yet. <a href="/about/#contact">Write to us</a> if you\'d like to try it early.</p>'
    branch, link = p["branch"], f'https://github.com/fischuu/{p["repo"]}'
    text = "" if branch == "main" else "<p>The shared format is on a branch of its own for now. The default branch still has the old layout.</p>"
    text += f'<pre><code>git clone {"" if branch == "main" else f"-b {branch} "}\\\n  {link}.git</code></pre>'
    guides = [(re.sub(r"^\d+-|\.md$", "", f).replace("-", " "), f) for f in p["docs"]]
    links = [f'<a href="{link}/blob/{branch}/docs/{f}">{esc(n)}</a>' for n, f in guides]
    links += [f'<a href="{esc(u if u.startswith("http") else f"{link}/blob/{branch}/{u}")}">{esc(n)}</a>' for n, u in (p.get("links") or {}).items()]
    return text + (f'<p>Guides: {", ".join(links)}.</p>' if links else f'<p>Its <a href="{link}/tree/{branch}#readme">README</a> says how to start.</p>')


def result(r):
    return f'<li{" class=first" if r.get("first") else ""}><code>{breakable(r["path"])}</code> <span>{md(r["is"])}</span></li>'


def module_details(p, m):
    tools = "".join(f'<tr><th scope="row">{f"""<a href="{esc(t["reference"])}">{esc(t["name"])}</a>""" if t.get("reference") else esc(t["name"])}</th><td class="num">{esc(t["version"]) or "<span class=quiet>not given</span>"}</td><td>{md(t["purpose"])}</td></tr>' for t in m["tools"])
    single = "".join(f"<code>{esc(t)}</code> " for t in m["targets"])
    n = sum(not t.get("method") for t in m["tools"])
    count = f'{n or "no"} tool{"" if n == 1 else "s"}'
    return f'''<details class="mod" id="{m["name"]}"><summary><code>{esc(m["name"])}</code><span class="mq">{md(m["question"])}</span><span class="mc">{"Optional, " if m["optional"] else ""}{count}</span></summary>
<div class="mod-body"><div>
<p>{md(m["does"])}</p>
{f'<h3>Results</h3><ul class="results">{"".join(map(result, m["results"]))}</ul>' if m["results"] else ""}
<h3>Run it</h3><pre><code>bash {esc(p["run"])} {esc(m["name"])}</code></pre>
{f'<p class="single">Or one part of it: {single}</p>' if single else ""}
{f'<p class="quiet">The report is <code>Rreports/{esc(m["name"])}.pdf</code></p>' if m["report"] else ""}
</div>
{f'<div class="scroll"><table><thead><tr><th>Tool</th><th>Version</th><th>What for</th></tr></thead><tbody>{tools}</tbody></table></div>' if tools else ""}
</div></details>'''


def pipeline_page(p, d):
    first = [(m, r) for m in p["modules"] for r in m["results"] if r.get("first")]
    chart = ""
    if p.get("flowchart"):
        chart = (f'<section class="wrap"><h2>The whole flow</h2><figure class="chart"><a href="/img/{p["flowchart"]}"><img src="/img/{p["flowchart"]}" alt="Flow diagram of {esc(p["name"])}" loading="lazy"></a>'
                 f'<figcaption>{md(p["chart"])}. Open the picture to see it in full size.</figcaption></figure></section>')
    after = [x for x in d["pipeline"] if x["repo"] in (p.get("after") or [])]
    then = [x for x in d["pipeline"] if p["repo"] in (x.get("after") or [])]
    link = lambda xs: ", ".join(f'<a href="/pipelines/{x["id"]}/">{esc(x["name"])}</a>' for x in xs)
    facts = [("State", badge(p["state"])), ("Version", f'{esc(p["version"])} <span class="quiet">({day(p["date"])})</span>'), ("For", ", ".join(esc(DATA[x]) for x in p["data"]))]
    facts += [("Comes after", link(after))] if after else []
    facts += [("Can be followed by", link(then))] if then else []
    facts += [("Code", where(p)), ("In Snakekeeper", "Yes" if p["has"]["register"] == "yes" else "Not yet")]
    more = "".join(f"<li><strong>{md(k)}:</strong> {md(v)}</li>" for k, v in (p.get("highlights") or {}).items())
    out = "".join(f'<li><a href="#{m["name"]}"><code>{esc(m["name"])}</code></a><p>{md(r["is"])}</p><code class="path">{breakable(r["path"])}</code></li>' for m, r in first)
    columns = " ".join(f"<code>{esc(x)}</code>" for x in p["samples"])
    return f"""
<header class="wrap page-head bite">
  <p class="crumb"><a href="/pipelines/">Pipelines</a></p>
  <h1>{esc(p["repo"])}</h1>
  <p class="lead">{md(p["question"])}</p>
</header>
<div class="wrap split">
  <div class="prose"><p>{md(p["summary"])}</p>{paragraphs(p.get("about"))}{f"<ul>{more}</ul>" if more else ""}</div>
  <dl class="facts">{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)}</dl>
</div>
<section class="wrap halves bite"><div class="prose"><h2>What goes in</h2>{bullets(p["input"])}
{f"<p>You also need:</p>{bullets(p['needs'])}" if p.get("needs") else ""}
<p class="quiet">Columns of the sample sheet: {columns}</p></div>
<div><h2>What to look at first</h2><ul class="firsts">{out}</ul></div></section>
<section class="wrap bite"><h2>Modules</h2>
<p class="measure">Each square is a tool. A module runs on its own, and brings the earlier ones along that it needs. Open one to see its tools, results and commands.</p>
{strip(p)}
<p class="mod-all" hidden><button type="button">Open all</button></p>
<div class="mods">{"".join(module_details(p, m) for m in p["modules"])}</div></section>
{chart}
<section class="wrap halves bite"><div class="prose"><h2>How well is it tested?</h2><p>{badge(p["state"])}</p>{paragraphs(p["status"]["tested"])}</div>
<div class="prose">{f"<h2>What it isn't for</h2>{bullets(p['not_for'])}" if p.get("not_for") else ""}</div></section>
<section class="wrap halves bite"><div class="prose"><h2>Get it</h2>{get_it(p)}</div>
<div class="prose">{f"<h2>Where it comes from</h2>{paragraphs(p['origin'])}" if p.get("origin") else ""}</div></section>
"""


# ---- parts of pages that come from data/ ----------------------------------------------------------------------------

def roadmap(d, only=None):
    out = []
    for col in d["column"]:
        items = []
        for it in col["item"]:
            items.append(f'<li class="{it["part"]}" data-part="{it["part"]}"><span class="part-tag">{PARTS[it["part"]]}</span><h3>{it["title"]}</h3><p>{it["text"]}</p></li>')
        if only is None or col["id"] in only:
            out.append(f'<section class="road road-{col["id"]}" aria-labelledby="road-{col["id"]}"><h2 id="road-{col["id"]}">{esc(col["title"])}</h2><p class="quiet">{col["note"]}</p><ul>{"".join(items)}</ul></section>')
    return "".join(out)


def roadmap_short(d, col, n):
    c = next(x for x in d["column"] if x["id"] == col)
    return "<ul>" + "".join(f'<li class="{i["part"]}"><span class="part-tag">{PARTS[i["part"]]}</span> {i["title"]}</li>' for i in c["item"][:n]) + "</ul>"


def milestones(d):
    return '<ol class="miles">' + "".join(f'<li class="{m["part"]}"><time>{esc(m["date"])}</time><div><strong>{m["title"]}</strong> {m["text"]}</div></li>' for m in d["milestone"]) + "</ol>"


def news(d, n=None):
    return "".join(f'<article class="post" id="{esc(x["id"])}"><time>{esc(x["date"])}</time><div><h2>{esc(x["title"])}</h2>{x["text"]}</div></article>' for x in d["post"][:n])


def deck_cards(decks):
    out = []
    for k in decks:
        m = k["meta"]
        out.append(f'<li class="{m["part"]}"><a class="thumb" href="/slides/{k["id"]}/"><img src="/img/deck-{k["id"]}.png" alt="" loading="lazy" width="640" height="360"></a>'
                   f'<h3><a href="/slides/{k["id"]}/">{esc(m["title"])}</a></h3><p>{m["about"]}</p>'
                   f'<p class="links">{k["count"]} slides, {esc(m["minutes"])} minutes. <a href="/slides/{k["id"]}/">Open</a> <a href="/slides/snakepit-{k["id"]}.pdf">PDF</a></p></li>')
    return f'<ul class="decks">{"".join(out)}</ul>'


def snake():
    """The snake of the front page: one square per job, one row per module of MetaG. js/site.js moves it."""
    names = ["reads", "reference", "preprocess", "read_annotate", "assemble", "quantify", "mag_annotate", "contig_annotate"]
    cols, size, step = 17, 20, 25
    cells, labels = [], []
    for r, name in enumerate(names):
        y, right = r * 2 * step, r % 2 == 0
        for c in (range(cols) if right else range(cols - 1, -1, -1)):
            cells.append((c * step, y))
        if r < len(names) - 1:
            cells.append(((cols - 1 if right else 0) * step, y + step))
        labels.append(f'<text x="{0 if right else (cols - 1) * step + size}" y="{y + step + 14}" text-anchor="{"start" if right else "end"}">{name}</text>')
    head = 92  # without JavaScript, or without movement
    def state(i):
        return "done" if i < head - 5 else "run" if i <= head else "queue" if i <= head + 4 else "todo"
    body = "".join(f'<rect class="{state(i)}" x="{x}" y="{y}" width="{size}" height="{size}" rx="4"/>' for i, (x, y) in enumerate(cells))
    w, h = (cols - 1) * step + size, (len(names) * 2 - 1) * step + size
    return (f'<figure class="snake"><svg id="snake" viewBox="-1 -1 {w + 2} {h + 2}" role="img" aria-label="A snake made of squares, one for each job of a pipeline. It winds through the modules '
            f'{", ".join(names)}. Finished jobs are green, running ones blue.">{body}{"".join(labels)}</svg>'
            '<figcaption><span class="key done">done</span><span class="key run">running</span><span class="key queue">queued</span><span class="key fail">failed, gets more memory</span>'
            '<button type="button" id="snake-pause" hidden>Pause</button></figcaption></figure>')


# ---- building -------------------------------------------------------------------------------------------------------

def relative(text, depth):
    """Absolute links in the sources become relative ones, so that the site works in any folder and from the disk."""
    up = "../" * depth
    return re.sub(r'(\s(?:href|src|data-src)=")/(?!/)([^"]*)"', lambda m: f'{m[1]}{(up + m[2]) or "./"}"', text)


def wrap(base, body, meta, path):
    depth = path.count("/")
    here = ' aria-current="page"'
    nav = "".join(f'<a href="/{href}"{here if path.startswith(href) else ""}>{label}</a>' for href, label in NAV)
    title = meta["title"] if path == "" else f'{meta["title"]} · Snakepit'
    page = (base.replace("{{title}}", esc(title)).replace("{{description}}", esc(meta["description"])).replace("{{nav}}", nav).replace("{{mark}}", MARK)
            .replace("{{url}}", SITE + path).replace("{{body}}", body))
    left = re.findall(r"\{\{[^}]*\}\}", page)
    if left:
        raise SystemExit(f"/{path}: nobody fills in {', '.join(sorted(set(left)))}")
    return relative(page, depth)


def write(out, path, text):
    target = out / path / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def load_decks():
    decks = []
    for f in sorted((ROOT / "decks").glob("*.html")):
        meta, body = front_matter(read(f))
        decks.append({"id": f.stem.split("-", 1)[1], "meta": meta, "body": body, "count": len(re.findall(r'<section class="slide', body))})
    return decks


def render(out):
    """The whole site into the empty folder `out`."""
    pipes, road, posts, decks = load_pipelines(), data("roadmap"), data("news"), load_decks()
    shutil.copytree(ROOT / "static", out, dirs_exist_ok=True)
    (out / ".nojekyll").touch()
    tools, tool_count = tool_index(pipes)
    fill = {"pipelines": pipelines_table(pipes), "older": older(pipes), "catalogue": catalogue(pipes), "finder": finder(pipes), "start-with": start_with(pipes), "tool-index": tools, "tool-count": str(tool_count),
            "pipeline-count": str(len(pipes["pipeline"]) + len(pipes["older"])), "matrix": standard_matrix(pipes), "roadmap": roadmap(road), "milestones": milestones(road),
            "road-now": roadmap_short(road, "now", 4), "road-next": roadmap_short(road, "next", 4), "news": news(posts), "decks": deck_cards(decks), "snake": snake(),
            **{f"v-{k}": esc(v) for k, v in pipes["versions"].items()}}

    def filled(text):
        return re.sub(r"\{\{([a-z-]+)\}\}", lambda m: fill.get(m[1], m[0]), text)

    base, paths = read(ROOT / "theme" / "base.html"), []
    for f in sorted((ROOT / "pages").glob("*.html")):
        meta, body = front_matter(read(f))
        path = "" if f.stem == "index" else f.stem.replace("_", "/") + "/"  # pipelines_tools.html is pipelines/tools/
        if f.stem == "404":
            (out / "404.html").write_text(wrap(base, filled(body), meta, "").replace('href="./', 'href="/').replace('="css/', '="/css/').replace('="js/', '="/js/'), encoding="utf-8")
            continue
        write(out, path, wrap(base, filled(body), meta, path))
        paths.append(path)
    for p in pipes["pipeline"]:
        path = f'pipelines/{p["id"]}/'
        write(out, path, wrap(base, pipeline_page(p, pipes), {"title": p["repo"], "description": p["summary"]}, path))
        paths.append(path)
    shell = read(ROOT / "theme" / "deck.html")
    for k in decks:
        path = f'slides/{k["id"]}/'
        text = shell
        for key, value in {"title": esc(k["meta"]["title"]), "description": esc(re.sub("<[^>]+>", "", k["meta"]["about"])), "id": k["id"], "part": k["meta"]["part"], "site": SITE + path,
                           "slides": filled(k["body"]).replace("{{mark}}", MARK), "mark": MARK}.items():
            text = text.replace("{{" + key + "}}", value)
        write(out, path, relative(text, 2))
        paths.append(path)
    for old, new in OLD.items():
        up = "../" * (old.count("/") + 1)
        write(out, old, f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Moved</title><link rel="canonical" href="{SITE}{new}">'
                   f'<meta http-equiv="refresh" content="0; url={up}{new}"><p>This page has moved: <a href="{up}{new}">{SITE}{new}</a></p></html>\n')
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{SITE}{p}</loc></url>\n" for p in paths) + "</urlset>\n", encoding="utf-8")
    return paths


def build():
    """Into a folder of its own first, so that a mistake in a source leaves the old site as it is."""
    with tempfile.TemporaryDirectory(prefix=".build-", dir=ROOT) as tmp:
        new = Path(tmp) / "docs"
        paths = render(new)
        OUT.mkdir(exist_ok=True)
        for x in [*OUT.iterdir()]:  # what other programs put there stays: the PDFs of the slides, CNAME
            if x.is_dir() and x.name != "slides":
                shutil.rmtree(x)
        shutil.copytree(new, OUT, dirs_exist_ok=True)
        return paths, check()


def check():
    """Links and pictures that lead nowhere."""
    bad = []
    for f in OUT.rglob("*.html"):
        text = read(f)
        for link in re.findall(r'\s(?:href|src)="([^"]+)"', text):
            if re.match(r"(https?:|mailto:|data:|#)", link):
                continue
            path, _, anchor = link.partition("#")
            target = (OUT / path.lstrip("/") if link.startswith("/") else f.parent / path.split("?")[0]).resolve()
            target = target / "index.html" if target.is_dir() else target
            if not target.exists():
                bad.append(f"{f.relative_to(OUT)}: {link}")
            elif anchor and f'id="{anchor}"' not in read(target):
                bad.append(f"{f.relative_to(OUT)}: no part #{anchor} in {link}")
    return bad


def newest():
    """When a source was changed for the last time."""
    folders = ("pages", "decks", "data", "theme", "static")
    return max(f.stat().st_mtime for f in [Path(__file__), *(x for folder in folders for x in [ROOT / folder, *(ROOT / folder).rglob("*")])])


class Handler(http.server.SimpleHTTPRequestHandler):
    built, building = 0, threading.Lock()

    def do_GET(self):
        if self.path.split("?")[0].endswith("/"):
            with Handler.building:
                if newest() > Handler.built:
                    Handler.built = newest()
                    subprocess.run([sys.executable, __file__], stdout=subprocess.DEVNULL)  # of its own, so it is always the newest build.py. A mistake in a source shows in the terminal
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *_):
        pass


def server(port):
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(OUT)))


def browser():
    """Chrome, Chromium or Edge. The environment variable CHROME names another one."""
    names = [os.environ.get("CHROME"), "google-chrome", "chromium", "chromium-browser", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
             "/Applications/Chromium.app/Contents/MacOS/Chromium", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    found = next((shutil.which(n) for n in names if n and shutil.which(n)), None)
    if not found:
        raise SystemExit("--slides needs Chrome or Chromium. If it is there, give its path in the environment variable CHROME.")
    return found


def print_slides():
    """The PDF of each presentation goes to docs/slides/, the picture of its first slide to static/img/."""
    chrome, web = browser(), server(0)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    for k in load_decks():
        address = f'http://127.0.0.1:{web.server_port}/slides/{k["id"]}/'
        for target, options, url in ((OUT / "slides" / f'snakepit-{k["id"]}.pdf', ["--no-pdf-header-footer", "--print-to-pdf={}"], address + "?print"),
                                     (ROOT / "static" / "img" / f'deck-{k["id"]}.png', ["--hide-scrollbars", "--window-size=1280,720", "--screenshot={}"], address + "?still")):
            with tempfile.TemporaryDirectory() as profile:
                subprocess.run([chrome, "--headless", "--disable-gpu", f"--user-data-dir={profile}", "--virtual-time-budget=4000", *(o.format(target) for o in options), url],
                               check=True, capture_output=True, timeout=120)
            print(target.relative_to(ROOT), f"{target.stat().st_size // 1024} kB")
    web.shutdown()


def main():
    parser = argparse.ArgumentParser(description="Build the website of Snakepit into docs/.")
    parser.add_argument("--serve", action="store_true", help="show it on this computer, and build again before each page")
    parser.add_argument("--slides", action="store_true", help="make the PDFs and the preview pictures of the slides again")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    paths, bad = build()
    if args.slides:
        print_slides()
        paths, bad = build()
    print(f"{len(paths)} pages in {OUT}")
    for b in bad:
        print("Leads nowhere:", b)
    if args.serve:
        print(f"http://127.0.0.1:{args.port}/  (stop with Ctrl-C)", flush=True)
        try:
            server(args.port).serve_forever()
        except KeyboardInterrupt:
            pass
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
