# Skill tests

`npm test` runs every suite, and CI runs the same command on each pull request. It needs Python 3 and, for `review-page`, Chrome (set `CHROME` if it isn't in a usual place). Full Chrome fails to start inside an agent's Bash sandbox on macOS: `npx playwright install chromium-headless-shell` installs the headless shell, which runs there.

## Adding a suite

Put it at `skills/<bucket>/<skill>/test/run.py`. That path is all the runner looks for, so there is nothing to register. A suite is a plain Python 3 script, standard library only, that exits non-zero on a failure. A `test/` folder without a `run.py` fails the run.

## Style

Test the script's command line, the way an agent runs it, and never import its internals:

- run it in a throwaway git repo;
- put fake versions of external tools (`gh`, `docker` and the like) first on `PATH`, each logging the arguments it received;
- check the exit code, the output, the files written and the commands sent.

[`setup-antoni-skills`](../../skills/personal/setup-antoni-skills/test/run.py) is the example to copy.

CI runs on Linux with a newer bash than macOS ships, so it will not catch a construct that bash 3.2 lacks.
