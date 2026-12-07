# ggarch

ggarch turns a text model of a system into architecture diagrams. Declare
nodes, relationships, and behaviours once, then select what to show in each
view. Render topology, class, sequence, and state-machine diagrams as SVG,
or embed them and build slideshows in Sphinx.

Requires Python 3.11 or newer. From a repository checkout, install with
`python -m pip install ./tool`, or `python -m pip install "./tool[sphinx]"`
to use the Sphinx extension.

To try the CLI, save the
[`class-diagram.ggarch` example](https://raw.githubusercontent.com/tmihoc/ggarch/main/tool/examples/class-diagram.ggarch)
locally and run:

```bash
ggarch check class-diagram.ggarch
ggarch render class-diagram.ggarch --view "Agent class hierarchy" --out agents
```

This writes `agents-light.svg` and `agents-dark.svg`. For Sphinx, add
`ggarch.sphinxcontrib_ggarch` to `extensions` in `conf.py` and use the
[`ggarch` directive](https://github.com/tmihoc/ggarch/blob/main/tool/SKILL.md#sphinx-extension).

- [User guide](https://github.com/tmihoc/ggarch/blob/main/meta-public/guides/users.md)
- [Language specification](https://github.com/tmihoc/ggarch/blob/main/tool/SPEC.md)
- [Contributor guide](https://github.com/tmihoc/ggarch/blob/main/meta-public/guides/contributors.md)
