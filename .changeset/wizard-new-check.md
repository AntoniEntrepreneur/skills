---
"mattpocock-skills": patch
---

`wizard`: the agent now creates a wizard with `wizard.py new` instead of copying the library by hand, and verifies it with `wizard.py check`, which catches a changed library, a wrong stage count, syntax errors and syntax that macOS's bash 3.2 lacks. It also fixes a line in the library that `shellcheck` reported as an error.
