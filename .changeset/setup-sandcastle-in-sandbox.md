---
"mattpocock-skills": patch
---

`setup-sandcastle` now finishes inside a sandboxed shell: the loop starts with `node --import tsx` (the old `npx tsx` script is migrated), a blocked settings file is reported with the command that finishes the job, and `node_modules/`, `.claude/worktrees/` and `.DS_Store` are added to `.gitignore`.
