# Look before handover

Look at the prototype before the user does. [screenshot.py](screenshot.py), beside this file, drives Playwright's headless shell if there is one, and the installed Chrome if not:

```bash
python3 <this skill's folder>/screenshot.py http://localhost:3000/settings --variants A,B,C
python3 <this skill's folder>/screenshot.py path/to/demo.html
```

It shoots each variant at phone and desktop sizes in light and dark, builds `contact-sheet.png` from the shots, and prints the console errors and sideways overflow of each variant. The images go to a new temporary folder, whose paths it prints. `--viewports phone,1024x768`, `--themes light`, `--wait 3` (seconds for a slow page to render) and `--out <folder>` change that.

| Exit | Meaning |
|---|---|
| 0 | captured, nothing reported |
| 1 | captured, with console errors or overflow |
| 2 | bad arguments, or the page could not be loaded |
| 3 | no Chrome was found (set `CHROME` to its path), or it could not start |

**Inside an agent's sandbox on macOS** the headless shell runs and full Chrome does not. `npx playwright install chromium-headless-shell` installs the shell. Without it, run the command outside the sandbox, or give the user the command and ask for the output. A sandbox may also block hosts beyond your machine: run outside it when the only errors are remote fonts or images that failed to load.

Then open the contact sheet as an image, and single shots where you need detail. Fix every reported problem and anything visibly broken, and run it again. Done when you have looked at the latest shots and every problem still reported is one you name at handover.

What the shots cannot show:

- **Safari.** Chrome will not reveal failures that only happen in Safari. When the design has to work in Safari or on an iPhone, say at handover that nobody has checked it there.
- **Sign-in.** The tool starts a fresh profile. A page behind a login shows the login screen, so look at it with a signed-in browser tool.
- **Themes toggled by the app.** `dark` sets `prefers-color-scheme`. A theme switched by a class or a button stays at its default.
