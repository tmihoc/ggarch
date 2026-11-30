# Contributors

Read the [specification](../../tool/SPEC.md) and [skill](../../tool/SKILL.md)
before changing behavior; both describe the contract the renderer, router,
and validator must keep.

## Working in this repo

- The package lives under [`tool/`](../../tool/README.md); install it with
  `pip install -e ".[dev]"` from that directory.
- Run the test suite from `tool/`: `pytest`. The Sphinx directive's browser
  regression needs Playwright; see `tool/README.md`'s install note.
- Record a durable design decision as a new file in
  [`meta-public/adrs/`](../adrs/README.md), following the existing numbering.
- File a concrete, shared action in [`meta-public/todos.md`](../todos.md).
  Keep your own working notes, handoffs, and session summaries in the
  Git-ignored `meta-private/` directory instead.

## Checking changes

CI runs the test suite on every push and pull request (see
`.github/workflows/ci.yml`). Run it locally before pushing:

```bash
cd tool
pytest
```

Lint (`ruff check .`) isn't part of the CI gate yet -- the codebase
currently has ~215 pre-existing findings with no `[tool.ruff]` config; see
[`meta-public/todos.md`](../todos.md).
