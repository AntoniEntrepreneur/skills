# Project map

| Path | Purpose |
|------|---------|
| `skills/` | The skills themselves, in bucket folders. Read `CLAUDE.md` before adding, renaming or moving one. |
| `docs/` | Human-facing docs pages for the promoted buckets (`engineering/`, `productivity/`), and `agents/` for this layer. |
| `scripts/` | Maintenance scripts: linking and listing skills, frontmatter check, plugin version sync, the test runner. |
| `.agents/` | Repo conventions (`adr/`, `invocation.md`, `writing-docs.md`, `install-block.md`). `.agents/skills/` holds installed copies, not sources. |
| `.changeset/` | Pending changeset entries for the next release. |
| `.claude-plugin/` | Plugin and marketplace manifests. Run `claude plugin validate . --strict` after editing either. |
| `.github/` | Issue forms and workflows (checks, labelling, release, upstream sync). |
| `.out-of-scope/` | Records of rejected requests and why. |
