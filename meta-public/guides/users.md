# Users

## Install

```bash
git clone https://github.com/tmihoc/ggarch
cd ggarch/tool
pip install -e .
```

For the Sphinx extension, add the optional dependency:

```bash
pip install -e ".[sphinx]"
```

## Write a diagram

Follow the [skill](../../tool/SKILL.md) step by step to declare a model and
its views, then validate and render it from the command line or embed it
with the Sphinx extension -- both are covered there, including the
`{ggarch}` directive options and slideshow syntax.

For the full grammar, all node types, edge types, annotation kinds, and
deployment environment resolution, see the [specification](../../tool/SPEC.md).

Deciding whether ggarch fits your use case? See the
[comparison](comparison.md) against Mermaid, D2, Graphviz, PlantUML,
Structurizr, and Ilograph.
