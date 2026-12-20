# snakep.it

This file is for Claude Code and everybody else who changes something here. What snakep.it is and how it works is in `README.md`.

## Part of Snakepit

This repository is one part of Snakepit: the Snakebite pipelines, Snakekeeper, Snakenest and the website snakep.it. A change here can need
changes in the others. The guidelines for all parts are in the repository `Snakebite-standard`, which belongs next to this one:

| In `../Snakebite-standard/` | Is |
|---|---|
| `CHANGE_MAP.md` | What else changes when something changes. Read it before you change something that others could notice |
| `skill/references/` | The written rules of the pipelines: layout, rules, configuration, checks |
| `python3 check.py --fast` | Looks whether all parts still fit together. Run it after such a change |
| `python3 sync.py` | Carries code that the pipelines share, with Snakebite-Holoruminant-MetaG as the reference. Don't copy it by hand |

If it isn't there, clone it next to this repository. If you have no access to it, say in the description of your change which shared files you touched.
