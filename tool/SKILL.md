# SKILL.md -- How to use ggarch

This file explains how to write and edit ggarch diagrams. It is written for
both human authors and AI coding assistants working on a ggarch codebase.

---

## Mental model

An `.ggarch` file has two parts:

1. **The model** -- declares what exists: nodes, edges, behaviours, style.
   This is the system's source of truth.
2. **Views** -- select subsets of the model and arrange them. Each view
   produces one diagram. The same node can appear in many views; you declare
   it once.

The key rule: **everything describing the system goes in the model. Views
have only `select`, `positions`, and `annotations`.**

A single `.ggarch` file can hold one model and arbitrarily many views of it.
Large systems may use multiple `.ggarch` files, each with its own model, but
sharing is done by co-locating related concerns in one model rather than by
importing between files.

---

## File anatomy

```
// Comments use //

model "Name" {

  nodes {
    id [type: TYPE, label: "Human label"]
    id [type: TYPE, label: "Label", lifecycle: LIFECYCLE]
    parent [type: node, label: "Pod"] {
      child [type: juju-software, label: "Agent"]   // nested = contained
    }
  }

  edges {
    source -> target [type: EDGE_TYPE]
    source -> target [type: EDGE_TYPE, label: "describes the relationship"]
  }

  behaviours {
    behaviour "Name" {
      a -> b: call  "step label"
      b -> a: return
      a -> a: self  "internal step"
      c -> d: async "fire and forget"
      loop "label" { ... }
      alt "condition" { ... } else "other" { ... }
    }
  }

  style { extends: juju }   // use the Juju colour preset

}

diagram "View name" from "Model Name" {
  select {
    nodes: id1 id2 id3          // which nodes to show
    edges: type api type stream  // which edge types to include
    collapse: id4               // show id4 as an opaque box (hide children)
    instances: id1 [            // stamp a type as N labelled copies (see Instances)
      { id: copy1, label: "copy 1" }
    ]
  }
  positions {
    a left-of b gap: 60
    a align-middle b
    c above b gap: 40
    c align-centre b
    fan [x y z] right-of b gap: 40   // fan layout for a list of nodes
    b direction: right               // lay out b's children left-to-right
  }
  annotations {
    box [nodes: "id1 id2", label: "annotation label",
         style: "dashed", color: "#888"]
    legend [position: "bottom-right",
            juju-software: "Juju process",
            stream: "watch (async)"]
  }
}

sequence "View name" from "Model Name" {
  select { behaviour: "Behaviour name" }
}
```

---

## Visual grammar

Colour has one meaning, **ownership**. Nothing is filled, so a diagram
reads the same on a light and a dark page.

| Channel | Says | Values |
|---|---|---|
| Border colour | Who owns it | Orange = Juju machinery; grey (one grey per mode) = outside Juju |
| Border dash | Lifecycle | solid = persistent, dashed = init, dotted = ephemeral |
| Corner badge | Kind | Juju mark (Juju software), person icon, cylinder (database), table (record); no badge for plain boxes |
| Edge dash and head | Interaction | see **Edge types** |

Every node is a rounded rectangle. Add a node type only when it needs a
new badge; ownership decides the colour of every type.

## Node types

| Type | Owner | Meaning |
|---|---|---|
| `juju-software` | Juju | Juju process or agent (Juju mark badge) |
| `charm` | Juju | Charm code |
| `node` | Juju | A machine or a pod. Machines nest (a LXD container on a VM is a machine inside a machine), so nodes nest. `container` is the older spelling |
| `pebble` | Juju | Pebble supervisor |
| `unit` | Juju | A unit |
| `context-record` | Juju | A record that another page describes, drawn for context in a data model figure: the record badge plus a second outlined-arrow badge |
| `charmed-entity` | Juju | A logical entity that charms operate, such as a deployed application: dotted border like `entity`, plus the Juju mark badge |
| `database` | Juju | Database or storage (cylinder badge) |
| `record` | Juju | Database record or ER row (record badge on plain records) |
| `person` | outside | Human actor (person badge) |
| `external` | outside | Cloud or other external system |
| `workload` | outside | Application workload |
| `class` | outside | Class or component |

Any string not in this list falls back to the default style. Custom node and
edge types are defined in the `style` block:

```
style {
  extends: juju

  my-node-type { fill: "#123456" stroke: "#456" }     // custom node type
  historical-entity { extends: entity stroke: "#949494" }  // reuse a preset node type
  edge my-edge-type { stroke: "#8E44AD" stroke-width: 2 }  // custom edge type

  @dark {
    edge my-edge-type { stroke: "#BB8FCE" }          // dark-mode override
  }
}
```

Edge rules accept `stroke`, `stroke-width`, `stroke-dash`, `font-color`,
`font-size`. One rule accepts the head's size: `arrowhead-size` (px), on
the `default` edge style only — the whole diagram's heads grow and shrink
together (size is not a semantic channel; default 8, the strip caps follow).
An edge whose type is neither built-in nor styled in the style
block is a validation error (catches typos).

### Node attributes

```
id [type: TYPE, label: "Label"]
id [type: TYPE, label: "Label", lifecycle: init]       // dashed border
id [type: TYPE, label: "Label", lifecycle: ephemeral]  // dotted border
id [type: TYPE, label: "Label", lifecycle: persistent] // solid border (default)
id [type: TYPE, label: "Label", cardinality: one-per-unit]
id [type: TYPE, label: "Label", scope: "cloud1/model1"]  // scope chip
id [type: TYPE, label: "Label", deployed: true]   // runs on a node from a cloud:
                                                     // small cloud badge, top-right
id [type: TYPE, label: "Label", abstracts: "abstract_id"]
id [type: TYPE, label: "Label", records: "unit_rec"]  // record backing this node
                                                      // (chip derives: DDL ground or
                                                      // record label — never the id;
                                                      // upward-closed to containers)
```

Multi-line labels use `\n`:

```
id [type: juju-software, label: "Unit agent\n(jujud)"]
```

### Nesting

Indent child nodes inside a parent's `{}` block. The parent must have a
node-like type (e.g. `node`). Any node can technically have
children, but `node` is the idiomatic choice for pods and machines.

```
unit_pod [type: node, label: "Unit pod"] {
  unit_agent [type: juju-software, label: "Unit agent"]
  charm      [type: charm,         label: "Charm"]
}
```

### Ports

A port is a labelled socket on a node's border: an application's
endpoints, a service's listeners. Declare ports in a `ports { ... }` block
inside the node body, and address one in an edge as `node.port_id`, the
same syntax as a record field:

```
offer_app [type: entity, label: "Application"] {
  ports {
    endpoint_a [label: "Endpoint A"]
    endpoint_b [label: "Endpoint B"]
    endpoint_c [label: "Endpoint C", side: left]
  }
}

offer -> offer_app.endpoint_a [type: control, label: "includes"]
offer -> offer_app.endpoint_b [type: control]
```

- `side` is `left` (the default), `right`, `top` or `bottom`. With only one
  row of left and right ports and no top or bottom ports, that row sits at
  the node's midpoint below the title. Otherwise, side ports stack in rows
  below the title, in declaration order. Top and bottom ports spread evenly
  along their face.
- Each port draws as a small square centred on the border, filled with the
  canvas colour so it reads as a socket, with its label inside the node next
  to it. A port that no edge reaches is drawn the same way: an unused socket.
- An edge into a port ends on the outer face of its square and arrives on a
  short straight stub perpendicular to the port's side. An edge into a left
  or right port leaves its source level with the port where the source's
  facing side reaches that height, so several edges from one node into
  ports of another are separate, parallel arrows: label each one.
- The node grows to fit its ports and their labels. Ports go on a leaf node
  (put them on the child that owns them), a node cannot declare both `ports`
  and `fields`, and `side` is only valid on a port. A `fields: hidden` view
  keeps ports.

---

## Edge types

Edge identity is three channels (ADR-004): **rhythm** (dash = timing),
**arrowhead** (commitment: filled = the end commits, open =
fire-and-forget, none = headless), **colour** (ownership). A reader
learns the three channels once and reads every diagram.

| Type | Rhythm | Head | Colour | Meaning |
|---|---|---|---|---|
| `api` | solid | filled | `#555555` | RPC or REST call |
| `control` | solid | filled | `#555555` | process lifecycle / drives (visually = `api`, ratified) |
| `data` | solid (dashed = nullable fk) | none | orange | pointer / persistence — bare line, `1`/`m` at both ends (see **Data model views**) |
| `stream` | `6,3` | filled | `#555555` | long-lived connection, watch |
| `event` | `6,3` | open | `#888888` | one-way async notification |
| `ipc` | `2,2` | filled | `#888888` | Unix socket / in-process |
| `generalization` | solid | hollow | `#555555` | is-a (kind tries, ADR-011 §2); hollow triangle at the PARENT — the arrow points child -> parent |

`stream` is the most load-bearing: dashed communicates "this is a watch, not
a direct call" to readers who would otherwise read a solid arrow as synchronous.
`event` carries the open head: a notification commits nothing.
`generalization` carries the hollow triangle (the UML generalization head):
a closed, background-filled outline — taxonomy membership, not flow.

Any other type name is custom: declare it in the style block
(`edge <name> { ... }`, see **Node types** above) or validation fails.
Custom types compose the declared channels:

```
edge notify { stroke-dash: "6,3" arrowhead: open }   // async family
edge memo   { arrowhead: none }                      // headless
```

`arrowhead` is a closed enum — `filled | open | hollow | none`; anything else is
a validation error. The per-edge `arrow:` attribute (forward / back /
both / none) says *which ends* state the fact and composes with the
head shape.

```
a -> b [type: stream, label: "watches for changes on"]
```

Edges between children of an instanced type expand per copy according
to their **pairing** -- zip by default, `pairing: mesh` for
between-copies wiring. See **Instances** below.

---

## Label wording

An edge label has two flows to respect: the arrow's (geometry) and the
sentence's (semantics). Both follow one taste: **flip the least thing
that restores flow; never let two channels argue.** The law governs
labels that RENDER. On ERD data views the renderer draws no verb
(the bare-line grammar, **Data model views**): the association's
label string still follows this law in the grammar/JSON, and its verb
moves to the walkthrough prose — one sentence per association.

1. **Alignment.** The label's subject is the arrow's source; its
   object is the target. `unit -> application: "belongs to"` reads
   with the arrowhead. The same fact phrased against an unchanged
   arrow ("application has units" on a unit->application edge) is the
   passive voice -- the reading sense runs counter to the arrow. Fix
   the wording, not the arrow: converse phrasing *with* a flipped
   arrow is a different fact, not a paraphrase.
2. **Composition.** Where a view argues a chain, keep it one directed
   path; each label's object becomes the next label's subject
   ("a relation has 2 endpoints; each belongs to one application").
   Chain direction is the view's argument.
3. **Menu honesty.** Prefer idiomatic aligned verbs. When the verb
   menu has no idiomatic aligned phrase ("belongs to"), the awkward
   aligned one beats the natural counter-flowing one.
4. **Counts don't travel.** A multiplicity quantifies the target set
   per subject ("each application has 0..N units"). Rephrase to the
   converse and you change the quantifier's domain: swap the count to
   the other half or drop it -- never carry it across. One half per
   label by default; a full-ratio parenthetical (subject-side first:
   "1..N" becomes "N..1" when the phrase flips) only when the view
   needs both halves, the verb underdetermines, or the count is the
   message.
5. **Truth-makers.** Every number carries a witness: the FK-stored
   half where a schema governs; `0..N` as the unwitnessed honest
   default; a positive minimum requires a named invariant
   (subordinate applications have zero units until a relation acquires
   one -- `1..N` on application->unit is false, not merely unproven).
6. **Directionless phrasing.** The arrowhead carries all direction;
   the label names the relationship ("api", "watch", "belongs to").
   Direction-bearing wording is a smell: it usually means you wanted
   two edges, or the arrow points the wrong way.
7. **One verb per facet.** The same channel drawn in several views (an
   edge of one type between the same kinds of nodes) carries the SAME
   label everywhere. The view chooses which facet to draw, not a new
   verb for it. (Measured drift: the agent-to-controller api facet
   shipped as "connects to", "connects via Juju API", "calls Juju API"
   and unlabelled across view eras -- normalized 2026-09-21 to "makes
   API calls to".)

Two sub-policies:

- The parenthetical doubles as the collective/distributive marker.
  Counts read distributively over the subject ("each application
  has..."); a total over internal structure says so:
  `"has 2 (one per side)"`.
- Mixing exact words and ranges is policy, not drift: exact small
  counts as words ("(one)", "2"), unbounded as ranges ("0..N").

On labels and length: **labels name, annotations explain.** If edge
text stops fitting its leg, the model wants an annotation (box,
callout), not a longer label.

### Data model views: where the pointers live

An association is non-directional; a relational schema is not. The DDL
stores exactly one directed fact per association: **which column holds
the pointer** (child table's FK column → parent table's PK). A Data
model view is a portrait of that fact -- nothing more, nothing less.

The ERD edge grammar (the architect's-idiom verdict, session 45 — it
supersedes the round-24 crow's-foot glyphs) follows the hand-drawn
convention the schema's own architect uses: a **bare line** — no
arrowhead at either end, no verb label drawn — with **`1`/`m`
cardinality at BOTH ends**, ON the line at each end (the glyph sits on
the stroke a few px inside from the endpoint, haloed so the stroke does
not strike through the digit — round-2 amendment, session 47; the
earlier "just outside the box face" placement is superseded). Field-
qualified endpoints terminate ON their declared field rows; collapsed
chips attach anywhere on the node. **Dashed stroke = the fk is nullable**
(an honest
absence — "the row may be absent"), derived from the field's `null:`
marker, never hand-declared.

- Direction lives in its honest homes: the DDL, the `fk:` field badge
  (the child half's count witness), and ONE walkthrough-prose sentence
  per association ("the subnet row holds the space pointer"). The
  edge's `label` string stays in the grammar (JSON export, search,
  validator ground) but the ERD renderer does not draw it.
- **Cardinality is computed, not declared.** The fk (child) end reads
  the fk field's multiplicity: `1` when the column is uniquely indexed
  (a single-column PK or a UNIQUE key), `m` otherwise — a
  composite-PK member is NOT individually unique. The referenced
  (parent) end reads `1` (the referenced key is a PK/UNIQUE key).
  Legacy node-qualified edges with no field witness draw no labels.
- **Field badges are the count witnesses.** `fk:` (non-null) asserts
  "exactly one" on the child half; `?` widens it to 0..1 (and dashes
  the stroke). The parent half's 0..N is derivable and is never drawn.
- **Every FK column is drawn exactly once.** One column has one FK
  target; two lines from one column assert a schema-impossible
  reference. The validator enforces this (see Troubleshooting:
  "originates N data edges"). An M:N is drawn as its junction: both
  FK columns, each with its own line.
- Full truth is the model's job (grounded to the DDL), never one
  view's. A view asserts the half its angle argues; the shared model
  holds the association itself.

Bare-line notation loses nothing: both cardinality halves are stated
inline (the crow's-foot's one advantage), the fk badge still locates
the pointer, and the walkthrough sentence carries the verb. The
verb-wording law keeps verbs ONLY on runtime/sequence views, where
direction is flow.

---

## Writing a diagram: step by step

### 0. Scaffolding from DDL (data-model diagrams)

For entity-relationship views, scaffold instead of hand-writing the
record nodes: `ggarch scaffold <file>.ddl --db model --tables a,b,c`
emits a valid model fragment — record nodes (fields with
`pk:`/`fk:`/`null:` markers), data edges (FK column → parent PK
column, one pointer per distinct target), and `ground:` pointers into
the DDL. The transitive FK-parent closure of the requested tables is
auto-included (pruning a referenced parent would hide the pointer).
The fragment validates by construction — FK-completeness holds at
birth — so your curation (trim tables; the ERD labels' verbs stay in
the grammar — walkthrough prose owns them — while runtime views keep
their aligned verbs; build the views) happens with the validator
watching.

### 1. Identify the nodes

List every entity that needs to appear in at least one diagram. Assign each a
short lowercase `id` (no spaces; use `_`). Choose a `type` from the table
above. Write the label as the reader would see it.

### 2. Declare containment

If a node runs inside another (a process inside a pod, a worker inside an
agent), make it a child. The containment hierarchy determines what `collapse`
and `expand` mean in views.

### 3. Declare edges in the model

All edges go in `edges {}`, regardless of which views will show them. A view's
`select { edges: type X }` filter decides which edges appear in that view.

Edges reference nodes by id, not by label. An edge between a parent and a
child is valid even if the parent is later collapsed in a view -- the
collapsed box inherits the edge.

### 4. Declare behaviours for sequences

A `behaviour` is a named ordered list of steps over model nodes. Steps:

```
a -> b: call  "label"    // synchronous call (solid arrow, activation bar)
b -> a: return "label"   // return
a -> b: async "label"    // fire-and-forget (open arrowhead)
a -> a: self  "label"    // self-call

loop "label" {
  a -> b: call "in loop"
}

alt "success" {
  a -> b: call "happy path"
} else "failure" {
  a -> b: call "error path"
}

par "parallel fragment" {
  a -> b: async "lane 1"
  c -> d: async "lane 2"
}

opt "optional fragment" {
  a -> b: call "only sometimes"
}
```

Labels are optional on `return` and on steps inside blocks.

**Collapsed record chips with cardinalities.** A view with `fields: hidden`
draws every record as a collapsed chip (its name only). The edges keep the
`1`/`m` cardinalities, which ggarch reads from the declared fields before it
hides them, so the model keeps the full scaffolded records and the view
chooses the level of detail. Lines attach to the chip's face, so chips
aligned in a row get straight, aligned edges.

### 5. Write diagram views

A `diagram` view selects nodes and edges, positions them, and optionally
annotates. Start with a minimal select and add constraints one at a time.

Use `comparison` instead of `diagram` when the reader needs to compare independent subjects. For example:

```
comparison "Registered keys by model" from "Juju" {
  select { nodes: staging production }
  positions { production right-of staging gap: 24 }
}
```

The subjects may stand alone: don't add a common parent or an edge just to connect them. A comparison uses the same selections, positions and rendering as a diagram; it skips only the orphan check. It does not hide existing edges. Use `diagram` for a topology so a missing relationship is still reported.

**View options (0.26.1):**

```
select {
  nodes: id1 id2
  edges: type api type control
  routing: orthogonal        # axis-aligned legs only (snap-to-grid)
  sizing: uniform            # all selected leaf nodes render one size
  except: client -> cloud app -> charm [type: api]   # curate edges out
  records: shown             # render the runtime->record bridges
  records: hidden            # suppress the derived chips on this view
}
```

- `nodes:` with a container **and** some of its descendants draws the
  container holding only those descendants (an offering model drawn
  around the offer alone, its application left out). A container listed
  without any of its descendants keeps its whole subtree. Prefer this to
  an annotation box when the group is itself a model entity: the
  container keeps the entity's border and badge.
- A container whose children the view places against each other (a
  `left-of`, `right-of`, `above` or `below`, or a `fan`, naming two of
  them) and that has no `direction:` is laid out by those placements
  alone. A declared `direction:` always applies, and alignment or size
  constraints never switch the default placement off.
- `routing: orthogonal` — the router rejects diagonal legs; every route
  is straight-axis-aligned, an L, or a U. For worker-tree / dependency
  views that read better on a grid.
- `sizing: uniform` — no node gets visual emphasis merely because its
  label is longer: all selected top-level leaf nodes render the same
  size. Containers keep their content-driven size.
- `except:` — view-level curation: drop declared edges from this view
  (source/target pairs, optional `[type: x]` qualifier). The model stays
  complete; each view tells the story it exists to tell. Multiple refs,
  space-separated.
- `hidden: a b` — progressively reveal one layout. Keep the node, edge and
  position declarations the same in each view. Hidden nodes, their contents,
  and edges to or from them are invisible but keep their solved positions.
- `records: shown` / `records: hidden` — the bridges render when
  declared (below); `hidden` suppresses the derived chips on this view
  even where nodes carry `records:` (for views whose label crowding the
  chips worsen — the chip design is under review, 2026-09-20).
- `records: shown` — render the runtime→record **bridges** (ADR-005):
  one synthetic edge per recorded node, orange, solid, headless (the
  persistence axis states no call and no pointer; the pointer is the
  data-model view's FK→PK argument). Record nodes auto-include.
  `records:` itself stays a model attribute; the bridge is its
  rendering.

**Node selection:**

```
select { nodes: id1 id2 parent_id }
```

Selecting a parent automatically includes all its children. To show a parent
as an opaque box:

```
select {
  nodes: id1 parent_id
  collapse: parent_id
}
```

**Edge selection:**

```
edges: type api type stream    // include edges of these types
edges: id1 -> id2              // include this specific edge
```

Without `edges:`, no edges are shown.

**Positions:**

Omit the positions block entirely and ggarch auto-lays-out the view:
columns follow topological depth along the selected edges (main flow
left-to-right), branch targets stack in their column, and edges between
containers' children drive the containers' placement. Auto-layout is for
views where any coherent arrangement would do; where the arrangement IS
the argument, declare it -- constraints compose, and you cannot
over-constrain (the solver will error). Common patterns:

```
// Horizontal chain
a left-of b gap: 60
a align-middle b
b left-of c gap: 60
b align-middle c

// Satellite (thing above and below a central node)
cloud above hub gap: 40
cloud align-centre hub
db    below hub  gap: 40
db    align-centre hub

// Fan (spread a list evenly around a central node)
fan [x y z] right-of hub gap: 60

// Tree silhouette (kind tries, ADR-011 §2): root at the apex, each
// rank on one row, children row-packed on the rank below, every
// parent CENTRED over its children. The declared idiom: bracket the
// parent horizontally between its two children at EQUAL gaps -- with
// `sizing: uniform` the parent's centre then lands exactly on the
// children's midpoint. Apply the bracket at every rank:

child_a below root gap: 60
child_b below root gap: 60
child_a left-of child_b gap: 100    // the row
child_a left-of root gap: 100       // the bracket
root left-of child_b gap: 100       // (equal gaps = exact centring)

// Container children ordered left to right
container_id direction: right

// Centre a vertical stack as a group, without extra height unless constraints need it.
stack_id direction: down

// Size constraints
a same-width b
a min-width: 160
```

The tree recipe's silhouette to avoid is the right-spine ladder (each
child hanging left of a descending spine): the hierarchy then reads
right-to-left against the reading direction and the root has no apex.
Synthesis does NOT own the tree silhouette -- the synthesized twin of
the relation trie is the same ladder rotated horizontal, with a leaf
clipped off-canvas -- so a taxonomy whose shape is its argument
declares these positions.

For a FLAT star (one root, N leaves on one rank — the
Types-of-relation trie), skip the brackets: `fan [leaf1 leaf2 ...]
below root gap: 60 spacing: 200` chains the row AND centres it on the
root's exact cx (the even-N fan constrains
`(cx_left + cx_right) == 2 * cx(root)`). Do NOT declare
`routing: orthogonal` on a taxonomy view: the is-a edge should be a
direct diagonal — orthogonal routing bends every connector into an L,
which wastes space and hides the tree shape.

`gap:` is a floor -- the solver expands it if edge labels need more space.

**Solver rules to know:**

- The **first node in `select`** is anchored at (0, 0) — make it the
  intended top-left node of the layout.
- Leaf nodes hold their **natural (label-derived) size**; only
  `min-width` / `same-width` floors can raise it.
- **Label contract (0.25.4, ADR-002)**: labels ride the arrow (along
  the longest leg, above the line — the stroke is never cut). After
  the declared constraints solve, every labelled edge is measured and
  the solver reserves clearance only where the label would strike
  content: a word too wide for the leg, a label strip that would hit
  a node the stroke clears, or a strip crossing its container's wall.
  Declaring `left-of` / `above` between labelled endpoints still
  controls *where* clearance is taken. `gap:` is a floor for the
  widest word plus side padding; labels wrap to the leg, so short
  arrows get multi-line labels, never floating ones.


### 6. Write sequence views

A sequence view needs only one line:

```
sequence "View name" from "Model Name" {
  select { behaviour: "Behaviour name" }
}
```

Lifelines are generated from the participants of the selected behaviour. Their
order in the rendered diagram follows the order of first appearance in the
behaviour steps.

### 7. Write state views

A state view renders a behaviour as a state machine: unique step
participants become states, directed steps become transitions, and
`guard:` / `on:` label them. As with any behaviour, each step must
traverse an edge declared in `edges {}`.

Layout is automatic and layered: the main flow runs left-to-right by
topological depth, branch states stack below their entry column, and
back edges (returns to an earlier state) bow outside the machine. No
positions are declared for state views.

```
behaviour "executor" {
  idle    -> running: call "start"
  running -> idle:    return "stop" [guard: "clean", on: "stopped"]
  running -> error:   async "fail" [guard: "dirty"]
}

state "Executor" from "Model Name" {
  select { behaviour: "executor" }
}
```

Self steps (`a -> a: self "..."`) render as the state's INTERNAL
ACTIVITIES, UML-style: a divider under the state name, one activity
line per self step (the Secret lifecycle's `active` shows grant /
revoke, publish new revision, notify consumers). The split box a
reader sees IS this compartment — it carries meaning (things the
state does while it is the current state), not two states with the
same name.

---

## Annotations

### Box annotation

Draws a dashed (or solid) region around a set of nodes:

```
annotations {
  box [nodes: "id1 id2",
       label: "intent & persistence",
       style: "dashed", color: "#888"]
}
```

The box is layout-transparent: it does not affect constraint solving.
The canvas expands automatically to fit boxes that extend beyond node bounds.

**Colour** -- `color` is a colour, or `quiet`, a grouping line that is readable on both a
light page and a dark one (a single pale grey fades on white).

**Label typesetting** -- a grouping label is a different kind of text from a
node label. By default it takes the box colour and is upright. `label-style:
italic` sets it in italics, and `label-color` sets its colour: `text` is the
theme's readable secondary grey (dark in light mode, light in dark mode), so a
pale border (for a quiet grouping) does not make a pale label.

```
box [nodes: "a b", label: "What you declare", style: "solid", color: "#B4B4B4",
     label-color: "text", label-style: "italic"]
```

**Padding** -- `padding` sets uniform space (px) between the annotated nodes'
bounding rect and the box edge. Default is 10. Per-side overrides
`padding-top`, `padding-right`, `padding-bottom`, `padding-left` take
precedence over `padding` for their respective edges. Use per-side padding
when the box needs to extend further in one direction -- for example, wider
horizontally to cross container walls but tight vertically to avoid
overlapping sibling nodes.

**Label placement** -- `label-position` controls where the label appears.
Outside positions place it 14px clear of the box edge. Inside positions
reserve space within the box and place the label in that reserved strip.

| Value | Position |
|---|---|
| `top` | outside, above the box (default) |
| `bottom` | outside, below the box |
| `left` | outside, left of the box |
| `right` | outside, right of the box |
| `inside-top` | inside, strip at the top |
| `inside-bottom` | inside, strip at the bottom |

```
annotations {
  box [nodes: "dqlite1 dqlite2 dqlite3",
       label: "Raft replicaset (strongly consistent)",
       style: "dashed", color: "#888",
       padding: 30, label-position: inside-bottom]
}
```

`inside-bottom` is the right choice when the annotated nodes sit in a row
and the label should read as a caption for the whole region. `top` (the
default) works when there is clear space above the box. `bottom` works when
the label can live outside below the diagram content.

### Focus a node without dimming

`emphasize { nodes [..] }` and `path [..]` draw the named nodes loud and dim
everything else to 35%. To show which node a figure is about while keeping
its context fully readable, use `focus`: the named nodes get a bold label and
an outline one pixel heavier, and nothing is dimmed. It works in both themes
and in grayscale, and it names nodes nested in a selected container.

```
diagram "Storage pool in a deployment" from "Juju" {
  select { nodes: pool_model edges: type control }
  emphasize { focus [pool] }
}
```

### Legend annotation

Documents the visual grammar used in this view:

```
annotations {
  legend [position: "bottom-right",
          person: "operator",
          juju-software: "Juju process",
          external: "cloud / external",
          stream: "watch (async)",
          ipc: "hook command (local socket)"]
}
```

Keys are node types or edge types. Values are the human-readable label for
that entry. Include only entries a reader needs to decode the diagram
independently -- things the caption already covers can be left out.

---

## Abstraction relationships

A concrete node can declare that it realises an abstract node:

```
controller_pod [type: node, label: "Controller pod",
                abstracts: "controller"]
```

This means:
- Edges declared using `controller` are valid -- the validator treats them
  as covered by `controller_pod`.
- High-level views can use `controller`; deployment views use `controller_pod`.
- The model knows they are the same entity at different zoom levels.

Use `abstracts:` when you want both an overview view (showing the abstract
node) and a topology view (showing the concrete node); edges declared once
at either level stay valid in both.

---

## Instances

A view can stamp a declared type as N labelled copies. The copies are
full subtree stamps: an instance of a container renders with everything
inside it, and internal edges redraw per copy.

```
// Model -- declared once
unit_pod [type: node, label: "Unit pod", cardinality: one-per-unit] {
  unit_agent [type: juju-software, label: "Unit agent"]
  charm      [type: charm,         label: "Charm"]
}

// View -- stamped as two copies
select {
  nodes: controller unit_pod
  instances: unit_pod [
    { id: pg0,  label: "postgresql/0" },
    { id: pgb0, label: "pgbouncer/0" }
  ]
}
```

Each instance carries the archetype's type, lifecycle, `records:`, and
whole subtree; its label overrides the archetype label per copy. Stamped
child ids are `<instance>/<child path>` (e.g. `pg0/unit_agent`) --
positions and annotation boxes can reference them.

Model edges expand to the copies by **pairing**:

- **zip** (default): an edge between two archetype children is copied
  per instance, instance i wired to instance i -- the internal wiring
  that repeats verbatim in every copy.
- **fan**: an edge from outside the instanced subtree connects to every
  copy -- star wiring. `controller -> unit_pod` reaches both.
- **mesh** (`pairing: mesh`): an edge between copies -- every distinct
  pair, never a copy with itself:

  ```
  dqlite -> dqlite [type: stream, label: "Raft sync", pairing: mesh]
  ```

  Three instances render six arrows: every node talks to every other.
  This is the truth for peer sync -- Raft replication is full-mesh.

Multiple `instances:` clauses accumulate (one per instanced type).
Instances are view-local: they exist only in the view that declares
them; the model holds the type. Known gap: specific declared pairs
("only copy 1 to copy 2") cannot be expressed; view-level edges are
the answer if a real case appears.

---

## Diagrams in docs: placement and slideshows

How views compose into the docs (ADR-010; ratified with the reviewer
2026-09-23).

**Placement — the diagram is a preview on top of the text.** A
diagram (drawing + caption) sits at the TOP of its section, before
the prose — a visual redundancy the reader previews, the
GitHub-README pattern. Consequences:

- Captions must be self-sufficient (no lead-in paragraph frames the
  figure) and SHORT — the caption is the figure's voice, not a
  second prose pass. The Databag permissions budget: max ~25% of the
  narration you were tempted to write.
- Connective prose survives — as body text UNDER the figures.
- Source-path and symbol-name detail stays out of captions; it lives
  in the model's ground pointers and the catalogue, not user docs.

**Slideshows — the seed → mechanism → result grammar.** A diagram's
role in an argument is one of three: the SEED (the ERD/data model —
the records), the MECHANISM (the sequence — what turns intent into
records), the RESULT (the topology — the settled state), optionally
closed by a VERIFICATION beat (juju status: what you built is what
status projects). The composition law is **shared node identity**:
the sequence's actors ARE the topology's nodes; the records it
writes ARE the ERD's entities. A slideshow is one world observed at
three levels of abstraction.

- One diagram per beat → a plain embed (the placement rule above).
- Multiple beats in one spot → a `:slides:` carousel whose
  `:slide-captions:` carry the per-slide connection (the reviewer's
  bar: it must be obvious how consecutive slides relate).
- Slides are filled only when the argument needs them: a bootstrap
  pair is sequence → result (no ERD beat — bootstrap writes
  controller records, not the model-DB records the data model
  draws); a deploy quartet is seed → mechanism → result →
  verification.

**Section naming in the docs.** Entity reference pages carry layers
(structure / mechanism / records / lifecycle):

- Lifecycle sections are named for the event, entity-scoped (*Unit
  removal*, *Relation creation*); activity titles stay in the
  how-tos.
- Lifecycle content groups under an `<Entity> lifecycle` umbrella
  with event-named subsections — whenever the page carries lifecycle
  content, never an empty scaffold (the secret.md precedent).
- Title-announces-nesting is a default, not a law: keep the full
  explicit title when the section must stand alone in search/AI
  retrieval (*Hook execution guarantees* = h3 with its full name —
  the title text is the retrieval surface, the level carries the
  nesting).

---

## Sphinx extension

In `conf.py`:

```python
extensions = ["ggarch.sphinxcontrib_ggarch"]
```

In a Markdown (MyST) document:

````
```{ggarch}
:file: path/to/file.ggarch
:view: View name
:caption: Human-readable caption shown below the diagram.
:alt: Alt text for accessibility.
```
````

`:view:` works for diagram, sequence, and state views -- the directive
searches diagrams first, then sequences, then states. `:sequence:` is
kept as an alias. State views are not yet slideshow-capable.

**Slideshow** -- render multiple views as a carousel with prev/next navigation:

````
```{ggarch}
:file: path/to/file.ggarch
:slides: View one | View two | View three
:caption: A static label that frames the whole slideshow.
:slide-captions: Caption for slide 1. | Caption for slide 2. | Caption for slide 3.
:alt: Alt text for accessibility.
```
````

`:caption:` in slideshow mode is a static label rendered above the carousel --
it frames the whole story and stays constant as the reader navigates.
`:slide-captions:` supplies the per-slide text in the figcaption, updated on
each nav step. Both are optional independently. Views, sequences, and state
machines can be mixed freely in `:slides:`.

Options:

| Option | Effect |
|---|---|
| `:file:` | Path to `.ggarch` file, relative to the document |
| `:view:` | Name of any view to render (diagram, sequence, or state machine) |
| `:sequence:` | Alias for `:view:`; backwards compatible |
| `:slides:` | Pipe-separated view/sequence/state names for a slideshow |
| `:caption:` | Single diagram: figure caption. Slideshow: static label above carousel. |
| `:slide-captions:` | Pipe-separated per-slide captions; updated on navigation |
| `:alt:` | Alt text |
| `:no-legend:` | Suppress the HTML legend strip |

The extension caches rendered SVGs by hashing the source file content, view
name, theme, and ggarch version. After changing renderer Python code, bump
`__version__` in `src/ggarch/__init__.py` and run:

```bash
rm -f _build/_images/ggarch-*.svg && make rebuild-ggarch
```

---

## Editing workflow

**Validate without rendering:**

```bash
ggarch check my-system.ggarch
```

This runs the parser and validator and reports any errors: unknown node ids,
duplicate ids, edges referencing non-existent nodes, and constraint
conflicts.

**Render a single view to SVG:**

```bash
ggarch render my-system.ggarch "View name" --out view.svg
ggarch render my-system.ggarch "View name" --out view-dark.svg --dark
```

**Render all views programmatically:**

```python
from ggarch import parse, validate, solve, route, render
from ggarch.sequence_renderer import render_sequence

f = parse(open("my-system.ggarch").read())
validate(f)
for d in f.diagrams:
    m = f.get_model(d.model_name)
    svg = render(route(solve(d, m), m, d.select), m, d)
    open(f"{d.name}.svg", "w").write(svg)
for s in f.sequences:
    svg = render_sequence(s, f.get_model(s.model_name))
    open(f"{s.name}.svg", "w").write(svg)
```

**Live preview with Sphinx:**

```bash
make run    # from the docs directory
# http://127.0.0.1:8000/
```

The server rebuilds on every `.ggarch` or `.md` save.

---

## Common patterns

### Collapse one half, expand the other

```
diagram "Unit focus" from "My system" {
  select {
    nodes: controller_pod unit_pod
    collapse: controller_pod   // opaque box, context only
  }
  positions {
    controller_pod left-of unit_pod  gap: 80
    controller_pod align-middle unit_pod
    unit_pod direction: right
  }
}
```

### Show different zoom levels of the same entity

Declare the abstract node in the model. Mark the concrete node with
`abstracts:`. Use the abstract id in overview views; the concrete id in
topology views:

```
// Model
controller     [type: juju-software, label: "Controller"]
controller_pod [type: node, label: "Controller pod",
                abstracts: "controller"]

// High-level view
select { nodes: user client controller agents }

// Detailed view
select { nodes: controller_pod unit_pod }
```

### Multiple units as instances

Declare one type node. In a view, stamp it as N labelled copies (see
**Instances** above):

```
// Model
unit_pod [type: node, label: "Unit pod", cardinality: one-per-unit]

// View
select {
  nodes: controller unit_pod
  instances: unit_pod [
    { id: pg0,  label: "postgresql/0" },
    { id: pgb0, label: "pgbouncer/0" }
  ]
}
```

### Scope chips (provenance tags)

Add `scope: "label"` to a node. A small colored pill appears at the
bottom-right corner:

```
capp1 [type: charm, label: "app 1", scope: "cloud1/model1"]
```

Color is derived deterministically from the scope string. Useful for showing
that nodes belong to different models or clouds in the same diagram.

---

## Troubleshooting

**"Unknown node id"** -- the id used in an edge or view does not match any
node declared in the model. Check for typos; ids are case-sensitive.

**"Duplicate id"** -- two nodes share the same id. Each id must be unique
within a model.

**"fk field ... originates N data edges; exactly 1 expected"** -- a
record's `fk:` column has no line (N=0: the pointer is hidden) or
several (N>1: one column cannot have two FK targets). Every FK column
is drawn exactly once; see **Data model views** above.

**"data edge ... starts at field ... not marked fk"** -- a data edge is
anchored at a plain field, asserting a pointer with no storage. Mark
the column `fk: true`, or anchor the edge at the node (unqualified) if
no column stores it.

**Constraint conflict / solver error** -- two position constraints contradict
each other (e.g. `a left-of b` and `b left-of a` with no room to satisfy
both). Remove one or increase the gap.

**Stale SVG in Sphinx** -- after changing renderer Python code, the cache may
serve the old output. Run `rm -f _build/_images/ggarch-*.svg && make
rebuild-ggarch`.

**Edge not showing** -- check that the edge's type is included in the view's
`select { edges: type X }` filter. Edges are opt-in per view.

**Children not showing** -- if the parent node appears in the select but its
children don't, the parent defaults to expanded. If it's collapsed, add
`collapse: parent_id` to the select. If it should be expanded, ensure the
children's types and the edges between them are also selected.
