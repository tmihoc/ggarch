# Contributors

Read the [specification](../../tool/SPEC.md) and [skill](../../tool/SKILL.md)
before changing behavior; both describe the contract the renderer, router,
and validator must keep.

## Working in this repo

- The package lives under [`tool/`](../../tool/README.md); install it with
  `pip install -e ".[dev]"` from that directory.
- Run the test suite from `tool/`: `pytest`.
- The Sphinx directive's browser regression needs Playwright and Chromium
  in the test environment:

  ```bash
  cd tool
  pip install -e ".[dev]" playwright
  python -m playwright install chromium --only-shell
  python -m pytest tests/test_sphinx_directive.py
  ```
- Record a durable design decision as a new file in
  [`meta-public/adrs/`](../adrs/README.md), following the existing numbering.
- File a concrete, shared action in [`meta-public/todos.md`](../todos.md).
  Keep your own working notes, handoffs, and session summaries in the
  Git-ignored `meta-private/` directory instead.

## Checking changes

CI runs lint, tests, and distribution checks on every push to `main` and
pull request (see `.github/workflows/ci.yml`). Run the same checks locally
before pushing:

```bash
cd tool
ruff check .
pytest
```

For packaging changes, build and smoke-test both distributions:

```bash
cd tool
python -m pip install build twine
bash scripts/check-dist.sh
```

Keep `tool/LICENSE` identical to the repository's `LICENSE` if you update it.
