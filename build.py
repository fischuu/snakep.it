#!/usr/bin/env python3
"""Builds the website of Snakepit from pages/, decks/ and data/ into docs/.

    python3 build.py            build
    python3 build.py --serve    build, and show it on http://127.0.0.1:8090/ (builds again before each page)
    python3 build.py --slides   build, and make the PDFs and the preview pictures of the slides again, with Chrome or Chromium

Needs Python 3.11 or newer and nothing else. See README.md.
"""

import argparse
import datetime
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
from urllib.parse import quote, quote_plus

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs"
SITE = "http://snakep.it/"  # for search engines, and for the links in the PDFs. The only place to change when the site gets https
CONTACT = "daniel.fischer@luke.fi"
GITHUB = "https://github.com/fischuu/"
TITLE, DESCRIPTION = 54, 160  # characters that search engines show; " · Snakepit" comes after a title

NAV = [("snakebite/", "The standard"), ("pipelines/", "Pipelines"), ("snakekeeper/", "Snakekeeper"), ("snakenest/", "Snakenest"),
       ("slides/", "Slides"), ("roadmap/", "Roadmap"), ("about/", "About")]
# Addresses of the old WordPress site, so that links to them still work
OLD = {"overview": "pipelines/", "project-details": "snakebite/", "contact": "about/", "blog": "news/",
       "snakebite-metagenomics": "pipelines/metag/", "snakebite-rnaseq": "pipelines/rnaseq/", "snakebite-mirna": "pipelines/mirna/",
       "snakebite-gbs": "pipelines/gbs/", "2026/01/26/metag-self-provided-assemblies": "news/",
       "2026/01/16/eggnog-7-added-to-the-metag-pipeline": "news/", "2023/03/28/release-version-ready": "news/",
       "2023/02/20/webpage-started": "news/"}
PARTS = {"bite": "Snakebite", "keep": "Snakekeeper", "nest": "Snakenest", "pit": "Snakepit"}
STATES = {"use": "In use", "first": "First runs", "simulated": "Tested on simulated data", "dev": "In development", "moving": "Moving to the standard", "retired": "Retired"}
# The words of docs/pipeline.yaml, and how the website says them. The order here is the one on the website
STATE_KEYS = {"in use": "use", "first runs": "first", "simulated data": "simulated", "in development": "dev", "moving": "moving", "retired": "retired"}
DATA = {"shotgun metagenome": "Shotgun metagenomes", "metatranscriptome": "Metatranscriptomes", "amplicon": "Amplicons", "whole genome": "Whole genomes", "GBS": "GBS", "RNA-seq": "RNA-seq",
        "small RNA": "Small RNA", "long reads": "Long reads", "ChIP-seq": "ChIP-seq", "ATAC-seq": "ATAC-seq"}
TOPICS = {"data quality": "Are the data good?", "identity": "Are the samples who they should be?", "community": "Who is in there?", "function": "What can they do?", "genomes": "Which genomes are in there?",
          "variants": "Which variants are there?", "expression": "Which genes are active?",
          "modifications": "Which bases are modified?", "regulation": "Where do proteins bind, and is the chromatin open?"}
PARTS_OF_STANDARD = {"layout": "Shared layout", "containers": "Tools in containers", "escalation": "Retries with more memory", "reports": "Report for each module", "checksums": "Checksums of results", "tests": "A test for each function",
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


def listed(items):
    """A, B and C"""
    items = list(items)
    return " and ".join(x for x in (", ".join(items[:-1]), items[-1]) if x) if items else ""


def number(n):
    return dict(enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)).get(n, str(n))


def short(text, n):
    """Not longer than n characters, and no word cut in two."""
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def first_half(question):
    """Who lives in this sample? For titles and slides, where there is no room for ", and what can they do?"."""
    return question.split(",")[0] + "?" if question.count(",") == 1 else question


def write_to(subject):
    return f"mailto:{CONTACT}?subject={quote(subject)}"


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
    every = [t for p in d["pipeline"] for m in p["modules"] for t in m["tools"]]
    known = data("references")["tools"] | {t["key"]: t["reference"] for t in every if t.get("reference")}
    for t in every:  # one that doesn't name a paper takes it from another pipeline, or from data/references.toml
        t["reference"] = t.get("reference") or known.get(t["key"])
    order = list(STATES)
    d["pipeline"].sort(key=lambda p: order.index(p["state"]))
    tools = json.loads(read(collected / "tools.json"))
    d["versions"] = {p["id"]: p["version"] for p in d["pipeline"]} | {k: v["version"] for k, v in tools.items()}
    d["newest"] = max(x["date"] for x in [*d["pipeline"], *tools.values()] if x["date"])
    return d


def badge(state):
    return f'<span class="state state-{state}">{esc(STATES[state])}</span>'


# The names that the main branch of a repository has: RNAseq's is master
MAIN = ("main", "master")


def on_branch(p):
    """True if the shared format is on a side branch, and the main branch still has the old layout"""
    return p.get("branch", "main") not in MAIN


def where(p):
    """Where the code is, as a link if everybody can open it."""
    if p.get("private"):
        return '<span class="quiet">Not public yet</span>'
    return f'<a href="{GITHUB}{p["repo"]}{"/tree/" + p["branch"] if on_branch(p) else ""}">GitHub</a>'


def state_summary(d):
    """In use: MetaG. First runs: QC. …"""
    return " ".join(f'{esc(label)}: {listed(esc(p["name"]) for p in d["pipeline"] if p["state"] == state)}.' for state, label in STATES.items() if any(p["state"] == state for p in d["pipeline"]))


def branch_note(d):
    names = [esc(p["name"]) for p in d["pipeline"] if on_branch(p)]
    return f'{listed(names)} {"has" if len(names) == 1 else "have"} the format on a branch for now.' if names else ""


def deck_pipelines(d):
    colours = {"use": " solid", "first": "", "simulated": " nest", "dev": " nest", "moving": " keep", "retired": " pit"}
    return "<table><tbody>" + "".join(f'<tr><th>{esc(p["name"])}</th><td>{md(first_half(p["question"]))}</td><td><span class="state{colours[p["state"]]}">{esc(STATES[p["state"]])}</span></td></tr>' for p in d["pipeline"]) + "</tbody></table>"


def deck_where(road, column):
    c = next(x for x in road["column"] if x["id"] == column)
    return '<ul class="list tight">' + "".join(f'<li class="{i["part"]}">{i["title"]}</li>' for i in c["item"][:8]) + "</ul>"


def pipelines_table(d, n=6):
    """The front page: not all, however many there will be."""
    rows = "".join(f'<tr><th scope="row"><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a></th><td>{md(p["question"])}</td><td>{badge(p["state"])}</td></tr>' for p in d["pipeline"][:n])
    return f'<div class="scroll"><table class="pipes"><caption class="sr">The pipelines, the question that each answers, and its state</caption><thead><tr><th>Pipeline</th><th>The question it answers</th><th>State</th></tr></thead><tbody>{rows}</tbody></table></div>'


def start_with(d):
    """Links to the catalogue, one for each kind of data that any pipeline takes."""
    found = {x for p in d["pipeline"] + d["older"] for x in p["data"]}
    return '<ul class="chips">' + "".join(f'<li><a href="/pipelines/?data={quote_plus(k)}">{esc(v)}</a></li>' for k, v in DATA.items() if k in found) + "</ul>"


def count_tools(m):
    n = sum(not t.get("method") for t in m["tools"])
    return f'{n or "no"} tool{"" if n == 1 else "s"}'


def strip(p, link=""):
    """A pipeline as a snake: one group for each module, one square for each tool."""
    groups = []
    for m in p["modules"]:
        names = [esc(t["name"]) for t in m["tools"] if not t.get("method")]
        cells = "".join(f'<i data-tool="{x}" title="{x}"></i>' for x in names) or '<i class="none"></i>'
        said = f'<span class="sr">, {count_tools(m)}{": " + ", ".join(names) if names else ""}</span>'
        groups.append(f'<li{" class=opt" if m["optional"] else ""}><a href="{link}#{m["name"]}" title="{esc(m["question"])}"><span class="cells" aria-hidden="true">{cells}</span><span class="label">{esc(m["name"])}</span>{said}</a></li>')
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
            f'<div class="scroll"><table class="tool-index" id="tools"><caption class="sr">All tools, what they are for, and the pipelines and versions</caption><thead><tr><th>Tool</th><th>What for</th><th>Where, and in which version</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'), len(found)


def standard_matrix(d):
    """Which pipeline has which part of the standard. One row for each pipeline, so it can grow."""
    head = "".join(f'<th scope="col">{x}</th>' for x in PARTS_OF_STANDARD.values())
    cells = {"yes": '<td class="yes"><span aria-hidden="true">●</span><span class="sr">yes</span></td>', "no": '<td class="no"><span aria-hidden="true">–</span><span class="sr">not yet</span></td>'}
    rows = "".join(f'<tr><th scope="row"><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a>{" <small>on a branch</small>" if on_branch(p) else ""}</th>'
                   + "".join(cells.get(p["has"].get(k, "no")) or f'<td class="part">{esc(p["has"][k])}</td>' for k in PARTS_OF_STANDARD) + "</tr>" for p in d["pipeline"])
    return f'<div class="scroll"><table class="matrix"><caption class="sr">The parts of the standard that each pipeline has</caption><thead><tr><th scope="col"><span class="sr">Pipeline</span></th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def get_it(p):
    """From nothing to the first report. /start/ has the same steps, with more words."""
    if p.get("private"):
        return f'<p>The repository isn\'t public yet. <a href="{write_to("Access to " + p["repo"])}">Write to us</a> if you\'d like to try it early.</p>'
    branch, link, run, first = p["branch"], GITHUB + p["repo"], esc(p["run"]), p["modules"][0]
    guides = {re.sub(r"^\d+-|\.md$", "", f).replace("-", " "): f"{link}/blob/{branch}/docs/{f}" for f in p["docs"]}
    more = guides | {n: u if u.startswith("http") else f"{link}/blob/{branch}/{u}" for n, u in (p.get("links") or {}).items()}
    help = f'The <a href="{guides["Setup"]}">setup guide</a> goes through all of them.' if "Setup" in guides else f'The <a href="{link}/tree/{branch}#readme">README</a> says more.'
    old = "" if not on_branch(p) else "<p>The shared format is on a branch of its own for now. The default branch still has the old layout.</p>"
    report = f'<li><h3>Read the report, and go on</h3><p>It is <code>Rreports/{esc(first["name"])}.pdf</code>. If all looks well, run the next module.</p></li>' if first["report"] else ""
    return f'''{old}<ol class="steps">
<li><h3>Get the pipeline</h3><pre><code>git clone {f"-b {branch} " if on_branch(p) else ""}\\
  {link}</code></pre></li>
<li><h3>Make a project</h3><pre><code>mkdir my_project; cd my_project
P=../{esc(p["repo"])}
cp -r $P/config .
cp $P/{run} .</code></pre></li>
<li><h3>Fill in config/</h3><p>The samples, the genomes and databases, the folder of the pipeline, and the paths at the top of the run script. {help}</p></li>
<li><h3>Look first, then run</h3><pre><code>bash {run} {esc(first["name"])} -np
bash {run} {esc(first["name"])}</code></pre></li>
{report}</ol>''' + (f'<p>Guides: {", ".join(f"""<a href="{esc(u)}">{esc(n)}</a>""" for n, u in more.items())}.</p>' if more else "")


def whats_new(p):
    """From the CHANGELOG. collect.py leaves it empty for private repositories."""
    if not p.get("changes"):
        return ""
    items = "".join(f'<li><strong>{esc(x["version"])}:</strong> {md(x["text"])}</li>' for x in p["changes"])
    return f'<h2>What is new</h2><ul class="new">{items}</ul><p><a href="{GITHUB}{p["repo"]}/blob/{p["branch"]}/CHANGELOG">All changes</a></p>'


def how_to_cite(p):
    what = f'{esc(p["repo"])}, version {esc(p["version"])} ({day(p["date"])})'
    text = f"<p>{what}. Not public yet, so please ask us before you cite it.</p>" if p.get("private") else f'<p class="cite">{what}. <a href="{GITHUB}{p["repo"]}">{GITHUB}{p["repo"]}</a></p><p>Name the version that you used. The logs show it.</p>'
    return f'<h2>How to cite it</h2>{text}<p>Please cite the tools inside too. The <a href="/pipelines/tools/">list of tools</a> leads to their papers.</p>'


def for_machines(p):
    """The facts of a page once more, in the form that search engines read."""
    about = {"@context": "https://schema.org", "@type": "SoftwareSourceCode", "name": p["repo"], "description": p["summary"], "version": p["version"], "dateModified": p["date"], "programmingLanguage": "Snakemake",
             "url": f'{SITE}pipelines/{p["id"]}/', "publisher": {"@type": "Organization", "name": "Natural Resources Institute Finland (Luke)"}}
    if not p.get("private"):
        about["codeRepository"] = GITHUB + p["repo"]
    return '<script type="application/ld+json">' + json.dumps(about, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def result(r):
    return f'<li{" class=first" if r.get("first") else ""}><code>{breakable(r["path"])}</code> <span>{md(r["is"])}</span></li>'


def example_report(p, m):
    """A link to static/examples/<id>/<module>.pdf, if there is one"""
    file = f'examples/{p["id"]}/{m["name"]}.pdf'
    return f' <a href="/{file}">Example (PDF)</a>' if (ROOT / "static" / file).exists() else ""


def module_details(p, m):
    tools = "".join(f'<tr><th scope="row">{f"""<a href="{esc(t["reference"])}">{esc(t["name"])}</a>""" if t.get("reference") else esc(t["name"])}</th><td class="num">{esc(t["version"]) or "<span class=quiet>not given</span>"}</td><td>{md(t["purpose"])}</td></tr>' for t in m["tools"])
    single = "".join(f"<code>{esc(t)}</code> " for t in m["targets"])
    return f'''<details class="mod" id="{m["name"]}"><summary><h3><code>{esc(m["name"])}</code></h3><span class="mq">{md(m["question"])}</span><span class="mc">{"Optional, " if m["optional"] else ""}{count_tools(m)}</span></summary>
<div class="mod-body"><div>
<p>{md(m["does"])}</p>
{f'<h4>Results</h4><ul class="results">{"".join(map(result, m["results"]))}</ul>' if m["results"] else ""}
<h4>Run it</h4><pre><code>bash {esc(p["run"])} {esc(m["name"])}</code></pre>
{f'<p class="single">Or one part of it: {single}</p>' if single else ""}
{f'<p class="quiet">The report is <code>Rreports/{esc(m["name"])}.pdf</code>{example_report(p, m)}</p>' if m["report"] else ""}
</div>
{f'<div class="scroll"><table><caption class="sr">Tools of the module {esc(m["name"])}</caption><thead><tr><th>Tool</th><th>Version</th><th>What for</th></tr></thead><tbody>{tools}</tbody></table></div>' if tools else ""}
</div></details>'''


def pipeline_page(p, d):
    first = [(m, r) for m in p["modules"] for r in m["results"] if r.get("first")]
    chart = ""
    if p.get("flowchart"):
        chart = (f'<section class="wrap"><h2>The whole flow</h2><figure class="chart"><a href="/img/{p["flowchart"]}"><img src="/img/{p["flowchart"]}" alt="Flow diagram of {esc(p["name"])}" loading="lazy"></a>'
                 f'<figcaption>{md(p["chart"].rstrip("."))}. Open the picture to see it in full size.</figcaption></figure></section>')
    after = [x for x in d["pipeline"] if x["repo"] in (p.get("after") or [])]
    then = [x for x in d["pipeline"] if p["repo"] in (x.get("after") or [])]
    link = lambda xs: ", ".join(f'<a href="/pipelines/{x["id"]}/">{esc(x["name"])}</a>' for x in xs)
    facts = [("State", badge(p["state"])), ("Version", f'{esc(p["version"])} <span class="quiet">({day(p["date"])})</span>'), ("For", ", ".join(esc(DATA[x]) for x in p["data"]))]
    facts += [("Comes after", link(after))] if after else []
    facts += [("Can be followed by", link(then))] if then else []
    facts += [("Code", where(p)), ("Licence", esc(p["licence"]) if p.get("licence") else 'Not decided yet, <a href="/about/#licences">please ask</a>'), ("In Snakekeeper", "Yes" if p["has"]["register"] == "yes" else "Not yet")]
    more = "".join(f"<li><strong>{md(k)}:</strong> {md(v)}</li>" for k, v in (p.get("highlights") or {}).items())
    out = "".join(f'<li><a href="#{m["name"]}"><code>{esc(m["name"])}</code></a><p>{md(r["is"])}</p><code class="path">{breakable(r["path"])}</code></li>' for m, r in first)
    columns = " ".join(f"<code>{esc(x)}</code>" for x in p["samples"])
    return f"""
<header class="wrap page-head bite">
  <p class="crumb"><a href="/pipelines/">Pipelines</a></p>
  <h1>{esc(p["name"])}</h1>
  <p class="lead">{md(p["question"])}</p>
  <p class="repo"><code>{esc(p["repo"])}</code></p>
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
<section class="wrap halves bite"><div class="prose"><h2>{"Get it" if p.get("private") else "Get it, and run it"}</h2>{get_it(p)}</div>
<div class="prose">{whats_new(p)}{how_to_cite(p)}{f"<h2>Where it comes from</h2>{paragraphs(p['origin'])}" if p.get("origin") else ""}</div></section>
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


def news(d):
    return "".join(f'<article class="post" id="{esc(x["id"])}"><time>{esc(x["date"])}</time><div><h2><a href="#{esc(x["id"])}">{esc(x["title"])}</a></h2>{x["text"]}</div></article>' for x in d["post"])


def feed(d):
    """The news for feed readers, in the Atom format."""
    def iso(x):
        try:
            return datetime.datetime.strptime(x["date"], "%d %B %Y").strftime("%Y-%m-%dT00:00:00Z")
        except ValueError:
            raise SystemExit(f'data/news.toml: the date of "{x["id"]}" has to look like 19 December 2026')
    entries = "".join(f'<entry><id>tag:snakep.it,2026:news/{esc(x["id"])}</id><title>{esc(x["title"])}</title><link href="{SITE}news/#{esc(x["id"])}"/><updated>{iso(x)}</updated>'
                      f'<content type="html">{esc(re.sub(r"""(href|src)="/""", rf"""\1="{SITE}""", x["text"]))}</content></entry>\n' for x in d["post"])
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom"><id>tag:snakep.it,2026:news</id><title>Snakepit news</title><author><name>Snakepit</name></author>'
            f'<link href="{SITE}news/"/><link rel="self" href="{SITE}news/feed.xml"/><updated>{max(map(iso, d["post"]))}</updated>\n{entries}</feed>\n')


def deck_cards(decks):
    out = []
    for k in decks:
        m = k["meta"]
        out.append(f'<li class="{m["part"]}"><a class="thumb" href="/slides/{k["id"]}/"><img src="/img/deck-{k["id"]}.png" alt="" loading="lazy" width="640" height="360"></a>'
                   f'<h3><a href="/slides/{k["id"]}/">{esc(m["title"])}</a></h3><p>{m["about"]}</p>'
                   f'<p class="links">{k["count"]} slides, {esc(m["minutes"])} minutes. <a href="/slides/{k["id"]}/">Open</a> <a href="/slides/snakepit-{k["id"]}.pdf">PDF</a> <a href="/slides/snakepit-{k["id"]}-notes.pdf">PDF with notes</a></p></li>')
    return f'<ul class="decks">{"".join(out)}</ul>'


def deck_here(k):
    """A presentation within a page: its first slide, and after a click the slides themselves. js/site.js does that, so nobody loads them without wanting them."""
    at, title = f'/slides/{k["id"]}/', esc(k["meta"]["title"])
    return f'''<section class="wrap {k["meta"]["part"]} deck-here">
<div class="prose"><h2>The same as slides</h2><p>{k["count"]} slides to click through, or to show to your group. They have notes for the speaker.</p>
<p class="under"><a href="{at}">Open them in a window of their own</a><a href="/slides/snakepit-{k["id"]}.pdf">PDF</a></p></div>
<a class="poster" href="{at}" data-src="{at}index.html?embed" data-title="Slides: {title}"><img src="/img/deck-{k["id"]}.png" alt="The first slide: {title}" loading="lazy"><span class="play">Show the slides</span></a>
</section>'''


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


def picture_size(path):
    """Width and height in pixels, for PNG, WebP and SVG."""
    b = path.read_bytes()
    if path.suffix == ".png":
        return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")
    if path.suffix == ".webp":
        if b[12:16] == b"VP8X":
            return int.from_bytes(b[24:27], "little") + 1, int.from_bytes(b[27:30], "little") + 1
        if b[12:16] == b"VP8L":
            n = int.from_bytes(b[21:25], "little")
            return (n & 0x3FFF) + 1, (n >> 14 & 0x3FFF) + 1
        return int.from_bytes(b[26:28], "little") & 0x3FFF, int.from_bytes(b[28:30], "little") & 0x3FFF
    box = re.search(rb'viewBox="[-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)"', b)
    return round(float(box[1])), round(float(box[2]))


def sized(text):
    """Every picture gets its width and height, so that the text stays where it is when the picture arrives."""
    def add(m):
        if "width=" in m[0]:
            return m[0]
        w, h = picture_size(ROOT / "static" / m[1])
        return f'{m[0][:-1]} width="{w}" height="{h}">'
    return re.sub(r'<img [^>]*?src="/(img/[^"]+)"[^>]*>', add, text)


def wrap(base, body, meta, path, head=""):
    depth = path.count("/")
    here = ' aria-current="page"'
    nav = "".join(f'<a href="/{href}"{here if path.startswith(href) else ""}>{label}</a>' for href, label in NAV)
    title = meta["title"] if path == "" else f'{meta["title"]} · Snakepit'
    page = (base.replace("{{title}}", esc(title)).replace("{{description}}", esc(meta["description"])).replace("{{nav}}", nav).replace("{{mark}}", MARK)
            .replace("{{url}}", SITE + path).replace("{{site}}", SITE).replace("{{head}}", head).replace("{{body}}", sized(body)))
    left = re.findall(r"\{\{[^}]*\}\}", page)
    if left:
        raise SystemExit(f"/{path}: nobody fills in {', '.join(sorted(set(left)))}")
    return relative(page, depth)


def write(out, path, text):
    target = out / path / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def last_changes():
    """{source: day of its last change}, for pages and slides. From Git, and today for what isn't committed yet."""
    def git(*command):
        return subprocess.run(["git", *command, "--", "pages", "decks"], cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    found, date = {}, None
    for line in git("log", "--format=:%cs", "--name-only"):
        if line.startswith(":"):
            date = line[1:]
        elif line:
            found.setdefault(line, date)
    return found | {line[3:]: str(datetime.date.today()) for line in git("status", "--porcelain")}


def load_decks():
    decks = []
    for f in sorted((ROOT / "decks").glob("*.html")):
        meta, body = front_matter(read(f))
        decks.append({"id": f.stem.split("-", 1)[1], "meta": meta, "body": body, "file": f.name, "count": len(re.findall(r'<section class="slide', body))})
    return decks


def render(out):
    """The whole site into the empty folder `out`."""
    pipes, road, posts, decks, changed = load_pipelines(), data("roadmap"), data("news"), load_decks(), last_changes()
    shutil.copytree(ROOT / "static", out, dirs_exist_ok=True)
    (out / ".nojekyll").touch()
    tools, tool_count = tool_index(pipes)
    everybody = [p for p in pipes["pipeline"] + pipes["tool"]]
    fill = {"pipelines": pipelines_table(pipes), "older": older(pipes), "catalogue": catalogue(pipes), "finder": finder(pipes), "start-with": start_with(pipes), "tool-index": tools, "tool-count": str(tool_count),
            "pipeline-count": str(len(pipes["pipeline"]) + len(pipes["older"])), "matrix": standard_matrix(pipes), "roadmap": roadmap(road), "milestones": milestones(road),
            "road-now": roadmap_short(road, "now", 4), "road-next": roadmap_short(road, "next", 4), "roadmap-date": day(str(road["updated"])), "news": news(posts), "decks": deck_cards(decks), "snake": snake(),
            "contact": CONTACT, "ask-keeper": write_to("Access to Snakekeeper"), "ask-nest": write_to("Access to Snakenest"), "ask": write_to("Access to the private repositories of Snakepit"),
            "collected": day(pipes["newest"]), "state-summary": state_summary(pipes), "branch-note": branch_note(pipes), "format-count": number(len(pipes["pipeline"])), "format-names": ", ".join(esc(p["name"]) for p in pipes["pipeline"]),
            "open-names": listed(esc(p.get("name") or p["repo"]) for p in everybody if not p.get("private")), "private-names": listed(esc(p.get("name") or p["repo"]) for p in everybody if p.get("private")),
            "deck-pipelines": deck_pipelines(pipes), "deck-there": deck_where(road, "there"), "deck-now": deck_where(road, "now"), **{f'deck-{k["id"]}': deck_here(k) for k in decks},
            **{f"v-{k}": esc(v) for k, v in pipes["versions"].items()}}

    def filled(text):
        return re.sub(r"\{\{([a-z-]+)\}\}", lambda m: fill.get(m[1], m[0]), text)

    base, pages = read(ROOT / "theme" / "base.html"), {}  # {address: day of the last change}
    for f in sorted((ROOT / "pages").glob("*.html")):
        meta, body = front_matter(read(f))
        path = "" if f.stem == "index" else f.stem.replace("_", "/") + "/"  # pipelines_tools.html is pipelines/tools/
        if f.stem == "404":
            (out / "404.html").write_text(wrap(base, filled(body), meta, "").replace('href="./', 'href="/').replace('="css/', '="/css/').replace('="js/', '="/js/'), encoding="utf-8")
            continue
        write(out, path, wrap(base, filled(body), meta, path))
        pages[path] = changed.get(f"pages/{f.name}")
    for p in pipes["pipeline"]:
        path, title = f'pipelines/{p["id"]}/', f'{p["name"]}: {p["question"]}'
        if len(title) > TITLE:
            title = f'{p["name"]}: {first_half(p["question"])}'
        write(out, path, wrap(base, pipeline_page(p, pipes), {"title": title if len(title) <= TITLE else p["repo"], "description": short(p["summary"], DESCRIPTION)}, path, for_machines(p)))
        pages[path] = p["date"]
    shell = read(ROOT / "theme" / "deck.html")
    for k in decks:
        path = f'slides/{k["id"]}/'
        text = shell
        for key, value in {"title": esc(k["meta"]["title"]), "description": esc(re.sub("<[^>]+>", "", k["meta"]["about"])), "id": k["id"], "part": k["meta"]["part"], "site": SITE, "url": SITE + path,
                           "slides": sized(filled(k["body"])).replace("{{mark}}", MARK), "mark": MARK}.items():
            text = text.replace("{{" + key + "}}", value)
        left = re.findall(r"\{\{[^}]*\}\}", text)
        if left:
            raise SystemExit(f"/{path}: nobody fills in {', '.join(sorted(set(left)))}")
        write(out, path, relative(text, 2))
        pages[path] = changed.get(f'decks/{k["file"]}')
    for old, new in OLD.items():
        up = "../" * (old.count("/") + 1)
        write(out, old, f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Moved</title><meta name="robots" content="noindex"><link rel="canonical" href="{SITE}{new}">'
                   f'<meta http-equiv="refresh" content="0; url={up}{new}"><p>This page has moved: <a href="{up}{new}">{SITE}{new}</a></p></html>\n')
    (out / "news" / "feed.xml").write_text(feed(posts), encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}sitemap.xml\n", encoding="utf-8")
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f'<url><loc>{SITE}{p}</loc>{f"<lastmod>{date}</lastmod>" if date else ""}</url>\n' for p, date in pages.items()) + "</urlset>\n", encoding="utf-8")
    return pages


def build():
    """Into a folder of its own first, so that a mistake in a source leaves the old site as it is."""
    with tempfile.TemporaryDirectory(prefix=".build-", dir=ROOT) as tmp:
        new = Path(tmp) / "docs"
        pages = render(new)
        OUT.mkdir(exist_ok=True)
        for x in [*OUT.iterdir()]:  # what other programs put there stays: the PDFs of the slides, CNAME
            if x.is_dir() and x.name != "slides":
                shutil.rmtree(x)
        shutil.copytree(new, OUT, dirs_exist_ok=True)
        return pages, *check()


OUTDATED = re.compile(r"days old|(?:days|weeks|months|years) ago|last (?:week|month|year)|this (?:week|month)|recently|as of (?:January|February|March|April|May|June|July|August|September|October|November|December)", re.I)


def check():
    """What leads nowhere, and what is worth a look: pictures without a text or a size, names that are there twice, titles that are too long, and words that get wrong by themselves."""
    bad, look = [], []
    for f in sorted([*(ROOT / "pages").glob("*.html"), *(ROOT / "decks").glob("*.html")]):
        look += [f'{f.relative_to(ROOT)}: "{m}" will be wrong some day' for m in OUTDATED.findall(read(f))]
    for f in sorted(OUT.rglob("*.html")):
        text, name = read(f), f.relative_to(OUT)
        if 'http-equiv="refresh"' not in text:
            title, about = (html.unescape(m[1]) if m else "" for m in (re.search(r"<title>(.*?)</title>", text), re.search(r'<meta name="description" content="(.*?)">', text)))
            look += [f"{name}: the {what} has {len(x)} characters, more than {n}" for what, x, n in (("title", title, TITLE + 11), ("description", about, DESCRIPTION)) if len(x) > n]
            look += [f"{name}: a picture without {what}" for img in re.findall(r"<img [^>]*>", text) for what in ("alt", "width") if f" {what}=" not in img]
            ids = re.findall(r'\sid="([^"]+)"', text)
            look += [f"{name}: the id {x} is there twice" for x in sorted({x for x in ids if ids.count(x) > 1})]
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
    return bad, look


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
    """The PDFs of each presentation, without and with notes, go to docs/slides/, the picture of its first slide to static/img/."""
    chrome, web = browser(), server(0)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    for k in load_decks():
        address = f'http://127.0.0.1:{web.server_port}/slides/{k["id"]}/'
        for target, options, url in ((OUT / "slides" / f'snakepit-{k["id"]}.pdf', ["--no-pdf-header-footer", "--print-to-pdf={}"], address + "?print"),
                                     (OUT / "slides" / f'snakepit-{k["id"]}-notes.pdf', ["--no-pdf-header-footer", "--print-to-pdf={}"], address + "?print&notes"),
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
    pages, bad, look = build()
    if args.slides:
        print_slides()
        pages, bad, look = build()
    print(f"{len(pages)} pages in {OUT}")
    for b in bad:
        print("Leads nowhere:", b)
    for x in look:
        print("Worth a look:", x)
    if args.serve:
        print(f"http://127.0.0.1:{args.port}/  (stop with Ctrl-C)", flush=True)
        try:
            server(args.port).serve_forever()
        except KeyboardInterrupt:
            pass
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
