"""ggarch data model.

The model is the single source of truth for everything the system is and does.
Views are projections — they select, position, and annotate; they add no new
system facts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class Lifecycle(Enum):
    PERSISTENT = "persistent"  # runs continuously (default)
    INIT       = "init"        # runs once at startup, then exits
    EPHEMERAL  = "ephemeral"   # runs on demand, exits


class Cardinality(Enum):
    ONE_PER_DEPLOYMENT   = "one-per-deployment"
    ONE_PER_MODEL        = "one-per-model"
    ONE_PER_APPLICATION  = "one-per-application"
    ONE_PER_UNIT         = "one-per-unit"
    ONE_PER_HOST         = "one-per-host"


# Edge types are plain strings: built-ins (api, stream, event, data,
# control, ipc, generalization) resolve from the preset; anything else
# is a custom type that must be styled in the model's style block
# (edge <name> { stroke: ... }). Strings, not an enum, so custom types
# keep their name end-to-end (selection, legend, styling).
BUILTIN_EDGE_TYPES = ("api", "stream", "event", "data", "control", "ipc",
                      "generalization")

# ADR-004: the commitment channel — closed vocabulary, validated.
ARROWHEAD_VALUES = ("filled", "open", "hollow", "none")



class StepKind(Enum):
    CALL   = "call"    # synchronous invocation
    RETURN = "return"  # response to a prior call
    ASYNC  = "async"   # fire-and-forget
    SELF   = "self"    # self-call (node acting on itself)


# ---------------------------------------------------------------------------
# Node fields
# ---------------------------------------------------------------------------

@dataclass
class NodeField:
    """A named field inside a structured node (record table or class box)."""
    id: str
    label: str
    type: str = ""         # display type string, e.g. "int", "text", "uuid"
    pk: bool = False       # primary key marker
    fk: bool = False       # foreign key marker
    uk: bool = False       # unique key marker
    nullable: bool = False # nullable marker (shown as "?")
    # Ports: a field declared in a `ports { ... }` block is a socket drawn on
    # the node's border, on `side` (left, right, top or bottom), that edges
    # address as `node.port_id` like any field.
    port: bool = False
    side: str = ""


PORT_SIDES = ("left", "right", "top", "bottom")


def node_ports(node) -> list[NodeField]:
    """The node's ports, in declaration order (empty for a node without)."""
    return [f for f in node.fields if f.port]


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

@dataclass
class Node:
    """A node type in the model.

    Nodes are types, not unique instances. A node with cardinality
    one-per-unit exists N times in a live deployment; a view decides
    whether to render it as an abstract archetype box or as N labelled
    instances.
    """
    id: str
    label: str
    type: str                                 # maps to style grammar
    lifecycle: Lifecycle = Lifecycle.PERSISTENT
    cardinality: Cardinality | int | None = None
    abstracts: list[str] = field(default_factory=list)
    records: str = ""   # id of the record node that backs this runtime node
    children: list[Node] = field(default_factory=list)
    fields: list[NodeField] = field(default_factory=list)
    properties: dict[str, str] = field(default_factory=dict)  # arbitrary key-value metadata
    url: str = ""                             # if set, node is clickable in SVG
    attrs: dict[str, Any] = field(default_factory=dict)

    def all_ids(self) -> set[str]:
        """Return this node's id and all descendant ids."""
        ids = {self.id}
        for child in self.children:
            ids |= child.all_ids()
        return ids

    def find(self, node_id: str) -> Node | None:
        """Return node by id (depth-first), or None."""
        if self.id == node_id:
            return self
        for child in self.children:
            found = child.find(node_id)
            if found:
                return found
        return None


# ---------------------------------------------------------------------------
# Edges
# ---------------------------------------------------------------------------

@dataclass
class Edge:
    """A directed relationship between two model nodes."""
    source: str          # node id (or "node.field_id" for field-qualified)
    target: str          # node id (or "node.field_id" for field-qualified)
    type: str = "api"     # built-in or custom (style-block) edge type name
    label: str = ""
    protocol: str = ""
    style: str = ""
    arrow: str = "forward"
    source_field: str = ""
    target_field: str = ""
    properties: dict[str, str] = field(default_factory=dict)  # arbitrary key-value metadata
    url: str = ""                             # if set, edge label is clickable in SVG
    # Set by a view with "fields: hidden": the cardinality witnesses of a
    # field-qualified edge, kept after the fields are masked, as
    # (source_unique, target_unique, source_nullable, target_nullable).
    card: tuple | None = None


# ---------------------------------------------------------------------------
# Behaviours
# ---------------------------------------------------------------------------
@dataclass
class Step:
    """A single interaction step in a behaviour."""
    kind: StepKind
    source: str
    target: str
    label: str = ""
    body: list[Step | Block] = field(default_factory=list)
    properties: dict[str, str] = field(default_factory=dict)
    guard: str = ""    # [condition] — for state view rendering
    trigger: str = ""  # on: "event" — for state view rendering
@dataclass
class Block:
    """A structured block within a behaviour: loop, alt, par."""
    kind: str            # "loop" | "alt" | "par"
    label: str           # condition or description
    body: list[Step | Block] = field(default_factory=list)
    # For alt: the else branches.
    else_branches: list[tuple[str, list[Step | Block]]] = field(default_factory=list)


@dataclass
class Behaviour:
    """A named interaction sequence between model entities."""
    name: str
    steps: list[Step | Block] = field(default_factory=list)

    def all_participants(self) -> set[str]:
        """Return all node ids referenced in this behaviour."""
        ids: set[str] = set()
        self._collect_participants(self.steps, ids)
        return ids

    def _collect_participants(
        self,
        steps: list[Step | Block],
        ids: set[str],
    ) -> None:
        for item in steps:
            if isinstance(item, Step):
                ids.add(item.source)
                ids.add(item.target)
                self._collect_participants(item.body, ids)
            elif isinstance(item, Block):
                self._collect_participants(item.body, ids)
                for _, branch in item.else_branches:
                    self._collect_participants(branch, ids)


# ---------------------------------------------------------------------------
# Style
# ---------------------------------------------------------------------------

@dataclass
class StyleRule:
    """Visual properties for a node or edge type."""
    fill: str = ""
    stroke: str = ""
    font_color: str = ""
    font_size: int = 0
    shape: str = ""        # rectangle (default) | person | cylinder | diamond
    stroke_width: int = 0
    stroke_dash: str = ""    # "" | "6,3" | "2,2"
    arrowhead: str = ""      # filled | open | hollow | none — edge rules only (ADR-004)
    arrowhead_size: int = 0  # px — 0 = unset: the preset's size applies
    extends: str = ""       # built-in node type from the selected preset


@dataclass
class Style:
    """Visual grammar for the model."""
    extends: str = ""      # built-in preset name (e.g. "juju")
    node_rules: dict[str, StyleRule] = field(default_factory=dict)
    edge_rules: dict[str, StyleRule] = field(default_factory=dict)
    dark_node_rules: dict[str, StyleRule] = field(default_factory=dict)
    dark_edge_rules: dict[str, StyleRule] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Deployment environments
# ---------------------------------------------------------------------------

@dataclass
class Environment:
    """A named deployment context.

    Declares which nodes are present in this environment and which abstract
    node ids they realise (extending the node-level abstracts: relationship
    to a model-level grouping).
    """
    name: str
    present: list[str] = field(default_factory=list)   # node ids active in this env
    abstracts: dict[str, str] = field(default_factory=dict)  # {abstract_id: concrete_id}


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

@dataclass
class Model:
    """The complete system model."""
    name: str
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    behaviours: list[Behaviour] = field(default_factory=list)
    style: Style = field(default_factory=Style)
    environments: list[Environment] = field(default_factory=list)

    # ------------------------------------------------------------------
    # Lookup helpers
    # ------------------------------------------------------------------

    def all_node_ids(self) -> set[str]:
        """Return every declared node id (including nested)."""
        ids: set[str] = set()
        for node in self.nodes:
            ids |= node.all_ids()
        return ids

    def find_node(self, node_id: str) -> Node | None:
        for node in self.nodes:
            found = node.find(node_id)
            if found:
                return found
        return None

    def find_behaviour(self, name: str) -> Behaviour | None:
        for b in self.behaviours:
            if b.name == name:
                return b
        return None

    def abstractions_map(self) -> dict[str, str]:
        """Return {abstract_id: concrete_id} for every abstracts relationship.

        If multiple concrete nodes abstract the same abstract id, the last
        one declared wins (ambiguous; the validator will warn).
        """
        result: dict[str, str] = {}
        for node in self.nodes:
            self._collect_abstractions(node, result)
        return result

    def _collect_abstractions(
        self, node: Node, result: dict[str, str]
    ) -> None:
        for abstract_id in node.abstracts:
            result[abstract_id] = node.id
        for child in node.children:
            self._collect_abstractions(child, result)

    def resolve_id(self, node_id: str) -> str:
        """Resolve an abstract node id to its concrete id, if one exists.

        Returns the original id if no abstraction is declared.
        """
        return self.abstractions_map().get(node_id, node_id)

    def all_valid_ids(self) -> set[str]:
        """Declared node ids PLUS abstract ids covered by abstracts relationships."""
        ids = self.all_node_ids()
        ids |= set(self.abstractions_map().keys())
        return ids

    def find_environment(self, name: str) -> Environment | None:
        for env in self.environments:
            if env.name == name:
                return env
        return None

    def environment_abstractions_map(self, env_name: str) -> dict[str, str]:
        """Return {abstract_id: concrete_id} for a specific environment.

        Merges the model-level node abstracts with the environment's own
        abstracts block. Environment-specific overrides win.
        """
        result = dict(self.abstractions_map())  # start from node-level abstracts
        env = self.find_environment(env_name)
        if env:
            result.update(env.abstracts)        # environment-level overrides
        return result

    def all_valid_ids_for_env(self, env_name: str) -> set[str]:
        """Declared node ids PLUS abstract ids resolvable in env_name."""
        ids = self.all_node_ids()
        ids |= set(self.environment_abstractions_map(env_name).keys())
        return ids


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

@dataclass
class InstanceSpec:
    """Specifies how a type node should be rendered as a named instance."""
    type_id: str
    instance_id: str
    label: str


@dataclass
class SelectClause:
    """Which model entities to include in a view, and how."""
    node_ids: list[str] = field(default_factory=list)
    edge_types: list[str] = field(default_factory=list)  # empty = all
    environment: str = ""
    collapse: list[str] = field(default_factory=list)   # node ids to close
    expand: list[str] = field(default_factory=list)     # node ids to open
    instances: list[InstanceSpec] = field(default_factory=list)
    behaviour: str = ""    # for sequence views: which behaviour to render
    participants: list[str] = field(default_factory=list)  # optional filter
    routing: str = ""      # "orthogonal" — declared-orthogonal views
                           # reject diagonal legs (snap-to-grid)
    except_pairs: list[tuple[str, str, str]] = field(default_factory=list)
    # (source, target, type) — edges the view curates OUT (type "" = any)
    sizing: str = ""       # uniform leaf sizing is the DEFAULT (2026-09-22
                           # reviewer); "natural" opts out — sizes follow
                           # each label's own measurement
    # The children's-book scale (2026-09-22 reviewer: "printing for
    # children -- bigger and brighter on purpose"): a PURE root
    # transform, every unit grows together — fonts, boxes, strokes.
    # No geometry is re-measured, so corridors and clash invariants
    # hold unchanged. 1.0 = the default document scale.
    zoom: float = 1.0
    show_records: bool = False  # "records: shown" — render the runtime↔record
                                # bridges (ADR-005; synthetic, view-level)
    context_nodes: list[str] = field(default_factory=list)
                           # "context: a b" — draw these selected nodes as
                           # context records in THIS view: "whose page is
                           # this" is a fact about the view, not the model,
                           # so the type override lives here, beside nodes:.
    hidden_nodes: list[str] = field(default_factory=list)
                           # "hidden: a b" — the progressive reveal: the
                           # FULL diagram solves and renders; hidden
                           # elements print at ZERO OPACITY (the same
                           # full picture, some parts invisible). The
                           # geometry is identical across stages: the
                           # reveal fills reserved space.
    hide_labels: bool = False   # "labels: hidden" — suppress every edge
                                # label in the view (the reviewer's
                                # "lighter" teaching diagrams: the model
                                # keeps the labels; the view mutes them)
    hide_fields: bool = False   # "fields: hidden" — draw records as collapsed
                                # chips; edges keep their 1/m cardinalities
                                # (witnessed from the fields before masking)
    hide_records: bool = False  # "records: hidden" — suppress the derived
                                # chips even on nodes carrying records:
                                # (the chips' label/crowding design is
                                # under review; 2026-09-20 reviewer call)


@dataclass
class Constraint:
    """A spatial constraint between two nodes."""
    kind: str            # left-of | right-of | above | below |
                         # align-top | align-bottom | align-left |
                         # align-right | align-middle | align-centre |
                         # same-width | same-height | same-size |
                         # direction | grid
    subject: str         # node id
    object: str = ""     # node id (not needed for direction/grid)
    gap: int = 0
    value: str = ""      # for direction (left|right|up|down) and grid
    strength: str = ""   # kiwi solver priority; "" = "required".
                         # Synthesized (auto-layout) terms carry
                         # "strong" in refinement mode (ADR-007): a
                         # declared constraint outranks the synthesized
                         # base it refines, and kiwi resolves the
                         # conflict by yielding the strong term.


@dataclass
class FanConstraint:
    """Fan a group of nodes in one direction relative to an anchor node.

    Places all members on the same plane (above/below/left-of/right-of the
    anchor), spaced evenly, and centred on the anchor's perpendicular axis.
    Expanded into ordinary Constraints before the solver runs.
    """
    members: list[str]      # node ids, left-to-right or top-to-bottom
    direction: str          # above | below | left-of | right-of
    anchor: str             # anchor node id
    gap: int = 20           # px between fan plane and anchor
    spacing: int = 20       # px between members

@dataclass
class AnnotationBox:
    """A dashed/solid rectangle enclosing a set of nodes."""
    nodes: list[str]
    label: str = ""
    style: str = "dashed"
    color: str = ""
    label_position: str = "top"    # top | bottom | left | right | inside-bottom | inside-top
    padding: int = 10              # uniform padding (px); per-side attrs override
    padding_top: int | None = None
    padding_right: int | None = None
    padding_bottom: int | None = None
    padding_left: int | None = None
    label_color: str = ""          # "" = the box colour; "text" = the theme's readable grey; or a colour
    label_style: str = ""          # "" = upright; "italic"


@dataclass
class AnnotationCallout:
    """A text label anchored to a node."""
    anchor: str
    text: str
    position: str = "above"   # above | below | left | right


@dataclass
class AnnotationSeparator:
    """A line between two groups of nodes."""
    between: list[str]
    label: str = ""
    style: str = "dashed"


@dataclass
class AnnotationBadge:
    """A small label on a specific node."""
    anchor: str
    text: str


@dataclass
class AnnotationLegend:
    """A visual key rendered from the model's style block.

    Renders only node types and edge types actually used in the current view.
    position: one of 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right'
    labels: optional dict mapping internal type names to human-readable display names.
    """
    position: str = "bottom-right"
    labels: dict = field(default_factory=dict)

Annotation = AnnotationBox | AnnotationCallout | AnnotationSeparator | AnnotationBadge | AnnotationLegend


@dataclass
class DiagramView:
    """A topology/deployment view: selects nodes, declares positions and annotations."""
    name: str
    model_name: str
    select: SelectClause = field(default_factory=SelectClause)
    constraints: list[Constraint | FanConstraint] = field(default_factory=list)
    annotations: list[Annotation] = field(default_factory=list)
    # Focus + context rhetoric (ADR-004 fourth variable; SPEC "the
    # salience channel"): the emphasized subgraph renders loud, the
    # remainder dims. `path` is a declared route — adjacency is
    # validated (a path through non-adjacent nodes is a lie).
    emphasize_path: list[str] = field(default_factory=list)
    emphasize_nodes: list[str] = field(default_factory=list)
    # Focus without dimming: these nodes are drawn heavier (a bolder label and a
    # thicker outline) and everything else stays at full strength.
    focus_nodes: list[str] = field(default_factory=list)
    comparison: bool = False  # Independent subjects need no connecting edge.


@dataclass
class SequenceView:
    """A sequence diagram view: selects a behaviour, optionally filters participants."""
    name: str
    model_name: str
    select: SelectClause = field(default_factory=SelectClause)
    annotations: list[Annotation] = field(default_factory=list)


@dataclass
class StateView:
    """A state machine view: renders a behaviour as a state transition diagram."""
    name: str
    model_name: str
    select: SelectClause = field(default_factory=SelectClause)
    annotations: list[Annotation] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Top-level file
# ---------------------------------------------------------------------------

@dataclass
class GgarchFile:
    """The parsed contents of a .ggarch file."""
    models: list[Model] = field(default_factory=list)
    diagrams: list[DiagramView] = field(default_factory=list)
    sequences: list[SequenceView] = field(default_factory=list)
    states: list[StateView] = field(default_factory=list)

    def get_model(self, name: str) -> Model | None:
        for m in self.models:
            if m.name == name:
                return m
        return None


def mask_fields(model: Model) -> Model:
    """A copy of the model whose record nodes carry no fields, with every
    field-qualified edge keeping its cardinality witnesses in `Edge.card`.
    Used by views that declare "fields: hidden": the record draws as a
    collapsed chip, and the relation still reads 1 and m at both ends."""
    import dataclasses

    def find(nodes, nid):
        for n in nodes:
            if n.id == nid:
                return n
            hit = find(n.children, nid)
            if hit is not None:
                return hit
        return None

    def witness(node, field_id):
        if node is None or not field_id:
            return None
        f = next((x for x in node.fields if x.id == field_id), None)
        if f is None:
            return None
        unique = bool(f.uk) or bool(f.pk and sum(1 for x in node.fields if x.pk) == 1)
        return unique, bool(f.nullable)

    def strip(nodes):
        # Ports are not fields of a record: they stay on the node.
        return [dataclasses.replace(n, fields=[f for f in n.fields if f.port],
                                    children=strip(n.children))
                for n in nodes]

    def is_port(node_id, field_id):
        n = find(model.nodes, node_id)
        return bool(field_id) and n is not None and any(
            f.id == field_id and f.port for f in n.fields)

    edges = []
    for e in model.edges:
        if is_port(e.source, e.source_field) or is_port(e.target, e.target_field):
            edges.append(e)
            continue
        if e.source_field or e.target_field:
            sw = witness(find(model.nodes, e.source), e.source_field)
            tw = witness(find(model.nodes, e.target), e.target_field)
            card = (sw[0] if sw else False, tw[0] if tw else True,
                    sw[1] if sw else False, tw[1] if tw else False)
            e = dataclasses.replace(e, card=card, source_field="", target_field="")
        edges.append(e)
    return dataclasses.replace(model, nodes=strip(model.nodes), edges=edges)
