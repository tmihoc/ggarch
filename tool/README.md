# ggarch tool

This directory contains ggarch itself: the grammar, renderer, and CLI. Start
at the [specification](SPEC.md) for the full grammar, node types, edge
types, and annotation kinds. Start at the [skill](SKILL.md) for how to write
and edit `.ggarch` files, including working with an AI coding assistant.

- [`src/ggarch/`](src/ggarch/__init__.py): the package (parser, layout
  solver, router, renderers, Sphinx extension, CLI).
- [`tests/`](tests/): the test suite.
- [`examples/`](examples/README.md): worked `.ggarch` files and their
  rendered output.
- [`scripts/`](scripts/render-assets.py): maintenance and audit scripts
  (regenerating README assets, geometry/anchor audits).
- [`pyproject.toml`](pyproject.toml): package metadata and dependencies.

Install from this directory:

```bash
cd tool
pip install -e .
```
