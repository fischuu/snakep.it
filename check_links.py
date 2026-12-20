#!/usr/bin/env python3
"""Asks every address outside of this website that its pages link to, whether it still answers.

    python3 build.py && python3 check_links.py

It needs the network, so build.py doesn't do it. Links inside of the website are checked by build.py.
Ends with an error if an address is gone. Addresses that refuse programs or are too slow are listed,
to be looked at by hand. For a DOI it is enough that doi.org knows it.
"""

import concurrent.futures
import html
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / "docs"
SITE = re.compile(r"https?://(www\.)?snakep\.it(/|$)")
DOI = re.compile(r"https?://(dx\.)?doi\.org/")
AGENT = "Mozilla/5.0 (compatible; link-check)"
TIMEOUT = 10
AT_ONCE = 4


def addresses():
    """{address: [pages that link to it]}"""
    found = {}
    for page in sorted(OUT.rglob("*.html")):
        text = page.read_text(encoding="utf-8")
        for address in re.findall(r'<a\b[^>]*\bhref="(https?://[^"]+)"', text):
            address = html.unescape(address).split("#")[0]
            if not SITE.match(address):
                found.setdefault(address, set()).add(str(page.relative_to(OUT)))
    return {address: sorted(pages) for address, pages in found.items()}


def ask(address):
    """'' if it answers, else ('gone' or 'look', what it said)"""
    said, slow = "", False
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(address, method=method, headers={"User-Agent": AGENT})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT):
                return ""
        except urllib.error.HTTPError as error:
            said = f"answers {error.code}"
            if DOI.match(address) and error.code not in (404, 410) and not DOI.match(error.url or address):
                return ""  # doi.org knows the paper. Only its publisher doesn't like programs
            if method == "GET":
                return ("gone" if error.code in (404, 410) else "look"), said
        except Exception as error:  # no such host, no answer in time, a broken certificate
            reason = getattr(error, "reason", None) or error
            said = f"no answer ({reason or type(error).__name__})"
            slow = isinstance(reason, TimeoutError) or "timed out" in str(reason)
    return ("look" if slow else "gone"), said


def main():
    found = addresses()
    if not found:
        sys.exit("No links found. Run python3 build.py first.")
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        answers = dict(zip(found, pool.map(ask, found)))
    for kind, title in (("gone", "Gone, or no answer"), ("look", "Refuses programs, or is too slow: look by hand")):
        lines = [(address, answer[1]) for address, answer in answers.items() if answer and answer[0] == kind]
        if lines:
            print(f"{title}:")
        for address, said in sorted(lines):
            pages = found[address]
            print(f"  {address}  {said}, on {pages[0]}" + (f" and {len(pages) - 1} more" if len(pages) > 1 else ""))
    gone = sum(1 for answer in answers.values() if answer and answer[0] == "gone")
    print(f"{len(found)} addresses, {gone} gone")
    sys.exit(1 if gone else 0)


if __name__ == "__main__":
    main()
