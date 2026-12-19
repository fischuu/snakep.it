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
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
from pathlib import Path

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
STATES = {"use": "In use", "first": "First runs", "simulated": "Tested on simulated data", "dev": "In development", "moving": "Moving to the standard",
          "older": "Older layout"}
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


# ---- parts of pages that come from data/ ----------------------------------------------------------------------------

def badge(state):
    return f'<span class="state state-{state}">{esc(STATES[state])}</span>'


def where(p):
    """Where the code is, as a link if everybody can open it."""
    if p.get("private"):
        return '<span class="quiet">Not public yet</span>'
    return f'<a href="https://github.com/fischuu/{p["repo"]}">GitHub</a>'


def pipeline_rows(d):
    rows = []
    for p in d["pipeline"]:
        rows.append(f'<tr><th scope="row"><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a></th><td>{p["question"]}</td>'
                    f'<td>{badge(p["state"])}</td><td class="num">{esc(p["version"])}</td><td>{where(p)}</td></tr>')
    return "\n".join(rows)


def pipelines_table(d):
    return ('<div class="scroll"><table class="pipes"><thead><tr><th>Pipeline</th><th>The question it answers</th><th>State</th><th>Version</th><th>Code</th></tr></thead>'
            f"<tbody>{pipeline_rows(d)}</tbody></table></div>")


def older_table(d):
    rows = "".join(f'<tr><th scope="row">{esc(p["name"])}</th><td>{p["what"]}</td><td>{p["plan"]}</td><td>{where(p)}</td></tr>' for p in d["older"])
    return f'<div class="scroll"><table><thead><tr><th>Pipeline</th><th>What it does</th><th>What happens with it</th><th>Code</th></tr></thead><tbody>{rows}</tbody></table></div>'


def standard_matrix(d):
    """Which pipeline has which part of the standard. The truth is in data/pipelines.toml, under `has`."""
    parts = d["standard"]
    head = "".join(f'<th scope="col"><a href="/pipelines/{p["id"]}/">{esc(p["name"])}</a></th>' for p in d["pipeline"])
    rows = []
    for key, label in parts.items():
        cells = []
        for p in d["pipeline"]:
            v = p["has"].get(key, "no")
            cells.append({"yes": '<td class="yes"><span aria-hidden="true">●</span><span class="sr">yes</span></td>',
                          "no": '<td class="no"><span aria-hidden="true">–</span><span class="sr">not yet</span></td>'}.get(v, f'<td class="part">{esc(v)}</td>'))
        rows.append(f'<tr><th scope="row">{label}</th>{"".join(cells)}</tr>')
    return f'<div class="scroll"><table class="matrix"><thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def pipeline_page(p, d):
    modules = "".join(f'<tr><th scope="row"><code>{esc(m[0])}</code></th><td>{m[1]}</td></tr>' for m in p["modules"])
    tools = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(', '.join(v))}</dd></div>" for k, v in p["tools"].items())
    get = p["get"].strip()
    chart = ""
    if p.get("chart"):
        chart = (f'<section class="wrap"><h2>From the input to the reports</h2><figure class="chart"><a href="/img/{p["chart"]}"><img src="/img/{p["chart"]}" '
                 f'alt="Flow diagram of {esc(p["name"])}: {esc(p["chart_alt"])}" loading="lazy"></a><figcaption>{p.get("chart_note", "Open the picture to see it in full size.")}</figcaption></figure></section>')
    facts = [("State", badge(p["state"])), ("Version", f'{esc(p["version"])} <span class="quiet">({esc(p["date"])})</span>'), ("Input", p["input"]), ("Code", where(p)),
             ("In Snakekeeper", "Yes" if p["has"].get("register") == "yes" else "Not yet")]
    return f"""
<header class="wrap page-head bite">
  <p class="crumb"><a href="/pipelines/">Pipelines</a></p>
  <h1>{esc(p["title"])}</h1>
  <p class="lead">{p["lead"]}</p>
</header>
<div class="wrap split">
  <div class="prose">{p["text"]}</div>
  <dl class="facts">{"".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in facts)}</dl>
</div>
<section class="wrap"><h2>Modules</h2>
<p class="measure">Each module runs on its own, and brings the earlier ones along that it needs.</p>
<div class="scroll"><table class="mods"><tbody>{modules}</tbody></table></div></section>
{chart}
<section class="wrap split"><div class="prose"><h2>How well is it tested?</h2>{p["tested"]}</div>
<div class="prose"><h2>Get it</h2>{get}</div></section>
<section class="wrap"><h2>Tools inside</h2><dl class="tools">{tools}</dl>
<p class="measure quiet">All of them run in containers. Please cite the tools that you use; the reports list them.</p></section>
{f'<section class="wrap prose"><h2>Where it comes from</h2>{p["origin"]}</section>' if p.get("origin") else ""}
"""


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


def write(path, text):
    target = OUT / path / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def load_decks():
    decks = []
    for f in sorted((ROOT / "decks").glob("*.html")):
        meta, body = front_matter(read(f))
        decks.append({"id": f.stem.split("-", 1)[1], "meta": meta, "body": body, "count": len(re.findall(r'<section class="slide', body))})
    return decks


def build():
    pipes, road, posts, decks = data("pipelines"), data("roadmap"), data("news"), load_decks()
    if OUT.exists():  # what other programs put there stays: the PDFs of the slides, CNAME
        for x in OUT.iterdir():
            if x.is_dir() and x.name != "slides":
                shutil.rmtree(x)
    OUT.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "static", OUT, dirs_exist_ok=True)
    (OUT / ".nojekyll").touch()
    version = {p["id"]: p["version"] for p in pipes["pipeline"]} | pipes["tools"]
    fill = {"pipelines": pipelines_table(pipes), "older": older_table(pipes), "matrix": standard_matrix(pipes), "roadmap": roadmap(road), "milestones": milestones(road),
            "road-now": roadmap_short(road, "now", 4), "road-next": roadmap_short(road, "next", 4), "news": news(posts), "decks": deck_cards(decks), "snake": snake(),
            **{f"v-{k}": esc(v) for k, v in version.items()}}

    def filled(text):
        return re.sub(r"\{\{([a-z-]+)\}\}", lambda m: fill.get(m[1], m[0]), text)

    base, paths = read(ROOT / "theme" / "base.html"), []
    for f in sorted((ROOT / "pages").glob("*.html")):
        meta, body = front_matter(read(f))
        path = "" if f.stem == "index" else f.stem + "/"
        if f.stem == "404":
            (OUT / "404.html").write_text(wrap(base, filled(body), meta, "").replace('href="./', 'href="/').replace('="css/', '="/css/').replace('="js/', '="/js/'), encoding="utf-8")
            continue
        write(path, wrap(base, filled(body), meta, path))
        paths.append(path)
    for p in pipes["pipeline"]:
        path = f'pipelines/{p["id"]}/'
        write(path, wrap(base, pipeline_page(p, pipes), {"title": p["title"], "description": re.sub("<[^>]+>", "", p["lead"])}, path))
        paths.append(path)
    shell = read(ROOT / "theme" / "deck.html")
    for k in decks:
        path = f'slides/{k["id"]}/'
        text = shell
        for key, value in {"title": esc(k["meta"]["title"]), "description": esc(re.sub("<[^>]+>", "", k["meta"]["about"])), "id": k["id"], "part": k["meta"]["part"], "site": SITE + path,
                           "slides": filled(k["body"]).replace("{{mark}}", MARK), "mark": MARK}.items():
            text = text.replace("{{" + key + "}}", value)
        write(path, relative(text, 2))
        paths.append(path)
    for old, new in OLD.items():
        up = "../" * (old.count("/") + 1)
        write(old, f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Moved</title><link rel="canonical" href="{SITE}{new}">'
                   f'<meta http-equiv="refresh" content="0; url={up}{new}"><p>This page has moved: <a href="{up}{new}">{SITE}{new}</a></p></html>\n')
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{SITE}{p}</loc></url>\n" for p in paths) + "</urlset>\n", encoding="utf-8")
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


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0].endswith("/"):
            try:
                build()
            except (SystemExit, Exception) as e:  # a mistake in a source: show it, and go on
                print("Not built:", e, file=sys.stderr)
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
