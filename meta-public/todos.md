# ggarch todos

Concrete, shared actions that would still matter after the current session
shipped. A change relevant only to one working session belongs in
`meta-private/delivery-todos.md` instead.

- [ ] Migrate any still-open, genuinely shared items out of
  `meta-private/delivery-todos.md` (restructured 2026-11-30; previously the
  single, gitignored queue) into this file as they're triaged.
- [ ] Add `[tool.ruff]` config and enable `ruff check` in CI. Running it
  cold against `tool/` on 2026-11-30 found ~215 findings (125
  auto-fixable); triage and fix before gating the build on it.
