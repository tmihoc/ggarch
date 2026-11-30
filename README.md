# ggarch

**Architecture diagrams as code -- branding, expressive power, and maintainability
together. Inspired by the Grammar of Graphics (ggplot2), Mermaid's sequence
diagrams, and Structurizr's model-driven approach.**

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Version: 0.23.0](https://img.shields.io/badge/version-0.23.0-orange.svg)](tool/SPEC.md)

Existing architecture diagram tools make you choose between branding, expressive
power, and maintainability. You can have one or two, but rarely all three.
ggarch aims to support all three.

See [the comparison guide](meta-public/guides/comparison.md) for a detailed
comparison with Mermaid, D2, Graphviz, PlantUML, Structurizr, and Ilograph.

## What you get

In its first phase, ggarch is developed to serve [Juju](https://juju.is)
architecture documentation. The branding defaults and diagram vocabulary
reflect that. The design is general; other projects can override the preset
and extend the type system without touching ggarch itself.

### Branding

- Ubuntu font
- Juju orange and Canonical palette, light and dark themes
- Semantic visual grammar: colour encodes ownership, dash pattern encodes
  edge semantics (solid = sync, dashed = async/watch, dotted = IPC)
- `style` block for per-project colour and shape overrides
- Preset API on the roadmap: `ggarch.register_preset("myco", ...)` without
  patching the package

### Expressive power

- Typed nodes: `juju-software`, `charm`, `workload`, `container`, `database`,
  `record`, `class`, `person`, `external` -- plus any custom type
- Lifecycle: `persistent` (solid border), `init` (dashed), `ephemeral`
  (dotted)
- Cardinality: `one-per-unit`, `one-per-model`, etc. -- declare a type once,
  render as one archetype or N labelled instances
- Full-subtree instances: `instances:` stamps a type as N labelled
  copies, children included; model edges expand to the copies by an
  explicit pairing vocabulary (zip / fan / mesh)
- Collections: `collective:` renders a type as a stacked multiplicity
  (clouds, applications) behind one label, so "many of these" reads at
  a glance without drawing each copy
- Runtime/persistence links: `records:` ties a running process to the
  database record that backs it — validated target, chip render
- Typed edges: `api`, `stream`, `event`, `control`, `ipc`, `data` -- each
  with a defined meaning and a consistent visual encoding, plus custom
  edge types styled in the model's `style` block (light and dark)
- Explicit placement: `left-of`, `above`, `fan`, `gap:`, `align-middle`
  -- positions are declared and Cassowary honours them exactly; spatial
  intent is never approximated by a layout engine. Omit the positions
  block entirely and a layered flow layout is synthesized instead --
  auto-layout is the floor, not the ceiling
- Multiple view types from one model: topology, sequence, ER/schema, class,
  state machine
- Slideshows: a `:slides:` directive turns a list of views or sequences
  into a carousel with per-slide captions -- one command walkthrough,
  narrated one step at a time. The expanded view keeps the controls and
  supports Left/Right keys; closing it returns to the last slide viewed.
- Cross-cutting annotations: `box` regions that span the containment
  hierarchy without distorting layout. In a sequence view, a box spans
  the named lifelines that are present, without reordering participants.
- Selective zoom: `collapse` and `expand` per node in each view -- mix
  levels of detail in one diagram
- Abstraction relationships: `abstracts:` declares that a concrete node
  realises an abstract one; edges stay valid across zoom levels
- Grounding in code: every node can cite the code or schema it stands
  for (`ground:` on records, DDL scaffolding via `ggarch scaffold`), so
  the diagram is anchored to the thing it describes, not a freehand copy
- Scope chips: `scope: "cloud/model"` renders a coloured provenance tag on
  each node

### Maintainability

- One model, many views: declare every node and edge once; all views draw
  from it. Rename a node once and it updates everywhere.
- Plain text: diffs cleanly, reviews in a PR, AI coding assistants can write
  and revise it fluently
- Validator: catches unknown ids, duplicate ids, constraint conflicts, and
  behaviour steps referencing abstract ids with no concrete realisation
- **Sphinx extension**: drop `{ggarch}` directives into any `.md` or `.rst`
  file; diagrams rebuild on source changes, with light and dark themes,
  slideshow carousels, and an expand modal
- SVG output: sanitised, no network calls at build time, no Node.js, runs
  in CI without special tooling

## Sneak peek

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="tool/assets/ggarch-demo-dark.gif">
    <img src="tool/assets/ggarch-demo.gif"
         alt="Six-slide walkthrough: the juju.ggarch model source (typed nodes and edges, behaviours, style preset), three views rendered from that one model -- The problem, The insight, The topology --, the Markdown file with {ggarch} directives selecting a view and a slideshow, and the rendered Sphinx page with the slideshow carousel, expand button, and caption."
         width="100%">
  </picture>
</div>

*One model, written once: three narrative views, a command-by-command
sequence slideshow, and a live Sphinx page, all rendered from
[`juju.ggarch`](https://github.com/tmihoc/juju/blob/4.1-docs-illustrate-docs-juju-9635/docs/juju.ggarch),
the source of [Juju's architecture explanation](https://github.com/tmihoc/juju/blob/4.1-docs-illustrate-docs-juju-9635/docs/explanation/architecture.md).
Light and dark variants; your theme picks.
Generated by [`scripts/render-assets.py`](tool/scripts/render-assets.py).*

## Get started

ggarch is installed from source:

```bash
git clone https://github.com/tmihoc/ggarch
cd ggarch/tool
pip install -e .
```

For Sphinx integration add the optional dependency:

```bash
pip install -e ".[sphinx]"
```

To run the slideshow browser regression, install Playwright and Chromium
in the test environment:

```bash
cd tool
pip install -e ".[dev]" playwright
python -m playwright install chromium --only-shell
python -m pytest tests/test_sphinx_directive.py
```

**Write a diagram.** Create `my-system.ggarch`:

```
model "My system" {
  nodes {
    api     [type: juju-software, label: "API server"]
    db      [type: database,      label: "Database"]
    client  [type: person,        label: "User"]
  }
  edges {
    client -> api [type: api,  label: "HTTP"]
    api    -> db  [type: data, label: "SQL"]
  }
  style { extends: juju }
}

diagram "Overview" from "My system" {
  select { nodes: client api db }
  positions {
    client left-of api gap: 60
    client align-middle api
    api    left-of db  gap: 60
    api    align-middle db
  }
}
```

**Check and render:**

```bash
ggarch check my-system.ggarch
ggarch render my-system.ggarch "Overview" --out overview.svg
```

**Use in Sphinx** (`conf.py`):

```python
extensions = ["ggarch.sphinxcontrib_ggarch"]
```

Then in any `.md` or `.rst` file:

```
{ggarch}
:file: my-system.ggarch
:view: Overview
:caption: The system at a glance.
```

For the full grammar, all node types, edge types, annotation kinds, sequence
syntax, and deployment environment resolution, see [SPEC.md](tool/SPEC.md).

For step-by-step instructions on writing and editing diagrams -- including
how to work with an AI coding assistant -- see [SKILL.md](tool/SKILL.md).

## Versioning

The minor version tracks the grammar. A MINOR bump may change the `.ggarch`
syntax or rendered output in a way that requires updating existing diagram
files. PATCH means fixes and renderer tweaks with no source changes required.
`1.0` is reserved for once the grammar is stable enough to freeze.

## Repository layout

- [`tool/`](tool/README.md): the package itself -- source, tests, examples,
  scripts, and `pyproject.toml`.
- [`meta-public/`](meta-public/README.md): shared guides, roadmap, todos,
  and design decisions (ADRs).
- `meta-private/`: local handoffs and session notes. Git ignores it.

See [AGENTS.md](AGENTS.md) for the user/contributor guide router.

## License

Licensed under [Apache-2.0](LICENSE). Generated SVG output is not a derived
work of the tool and carries no licence obligations.
