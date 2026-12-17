---
"mattpocock-skills": patch
---

`wizard` stages now probe for the result they produce and skip when it already exists, so a rerun resumes where the user stopped instead of redoing a finished download; the template gains an `already_done` helper. `wayfinder` opens a map with the tracker doc read and `gh issue view` run as separate parallel calls. The personal GitHub tracker template passes multi-line bodies to `gh` as a stdin heredoc (`--body-file -`), so no temp-file path can drift between write and read.
