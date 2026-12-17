# Skills

This repo is the pack [AntoniEntrepreneur/skills](https://github.com/AntoniEntrepreneur/skills), a fork of `mattpocock/skills`, and it also installs some of its own skills. `skills/` holds the sources. `.claude/skills/` holds installed copies, and `skills-lock.json` records each one's source and hash.

An installed copy is overwritten by `npx skills update`. So change a skill under `skills/`, land it through a PR to the fork, then refresh the copies:

```sh
npx skills update -p -y
```
