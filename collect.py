#!/usr/bin/env python3
"""Reads what the Snakebite pipelines say about themselves, and stores it in data/collected/ for build.py.

    python3 collect.py                   from GitHub, each pipeline from the branch in data/pipelines.toml
    python3 collect.py metag wgs         only these
    python3 collect.py --local ..        from the checkouts in a folder, also what isn't committed there yet

A pipeline describes itself in docs/pipeline.yaml. The rest is read from the files that it has anyway: the version, the last changes, the licence,
the modules and their order, the tools with versions and references, the targets, the columns of the sample sheet, and the flow chart.

Everything that is collected gets public with the website, also from private repositories. So look at `git diff data` before you publish.
Needs Python 3.11 and PyYAML, and for GitHub your SSH key.
"""

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

try:
    import yaml
except ImportError:
    raise SystemExit("collect.py needs PyYAML: python3 -m pip install pyyaml")

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "data" / "collected"
SHARED = ("helpers", "report", "devel")  # folders in workflow/rules/ that aren't modules of the analysis
# Names and paths that shouldn't get public
PRIVATE = re.compile(r"project_\d{5,}|/(?:scratch|projappl|users|Users|home)/\w+|[\w.+-]+@[\w-]+\.[\w.]+")


def run(*command, cwd=None):
    r = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{' '.join(map(str, command))}\n{r.stderr.strip()}")
    return r.stdout.strip()


def read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def find_local(folder, entry):
    """The checkout of a repository that has the right branch. Several folders can have the same repository."""
    for d in sorted(p for p in folder.iterdir() if (p / ".git").exists()):
        origin = subprocess.run(["git", "remote", "get-url", "origin"], cwd=d, capture_output=True, text=True).stdout.strip()
        if re.search(rf"/{re.escape(entry['repo'])}(\.git)?$", origin) and run("git", "branch", "--show-current", cwd=d) == entry.get("branch", "main"):
            return d
    raise SystemExit(f"{folder} has no checkout of {entry['repo']} with the branch {entry.get('branch', 'main')}")


def fetch(entry, folder):
    """Only the files that are needed, as some repositories are large. But with the history, which has the dates."""
    target = folder / entry["repo"]
    run("git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", "--single-branch", "--branch", entry.get("branch", "main"), f"git@github.com:fischuu/{entry['repo']}.git", target)
    run("git", "sparse-checkout", "set", "--no-cone", "/CHANGELOG", "/LICENSE*", "/LICENCE*", "/run_*.sh", "/docs/*", "/config/*", "/workflow/*", "/flowchart/*", "/tests/functions/*", "/*/pipelines.json", cwd=target)
    run("git", "checkout", "--quiet", cwd=target)
    return target


def version(repo):
    """The newest entry in the first part of the CHANGELOG, and the day on which it came in."""
    part = re.search(r"(?ms)^Version\s+(\d+\.\d+)\.\*(.*?)(?=^Version\s|\Z)", read(repo / "CHANGELOG"))
    entries = [int(x) for x in re.findall(r"(?m)^(\d+): ", part[2])] if part else []
    if not entries:
        return None, None
    newest = entries[0]
    if len(entries) > 1 and entries[0] < entries[1]:  # a few start with the oldest one
        for x in entries[1:]:
            if x < newest:
                break
            newest = x
    return f"{part[1]}.{newest}", run("git", "log", "-1", "--format=%cs", "--", "CHANGELOG", cwd=repo) or None


def changes(repo, newest, n=3):
    """The last entries of the CHANGELOG, each with its first sentence."""
    part = re.search(r"(?ms)^Version\s+(\d+\.\d+)\.\*(.*?)(?=^Version\s|\Z)", read(repo / "CHANGELOG"))
    entries = [(int(k), " ".join(text.split())) for k, text in re.findall(r"(?ms)^(\d+): (.*?)(?=^\S|\Z)", part[2])] if part and newest else []
    if len(entries) > 1 and entries[0][0] < entries[1][0]:  # the oldest one first
        entries.reverse()
    start = next((i for i, e in enumerate(entries) if newest == f"{part[1]}.{e[0]}"), len(entries))
    out = []
    for k, text in entries[start:start + n]:
        text = re.split(r"(?<=[a-z0-9)`][.!]) (?=[A-Z])", text)[0]
        out.append({"version": f"{part[1]}.{k}", "text": text if len(text) <= 220 else text[:220].rsplit(" ", 1)[0].rstrip(",;:") + " …"})
    return out


def licence(repo):
    """The first line of the licence file, with the version if the second line has one, or None."""
    file = next((f for f in sorted([*repo.glob("LICENSE*"), *repo.glob("LICENCE*")]) if f.is_file()), None)
    lines = [line.strip(" #") for line in read(file).splitlines() if line.strip()] if file else []
    return (", ".join(lines[:2]) if len(lines) > 1 and lines[1].startswith("Version") else lines[0]) if lines else None


def table(path):
    return list(csv.DictReader(read(path).splitlines(), delimiter="\t"))


def tools(repo, described):
    """{module: [tool]}, from the tables behind the reports. Without them, from the description."""
    rows = table(repo / "workflow/scripts/R/report_tools.tsv")
    if not rows:
        return {m: [dict(t, name=str(t["name"]), version=str(t.get("version") or "")) for t in d.get("tools") or []] for m, d in described.items()}
    versions = {(r["key"], r["tool"]): r["version"] for r in table(repo / "workflow/scripts/R/tool_versions.tsv")}
    plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    names = {r["version_name"]: r["tool"] for r in reversed(rows) if plain(r["tool"]) == plain(r["version_name"])}
    out = {}
    for r in rows:
        if r["module"] == "all" or not r["image_key"]:  # Snakemake and R belong to all, and an entry without an image is no tool
            continue
        tool = {"name": r["tool"], "version": versions.get((r["image_key"], r["version_name"]), ""), "purpose": r["purpose"]}
        if tool["version"] and not (plain(r["tool"]) in plain(r["version_name"]) or plain(r["version_name"]) in plain(r["tool"])):
            tool["version"] = f'{names.get(r["version_name"], r["version_name"])} {tool["version"]}'  # such as NCycDB, which DIAMOND searches
        if r["purpose"].startswith("The method"):  # cited, but another tool calculates it
            tool["method"] = True
        link = re.search(r"https?://\S+", r.get("citation") or "")
        if link:
            tool["reference"] = link[0].rstrip(".,)")
        out.setdefault(r["module"], []).append(tool)
    return out


def folders(repo):
    """The folders that the rules write to, from the constants in folders.smk."""
    known = {}
    for line in read(repo / "workflow/rules/folders.smk").splitlines():
        m = re.match(r'(\w+)\s*=\s*(?:Path\("([^"]+)"\)|(\w+))((?:\s*/\s*"[^"{]+")*)\s*$', line)
        if m and (m[2] or m[3] in known):
            known[m[1]] = "/".join([(m[2] or known[m[3]]).rstrip("/")] + re.findall(r'"([^"]+?)/?"', m[4]))
    return set(known.values())


def module(repo, name, about, tools):
    """What is written about a module, and what its rules say. A target is something to ask for: a rule without output, or the one named like its file."""
    files = sorted((repo / "workflow/rules" / name).rglob("*.smk"))
    rules, wanted = "\n".join(map(read, files)), {f"{name}__{f.stem}" for f in files}
    steps, targets = 0, []
    for m in re.finditer(r"(?ms)^rule (\w+):\n(.*?)(?=^\S|\Z)", rules):
        if re.search(r"(?m)^\s+(shell|run|script):", m[2]):
            steps += 1
        if re.fullmatch(rf"{name}__[a-z0-9]+(_[a-z0-9]+)*", m[1]) and (m[1] in wanted or not re.search(r"(?m)^\s+output:", m[2])):
            targets.append(m[1])
    report = bool(re.search(rf"(?m)^rule report__{name}:", "\n".join(read(f) for f in (repo / "workflow/rules/report").glob("*.smk"))))
    return {"name": name, "question": about["question"], "does": about["does"], "optional": bool(about.get("optional")), "tools": tools,
            "results": about.get("results") or [], "targets": sorted(targets), "steps": steps, "report": report}


def collect(entry, repo, register):
    problems = []
    d = yaml.safe_load(read(repo / "docs/pipeline.yaml"))
    for key in ("name", "question", "summary", "data", "topics", "status", "input", "modules"):
        if not d.get(key):
            problems.append(f"docs/pipeline.yaml has no `{key}`")
    order = [m for m in re.findall(r'(?m)^include: "rules/(\w+)/__main__\.smk"', read(repo / "workflow/Snakefile")) if m not in SHARED]
    for m in order:
        if m not in d["modules"]:
            problems.append(f"the module {m} isn't described")
    for m in d["modules"]:
        if m not in order:
            problems.append(f"{m} is described, but the pipeline has no such module")
    have, known = tools(repo, d["modules"]), folders(repo)
    modules = [module(repo, m, d["modules"][m], have.get(m, [])) for m in order if m in d["modules"]]
    for m in modules:
        for r in m["results"]:
            fixed = re.split(r"/(?=[^/]*<)", r["path"])[0] if "<" in r["path"] else r["path"].rstrip("/")
            if not any(fixed == k or fixed.startswith(k + "/") for k in known):
                problems.append(f"{m['name']}: no rule writes to {r['path']}")
    reports = len(re.findall(r"(?m)^rule report__\w+:", "\n".join(read(f) for f in (repo / "workflow/rules/report").glob("*.smk"))))
    number, date = version(repo)
    sheet = read(repo / "config/samples.tsv").splitlines()
    out = {
        "id": entry["id"], "repo": entry["repo"], "branch": entry.get("branch", "main"), "version": number, "date": date, "licence": licence(repo),
        "changes": [] if entry.get("private") else changes(repo, number),  # those of a private repository can name people and projects
        **{k: d.get(k) for k in ("name", "question", "summary", "data", "topics", "after", "about", "highlights", "not_for", "status", "input", "needs", "links", "origin", "chart")},
        "samples": sheet[0].split("\t") if sheet else [], "modules": modules, "docs": sorted(p.name for p in (repo / "docs").glob("*.md")),
        "run": next((p.name for p in sorted(repo.glob("run_*.sh"))), f"run_{entry['repo']}.sh"),
        "has": {
            "layout": "yes" if all((repo / "workflow/rules" / m / "__main__.smk").is_file() for m in order) else "no",
            "containers": "yes" if (repo / "config/.docker.yml").is_file() else "no",
            "escalation": "yes" if (repo / "config/escalation.yaml").is_file() else "no",
            "reports": "yes" if reports > 1 else "one for all" if reports else "no",
            "checksums": "yes" if (repo / "workflow/scripts/result_checksums.py").is_file() else "no",
            "tests": "yes" if (repo / "tests/functions/run.py").is_file() and len(list((repo / "tests/functions").glob("test_*.py"))) > 1 else "no",
            "docs": "yes" if len(list((repo / "docs").glob("*.md"))) > 2 else "no",
            "register": "yes" if entry["repo"] in register else "no",
        },
    }
    chart = next((c for c in (repo / "flowchart/flowchart.svg", repo / "flowchart/flowchart.png") if c.is_file()), None)
    if chart:
        out["flowchart"] = f"flow-{entry['id']}{chart.suffix}"
        for old in (ROOT / "static" / "img").glob(f"flow-{entry['id']}.*"):  # it may have had another format
            old.unlink()
        shutil.copyfile(chart, ROOT / "static" / "img" / out["flowchart"])
        if not d.get("chart"):
            problems.append("docs/pipeline.yaml has no `chart`, the text for those who can't see the flow chart")
    for found in sorted(set(PRIVATE.findall(json.dumps(out, ensure_ascii=False)))):
        problems.append(f"this shouldn't get public: {found}")
    return out, problems


def main():
    ap = argparse.ArgumentParser(description="Read what the pipelines say about themselves into data/collected/.")
    ap.add_argument("ids", nargs="*", help="only these pipelines, by their id in data/pipelines.toml")
    ap.add_argument("--local", type=Path, metavar="FOLDER", help="take the checkouts in this folder instead of GitHub")
    a = ap.parse_args()
    with open(ROOT / "data/pipelines.toml", "rb") as f:
        listed = tomllib.load(f)
    STORE.mkdir(exist_ok=True)
    bad = False
    with tempfile.TemporaryDirectory() as tmp:
        get = (lambda e: find_local(a.local.resolve(), e)) if a.local else (lambda e: fetch(e, Path(tmp)))
        versions, register = {}, set()
        for t in listed["tool"]:
            repo = get(t)
            versions[t["id"]] = dict(zip(("version", "date"), version(repo)))
            for f in repo.glob("*/pipelines.json"):  # Snakekeeper's list of the pipelines that it can pull and start
                register = {p["repo"].rstrip("/").rsplit("/", 1)[-1] for p in json.loads(read(f))["pipelines"]}
        (STORE / "tools.json").write_text(json.dumps(versions, indent=1) + "\n", encoding="utf-8")
        for e in listed["pipeline"]:
            if a.ids and e["id"] not in a.ids:
                continue
            repo = get(e)
            if not (repo / "docs/pipeline.yaml").is_file():
                bad = True
                print(f"{e['id']:10} ! {e['repo']} has no docs/pipeline.yaml on the branch {e.get('branch', 'main')}, so nothing is changed here")
                continue
            new, problems = collect(e, repo, register)
            file = STORE / f"{e['id']}.json"
            old = json.loads(read(file) or "{}")
            file.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            change = "new" if not old else "nothing new" if old == new else f"{old.get('version')} -> {new['version']}" if old.get("version") != new["version"] else "changed"
            print(f"{e['id']:10} {new['version']} of {new['date']}, {len(new['modules'])} modules, {sum(len(m['tools']) for m in new['modules'])} tools: {change}")
            every = [t for m in new["modules"] for t in m["tools"] if not t.get("method")]
            for what, missing in (("version", {t["name"] for t in every if not t["version"]}), ("reference", {t["name"] for t in every if not t.get("reference")})):
                if missing:
                    print(f"           {len(missing)} tools without a {what}: {', '.join(sorted(missing))}")
            for p in problems:
                bad = True
                print(f"           ! {p}")
    print("\nNow look at `git diff data`, and run build.py.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
