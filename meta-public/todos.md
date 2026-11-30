# ggarch todos

Concrete, shared actions that would still matter after the current session
shipped. A change relevant only to one working session belongs in
`meta-private/delivery-todos.md` instead.

- [ ] Migrate any still-open, genuinely shared items out of
  `meta-private/delivery-todos.md` (restructured 2026-11-30; previously the
  single, gitignored queue) into this file as they're triaged.
- [x] Add `[tool.ruff]`-free default lint and enable `ruff check` in CI.
  Fixed 2026-11-30: all 215 findings from the cold run against `tool/`
  (125 auto-fixable, 90 by hand — closures over loop variables, blind
  excepts justified with `noqa`, dead code, a mutable class default,
  etc.). `ruff` pinned as a dev dependency so the rule set CI runs
  against doesn't drift silently on a future ruff release.
