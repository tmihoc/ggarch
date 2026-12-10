"""ggarch built-in style presets.

A preset is a complete StyleSpec: resolved colours, shapes, and edge styles
for both light and dark modes. The model's style block may extend a preset
and override individual rules.

The 'juju' preset gives colour exactly one meaning, ownership:
- Orange border: Juju machinery (Juju software, charms, nodes, units,
  Pebble, records, databases).
- Dotted orange border: a logical entity of Juju (a model, an application),
  an abstraction the controller keeps rather than a piece of software.
- Grey border (one grey per mode): everything outside Juju (people,
  clouds and other external systems, workloads).
No node has a fill, so shapes read the same on light and dark pages.
Every node is a rounded rectangle. Kind is carried by a corner badge
(the person icon, the Juju mark, the database cylinder, the record
table) and lifecycle by the border dash, never by colour.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field


@dataclass
class NodeStyle:
    fill: str = "#FFFFFF"
    stroke: str = "#999999"
    font_color: str = "#333333"
    font_size: int = 13
    shape: str = "rectangle"   # rectangle | person | cylinder | diamond
    stroke_width: int = 1
    stroke_dash: str = ""      # "" | "4" | "2"
    font_weight: str = ""      # "" | "bold" (a focus node)
    border_radius: int = 4
    badge: str = ""            # kind badge (round 24 verdict A): "" |
                               # "juju" | "charm" | "record" — the ~14px
                               # corner badge carries the semantic kind
                               # (the person's icon is the precedent)


@dataclass
class EdgeStyle:
    stroke: str = "#666666"
    stroke_width: int = 1
    stroke_dash: str = ""      # "" | "6,3" | "2,2"
    arrowhead: str = "filled"  # filled | open | hollow | none (ADR-004 commitment)
    arrowhead_size: int = 8    # px — the head's side length, style-overridable
    font_color: str = "#444444"
    font_size: int = 11


@dataclass
class ResolvedStyle:
    """Fully resolved style for a diagram — light and dark mode."""
    node_light: dict[str, NodeStyle] = field(default_factory=dict)
    node_dark: dict[str, NodeStyle] = field(default_factory=dict)
    edge_light: dict[str, EdgeStyle] = field(default_factory=dict)
    edge_dark: dict[str, EdgeStyle] = field(default_factory=dict)

    def node(self, type_name: str, dark: bool = False) -> NodeStyle:
        bank = self.node_dark if dark else self.node_light
        return bank.get(type_name, bank.get("default", NodeStyle()))

    def edge(self, type_name: str, dark: bool = False) -> EdgeStyle:
        bank = self.edge_dark if dark else self.edge_light
        return bank.get(type_name, bank.get("default", EdgeStyle()))


# ---------------------------------------------------------------------------
# Juju preset
# ---------------------------------------------------------------------------

_ORANGE = "#E95420"          # Juju-owned: the border colour
_GREY_LIGHT = "#8A8A8A"      # external: the one grey, light mode (3.4:1 on white)
_GREY_DARK = "#A3A3AD"       # external: the one grey, dark mode (6:1 on #1E1E2E)
_DARK_WIDTH = 1.5            # dark mode draws every node border slightly heavier
_TEXT_LIGHT = "#333333"
_TEXT_DARK = "#CDD6F4"


def _nodes(grey: str, text: str, width: float = 1) -> dict[str, NodeStyle]:
    juju = {"fill": "none", "stroke": _ORANGE, "font_color": text, "stroke_width": width}
    outside = {"fill": "none", "stroke": grey, "font_color": text, "stroke_width": width}
    return {
        "default": NodeStyle(**outside),
        # Outside Juju.
        "person": NodeStyle(**outside, shape="person"),
        "external": NodeStyle(**outside),
        "workload": NodeStyle(**outside),
        # Juju machinery. "container" is the older spelling of "node"
        # (a machine or a pod; machines can nest).
        "juju-software": NodeStyle(**juju, badge="juju"),
        "charm": NodeStyle(**juju),
        "pebble": NodeStyle(**juju),
        "unit": NodeStyle(**juju, border_radius=6),
        # A logical entity of Juju (a model, an application): an abstraction
        # the controller keeps, drawn with a dotted border so it reads
        # differently from the software around it.
        "entity": NodeStyle(**juju, border_radius=6, stroke_dash="2,2"),
        # A logical entity that charms operate (an application the user
        # deployed): the entity's dotted border plus the Juju mark, a low-key
        # sign that a unit agent and a charm run behind the box.
        "charmed-entity": NodeStyle(**juju, border_radius=6, stroke_dash="2,2",
                                    badge="juju"),
        "node": NodeStyle(**juju, border_radius=6),
        "container": NodeStyle(**juju, border_radius=6),
        "database": NodeStyle(**juju, badge="database"),
        "record": NodeStyle(**juju, border_radius=2, badge="record"),
        # A record that another page describes, drawn for context in a data
        # model figure: the record's solid border and a corner badge with an
        # outward arrow ("described elsewhere"). The dotted border stays the
        # entity's.
        "context-record": NodeStyle(**juju, border_radius=2, badge="elsewhere"),
    }


def _edges(stroke: str, mute: str, text: str) -> dict[str, EdgeStyle]:
    return {
        "default": EdgeStyle(stroke=mute, font_color=text),
        "api":     EdgeStyle(stroke=stroke, font_color=text),
        "stream":  EdgeStyle(stroke=stroke, stroke_dash="6,3", font_color=text),
        "event":   EdgeStyle(stroke=mute, stroke_dash="6,3", arrowhead="open",
                             font_color=text),
        "control": EdgeStyle(stroke=stroke, font_color=text),
        "ipc":     EdgeStyle(stroke=mute, stroke_dash="2,2", font_color=text),
        # Persistence is Juju's own: the pointer between records and the
        # bridge from a running node to its record (ADR-005) take the
        # Juju colour.
        "data":    EdgeStyle(stroke=_ORANGE, arrowhead="none", font_color=text),
        "records": EdgeStyle(stroke=_ORANGE, arrowhead="none", font_color=text),
        # ADR-011: the is-a edge (kind tries). Solid, neutral, hollow
        # triangle at the parent (UML generalization).
        "generalization": EdgeStyle(stroke=stroke, arrowhead="hollow",
                                    font_color=text),
    }


_JUJU_LIGHT_NODES = _nodes(_GREY_LIGHT, _TEXT_LIGHT)
_JUJU_DARK_NODES = _nodes(_GREY_DARK, _TEXT_DARK, _DARK_WIDTH)
_JUJU_LIGHT_EDGES = _edges("#555555", "#888888", "#444444")
_JUJU_DARK_EDGES = _edges("#AAAAAA", "#888888", _TEXT_DARK)

# ---------------------------------------------------------------------------
# elphbolt preset
# ---------------------------------------------------------------------------
# Colour gives exactly one meaning, ownership, same discipline as the Juju
# preset: a red border for elphbolt's own executables (the phonon-loop red
# from the project logo at github.com/nakib/elphbolt/blob/develop/logo/logo.png),
# a grey border (one grey per mode) for everything outside it. No node has a
# fill, so shapes read the same on light and dark pages.

_ELPHBOLT_RED = "#FF0000"   # elphbolt-owned: the project logo's phonon-loop red


def _elphbolt_nodes(grey: str, text: str, width: float = 1) -> dict[str, NodeStyle]:
    owned = {"fill": "none", "stroke": _ELPHBOLT_RED, "font_color": text, "stroke_width": width}
    outside = {"fill": "none", "stroke": grey, "font_color": text, "stroke_width": width}
    return {
        "default": NodeStyle(**outside),
        "external": NodeStyle(**outside),
        "person": NodeStyle(**outside, shape="person"),
        "workload": NodeStyle(**outside),
        "database": NodeStyle(**outside, badge="database"),
        "record": NodeStyle(**outside, border_radius=2, badge="record"),
        "elphbolt-executable": NodeStyle(**owned, border_radius=6),
    }


def _elphbolt_edges(stroke: str, mute: str, text: str) -> dict[str, EdgeStyle]:
    return {
        "default": EdgeStyle(stroke=mute, font_color=text),
        "api":     EdgeStyle(stroke=stroke, font_color=text),
        "stream":  EdgeStyle(stroke=stroke, stroke_dash="6,3", font_color=text),
        "event":   EdgeStyle(stroke=mute, stroke_dash="6,3", arrowhead="open",
                             font_color=text),
        "control": EdgeStyle(stroke=stroke, font_color=text),
        "ipc":     EdgeStyle(stroke=mute, stroke_dash="2,2", font_color=text),
        "data":    EdgeStyle(stroke=_ELPHBOLT_RED, arrowhead="none", font_color=text),
        "records": EdgeStyle(stroke=_ELPHBOLT_RED, arrowhead="none", font_color=text),
        "generalization": EdgeStyle(stroke=stroke, arrowhead="hollow",
                                    font_color=text),
    }


_ELPHBOLT_LIGHT_NODES = _elphbolt_nodes(_GREY_LIGHT, _TEXT_LIGHT)
_ELPHBOLT_DARK_NODES = _elphbolt_nodes(_GREY_DARK, _TEXT_DARK, _DARK_WIDTH)
_ELPHBOLT_LIGHT_EDGES = _elphbolt_edges("#555555", "#888888", "#444444")
_ELPHBOLT_DARK_EDGES = _elphbolt_edges("#AAAAAA", "#888888", _TEXT_DARK)

# ---------------------------------------------------------------------------
# Preset registry
# ---------------------------------------------------------------------------

JUJU_PRESET = ResolvedStyle(
    node_light=_JUJU_LIGHT_NODES,
    node_dark=_JUJU_DARK_NODES,
    edge_light=_JUJU_LIGHT_EDGES,
    edge_dark=_JUJU_DARK_EDGES,
)

ELPHBOLT_PRESET = ResolvedStyle(
    node_light=_ELPHBOLT_LIGHT_NODES,
    node_dark=_ELPHBOLT_DARK_NODES,
    edge_light=_ELPHBOLT_LIGHT_EDGES,
    edge_dark=_ELPHBOLT_DARK_EDGES,
)

_PRESETS: dict[str, ResolvedStyle] = {
    "juju": JUJU_PRESET,
    "elphbolt": ELPHBOLT_PRESET,
    "": JUJU_PRESET,   # default when no extends declared
}


def get_preset(name: str) -> ResolvedStyle:
    """Return a named preset, falling back to the juju preset."""
    return _PRESETS.get(name, JUJU_PRESET)


def resolve_style(model_style, dark: bool = False) -> dict[str, NodeStyle]:
    """Merge a model's style block onto the preset, returning node styles."""
    preset = get_preset(model_style.extends)
    preset_nodes = preset.node_dark if dark else preset.node_light
    bank = dict(preset_nodes)
    rules = model_style.dark_node_rules if dark else model_style.node_rules
    for type_name, rule in rules.items():
        if rule.extends:
            existing = preset_nodes[rule.extends]
        else:
            existing = bank.get(type_name, NodeStyle())
        # Override only fields that were explicitly set in the model.
        # Every other field (the dash, the badge, ...) is kept from the
        # preset: an override of one property must not reset the rest.
        merged = dataclasses.replace(
            existing,
            fill=rule.fill or existing.fill,
            stroke=rule.stroke or existing.stroke,
            font_color=rule.font_color or existing.font_color,
            font_size=rule.font_size or existing.font_size,
            shape=rule.shape or existing.shape,
            stroke_width=rule.stroke_width or existing.stroke_width,
            stroke_dash=rule.stroke_dash or existing.stroke_dash,
        )
        bank[type_name] = merged
    return bank

def resolve_edge_style(model_style, dark: bool = False) -> dict[str, EdgeStyle]:
    """Merge a model's edge style rules onto the preset's edge styles."""
    preset = get_preset(model_style.extends)
    bank = dict(preset.edge_dark if dark else preset.edge_light)
    rules = model_style.dark_edge_rules if dark else model_style.edge_rules
    for type_name, rule in rules.items():
        existing = bank.get(type_name, EdgeStyle())
        # Override only fields that were explicitly set in the model.
        bank[type_name] = EdgeStyle(
            stroke=rule.stroke or existing.stroke,
            stroke_width=rule.stroke_width or existing.stroke_width,
            stroke_dash=rule.stroke_dash or existing.stroke_dash,
            arrowhead=rule.arrowhead or existing.arrowhead,
            arrowhead_size=rule.arrowhead_size or existing.arrowhead_size,
            font_color=rule.font_color or existing.font_color,
            font_size=rule.font_size or existing.font_size,
        )
    return bank
