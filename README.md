# snakep.it

The website of Snakepit, the home of the Snakebite pipelines, Snakekeeper and Snakenest: http://snakep.it

It consists of plain files. There is no content management system, no database, no tracker, and nothing is loaded from other servers.

## Look at it

```bash
python3 build.py --serve
```

Then open http://127.0.0.1:8090/. The site is built again each time you load a page, so you see a change at once. You need Python 3.11 or newer, and nothing else. You can also open `docs/index.html` from the disk.

## Change something

| What | Where |
|---|---|
| Text of a page | `pages/` |
| What is said about a pipeline | `docs/pipeline.yaml` in the repository of that pipeline, then `collect.py`, see below |
| Which pipelines there are | `data/pipelines.toml` |
| The kinds of data and the questions to choose from | `DATA` and `TOPICS` in `build.py` |
| The roadmap | `data/roadmap.toml` |
| News | `data/news.toml` |
| Slides | `decks/`, one file for each presentation |
| Colours and layout | `static/css/style.css` for the pages, `static/css/deck.css` for the slides |
| Menu and footer | `theme/base.html`, and `NAV` in `build.py` |

`docs/` is made by `build.py`, and `data/collected/` by `collect.py`. Don't change anything there, it is overwritten.

```bash
python3 build.py
```

This also reports links and pictures within the site that lead nowhere.

### When a pipeline, Snakekeeper or Snakenest has a new version

```bash
python3 collect.py
```

This reads the pipelines on GitHub, also the private ones if your SSH key may, and stores what they say about themselves in `data/collected/`: the texts from `docs/pipeline.yaml`, the version from the CHANGELOG, the modules, the tools with versions and references, and the flow chart. `python3 collect.py metag` reads only one, and `python3 collect.py --local ..` takes the checkouts next to this folder, also what isn't committed there yet. It needs PyYAML (`python3 -m pip install pyyaml`).

It says what is missing or doesn't fit, and warns of project numbers, paths of users and e-mail addresses. Still, look at `git diff data` before you publish, because everything in there gets public. Then run `build.py`. If the news was on the roadmap, move its entry in `data/roadmap.toml` to the column `there`.

### When there is a new pipeline

It needs `docs/pipeline.yaml`. The easiest way is to copy the one of [MetaG](https://github.com/fischuu/Snakebite-Holoruminant-MetaG/blob/main/docs/pipeline.yaml) and to change everything. Then add its repository to `data/pipelines.toml`, and run `collect.py` and `build.py`. The catalogue, its own page, the list of tools, the table of the standard and the map of the site follow by themselves. A kind of data that no pipeline had before needs a name in `build.py`, which stops and says so.

### When a private repository becomes public

Remove `private = true` from the pipeline in `data/pipelines.toml`, and the site links to it. For Snakekeeper and Snakenest, search for "public yet" and "access" in `pages/` and `decks/`.

## Slides

Each `<section class="slide">` is one slide of 1280 x 720. What to say goes into `<aside class="notes">`. To add a presentation, copy a file in `decks/` and change the lines at its top; it then appears on the page of the slides by itself.

The PDFs and the preview pictures are made by Chrome or Chromium. Run this after you have changed slides:

```bash
python3 build.py --slides
```

If the browser isn't found, give its path: `CHROME=/path/to/chrome python3 build.py --slides`.

## Publish

Commit `docs/` together with the sources. Then either

- **GitHub Pages:** in the settings of the repository, under Pages, choose the branch `main` and the folder `/docs`. For the address snakep.it, enter it there as the custom domain, and let the DNS of the domain point to GitHub. GitHub then also provides https. Change `SITE` in `build.py` and the picture address in `theme/base.html` to https after that.
- **any other web space:** copy the contents of `docs/` there.

The addresses of the old WordPress site, such as `/blog/` and `/overview/`, lead to the new pages. They are listed in `OLD` in `build.py`.

## Screenshots

All screenshots of Snakekeeper and Snakenest show made-up samples on a small test cluster. Keep it that way: no project numbers, user names or paths of real projects.

## Licences of others

The typeface is IBM Plex, under the SIL Open Font License, see `static/fonts/`.
