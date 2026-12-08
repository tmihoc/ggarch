"""ggarch SVG renderer.

Renders a RoutedLayout into two SVG strings: one for light mode, one for dark.

SVG structure per diagram:
  <svg viewBox="…" xmlns="…">
    <defs>                    <!-- arrowhead markers -->
    </defs>
    <g class="ggarch-nodes">
      <!-- containers first (background), then leaves -->
    </g>
    <g class="ggarch-edges">
      <!-- polylines with arrowheads -->
    </g>
    <g class="ggarch-annotations">
      <!-- box / callout / separator overlays -->
    </g>
  </svg>

We use drawsvg for SVG generation. All user-supplied strings are escaped via
drawsvg's own XML escaping before being written into text elements.
"""
from __future__ import annotations

import math
import re
import zlib
from dataclasses import dataclass, replace
from typing import Sequence

import drawsvg as dw

from ggarch.layout import (CHAR_WIDTH, FONT_SIZE, PADDING_X, Rect,
                           SolvedLayout, SolvedNode)
from ggarch.model import (
    AnnotationBadge,
    AnnotationBox,
    AnnotationCallout,
    AnnotationLegend,
    AnnotationSeparator,
    DiagramView,
    Model,
)
from ggarch.presets import (
    EdgeStyle,
    NodeStyle,
    get_preset,
    resolve_edge_style,
    resolve_style,
)
from ggarch.router import RoutedEdge, RoutedLayout


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MARGIN          = 20    # px — white-space margin around the diagram

# Along-path edge labels (ADR-002) and strips (ADR-003) — shared
# geometry: the single source of measurement lives in ggarch.geometry
# (label_geometry precedent), imported by the solver, router and the
# geometry audit. Re-exported here for existing importers.
from ggarch.geometry import (  # noqa: E402 — re-export
    ANNOTATION_FONT,
    ann_label_text_rect,
    choose_annotation_position,
    LABEL_CHAR_W,
    LABEL_CLEARANCE,
    LABEL_DESCENT,
    LABEL_FONT,
    LABEL_FONT_SIZE,
    LABEL_LINE_H,
    LABEL_SIDE_PAD,
    LabelGeometry,
    Strip,
    ANN_LABEL_LINE_H,
    ann_band_h,
    _chord_normal,
    label_geometry,
    rects_overlap,
    strip_for_edge,
    wrap_label_lines,
)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def _strip_zero_dy(svg: str) -> str:
    """drawsvg wraps textPath text in `<tspan dy="0em">`. The dy
    attribute is what renderers disagree on over rotated textPath
    glyphs (Chrome slides the line along the path) — harmless at zero,
    but there is no reason to emit it at all. Unwrapping leaves the
    plain text inside the textPath: maximally renderer-compatible
    (review round 4, the half-printed label class)."""
    return re.sub(r'<tspan dy="0(?:\.0+)?em">([^<]*)</tspan>', r"\1", svg)


# Legend sizing constants — kept here so render() can use them before drawing.
_LEGEND_W   = 200
_LEGEND_PAD = 10
_LEGEND_ROW = 22
_LEGEND_GAP = 16   # px gap between diagram edge and legend box


def _legend_items(
    layout: SolvedLayout,
    edges: list,
    ctx: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Return (node_types, edge_types) actually present in the view.
    ctx: the view's context set — those nodes report as context-record,
    so the legend keeps saying which boxes another page describes."""
    seen_node: list[str] = []
    def _collect(nodes):
        for n in nodes:
            t = "context-record" if ctx and n.id in ctx else n.type
            if t not in seen_node and t not in ("default",):
                seen_node.append(t)
            _collect(n.children)
    _collect(layout.nodes)
    seen_edge: list[str] = []
    for e in edges:
        if e.edge_type not in seen_edge and e.edge_type != "default":
            seen_edge.append(e.edge_type)
    return seen_node, seen_edge


def _legend_dims(node_types: list[str], edge_types: list[str]) -> tuple[float, float]:
    rows = len(node_types) + len(edge_types)
    return _LEGEND_W, _LEGEND_PAD * 2 + rows * _LEGEND_ROW




def _member_box(layout, node_id):
    n = layout.find(node_id)
    if n is None:
        return None
    r = n.rect
    return (r.x, r.y, r.x + r.w, r.y + r.h)


def _contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[2] >= inner[2] and outer[3] >= inner[3])


def _resolve_annotation_labels(view, layout, routed) -> dict:
    """Engine-chosen annotation label placement + along-leg shifts.

    Returns {annotation index: chosen position}. Two passes:

    1. Placement: an annotation whose label_position is the DEFAULT
       gets the first preference side whose text rect clashes with no
       riding edge label (the inside-bottom band reads as the
       abstraction over everything above it; the top band sat in the
       corridors edges ride). A declared position is the author's word.
    2. Shift: an edge label still clashing with any annotation's text
       rect slides ALONG its longest leg (ADR-002: the label follows
       the arrow — the arrow is unchanged, only where along it the
       label sits) to the first anchor that is clear of every
       annotation text rect and every other edge label. The strip is
       rebuilt at the chosen anchor, so the renderer and the audit
       measure the shifted truth.
    """
    def _member_boxes(ann):
        boxes = []
        for nid in ann.nodes:
            n = layout.find(nid)
            if n is not None:
                r = n.rect
                boxes.append((r.x, r.y, r.x + r.w, r.y + r.h))
        return boxes

    label_rects = [e.strip.label for e in routed.edges
                   if e.strip is not None and e.strip.label is not None]
    positions: dict = {}
    for i, ann in enumerate(view.annotations):
        if not hasattr(ann, "nodes"):
            continue
        boxes = _member_boxes(ann)
        positions[i] = choose_annotation_position(ann, boxes, label_rects)

    text_rects = []
    for i, ann in enumerate(view.annotations):
        if not hasattr(ann, "nodes"):
            continue
        tr = ann_label_text_rect(ann, _member_boxes(ann), positions[i])
        if tr is not None:
            text_rects.append(tr)

    # Node rects join the shift targets: a label riding its fan face
    # may graze a NEIGHBOURING container's box (measured: app3's
    # east-face arrow's label grazed the app2 pod) — the label slides
    # along the leg clear of every node before the face yields.
    node_boxes = []
    stack = list(layout.nodes)
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        r = n.rect
        node_boxes.append((r.x, r.y, r.x + r.w, r.y + r.h))
    exempt_pairs = set()
    for e in routed.edges:
        exempt_pairs.add((e.source_id, e.target_id))

    from ggarch.router import ROUTE_STROKE_W, LABEL_SHIFT_FRACS
    for e in routed.edges:
        if e.strip is None or not e.strip.label:
            continue
        clashing = any(rects_overlap(e.strip.label, tr)
                       for tr in text_rects)
        if not clashing:
            # A label clashing ANOTHER edge's label shifts too — the
            # labels-NEVER-overlap law (2026-09-21) owns this trigger,
            # not just annotation text. The candidate loop below only
            # accepts fracs clear of every other label, so a shift
            # never CREATES a clash; earlier edges' strips are
            # respected as-is (a pair resolves by moving the later
            # edge's label, declaration order = route order).
            clashing = any(
                o is not e.strip and o.label is not None
                and rects_overlap(e.strip.label, o.label)
                for o in (x.strip for x in routed.edges))
        if not clashing:
            # A label grazing a NODE box shifts too — but only when the
            # edge's endpoints are NOT inside that node (a label over
            # its own container is by design).
            src_box = _member_box(layout, e.source_id)
            tgt_box = _member_box(layout, e.target_id)
            clashing = any(
                rects_overlap(e.strip.label, nb)
                for nb in node_boxes
                if not (src_box and _contains(src_box, nb))
                and not (tgt_box and _contains(tgt_box, nb))
                # A label over the endpoint's own CONTAINER is by
                # design (the bowed corridor pair's labels live inside
                # the wrapping box) — exempt ancestors of the members.
                and not (src_box and _contains(nb, src_box))
                and not (tgt_box and _contains(nb, tgt_box)))
        if not clashing:
            continue
        pts = [(p.x, p.y) for p in e.points]
        owner = f"{e.source_id}->{e.target_id}"
        for frac in LABEL_SHIFT_FRACS:
            cand = strip_for_edge(pts, ROUTE_STROKE_W, e.arrow,
                                  e.label, frac, owner=owner, bow=e.bow)
            if cand.label is None:
                break
            src_box = _member_box(layout, e.source_id)
            tgt_box = _member_box(layout, e.target_id)
            if (any(rects_overlap(cand.label, tr) for tr in text_rects)
                    or any(rects_overlap(cand.label, nb)
                           for nb in node_boxes
                           if not (src_box and nb != src_box
                                   and _contains(src_box, nb))
                           and not (tgt_box and nb != tgt_box
                                    and _contains(tgt_box, nb))
                           and not (src_box and _contains(nb, src_box))
                           and not (tgt_box and _contains(nb, tgt_box)))
                    or any(o is not e.strip and o.label is not None
                           and rects_overlap(cand.label, o.label)
                           for o in (x.strip for x in routed.edges)
                           if o is not None)):
                continue
            e.strip = cand
            e.label_anchor = frac
            break
    return positions


def render(
    routed: RoutedLayout,
    model: Model,
    view: DiagramView,
    dark: bool = False,
    skip_legend: bool = False,
    salience_mode: str = "dim",
) -> str:
    """Render a RoutedLayout to an SVG string.

    skip_legend: when True, AnnotationLegend annotations are omitted from the
    SVG and no gutter is reserved.  Used by the Sphinx extension, which renders
    the legend as HTML below the image instead.
    """
    preset = get_preset(model.style.extends)
    node_styles = resolve_style(model.style, dark=dark)
    edge_styles = resolve_edge_style(model.style, dark=dark)
    layout = routed.layout
    bounds = layout.bounds
    _clear_end_label_spots()
    salience = _emphasize_state(view, layout)
    if salience:
        salience = dict(salience, mode=salience_mode)

    # Chosen annotation positions + along-leg label shifts FIRST: the
    # canvas expansion, the strips the canvas loop measures and the
    # drawing all consume them.
    ann_positions = _resolve_annotation_labels(view, layout, routed)

    # Detect legend annotations and reserve gutter space (unless suppressed).
    legend_anns = [a for a in view.annotations if isinstance(a, AnnotationLegend)]
    right_extra = left_extra = top_extra = bottom_extra = 0.0
    if not skip_legend:
        ctx = set(getattr(view.select, "context_nodes", []) or [])
        for ann in legend_anns:
            node_types, edge_types = _legend_items(layout, routed.edges, ctx)
            if not node_types and not edge_types:
                continue
            lw, lh = _legend_dims(node_types, edge_types)
            gutter = lw + _LEGEND_GAP * 2
            if ann.position in ("top-right", "bottom-right"):
                right_extra = max(right_extra, gutter)
            else:
                left_extra = max(left_extra, gutter)

    vw = bounds.w + MARGIN * 2 + right_extra + left_extra
    vh = bounds.h + MARGIN * 2 + top_extra + bottom_extra
    ox = MARGIN - bounds.x + left_extra
    oy = MARGIN - bounds.y + top_extra

    # Routed edges extend past the node bounds — a U runs below the
    # bottom row, a corridor-shifted leg beside its column, a label
    # rides above the stroke. Include every routed point and label
    # extent, or the canvas clips them (2026-09-19 review: the
    # primary->lease U lost its bottom to the viewport). The extent is
    # the MINIMUM above/left-bounds coordinate, taken once — the
    # branch below is per-point MAX (idempotent), but the above/left
    # shifts were per-point ADDITIVE: every corridor corner above the
    # bounds re-added its full distance, inflating the canvas by
    # (#points x depth) — the Databag permissions view carried a
    # ~250px empty band at the top (reviewer round 25, measured
    # oy=275 vs the needed ~96).
    min_px = min((p.x for e in routed.edges for p in e.points),
                 default=bounds.x)
    min_py = min((p.y for e in routed.edges for p in e.points),
                 default=bounds.y)
    if min_px < bounds.x:
        expand = bounds.x - min_px
        vw += expand; ox += expand
    if min_py < bounds.y:
        expand = bounds.y - min_py
        vh += expand; oy += expand
    for e in routed.edges:
        for p in e.points:
            if p.x > bounds.x + bounds.w:
                vw = max(vw, p.x - bounds.x + MARGIN + left_extra)
            if p.y > bounds.y + bounds.h:
                vh = max(vh, p.y - bounds.y + MARGIN + top_extra)
    label_xs = [e.strip.label[0] for e in routed.edges
                if e.strip is not None and e.strip.label is not None]
    label_ys = [e.strip.label[1] for e in routed.edges
                if e.strip is not None and e.strip.label is not None]
    if label_xs and min(label_xs) < bounds.x:
        expand = bounds.x - min(label_xs)
        vw += expand; ox += expand
    if label_ys and min(label_ys) < bounds.y:
        expand = bounds.y - min(label_ys)
        vh += expand; oy += expand
    for e in routed.edges:
        if e.strip is not None and e.strip.label is not None:
            lx2, ly2 = e.strip.label[2], e.strip.label[3]
            if lx2 > bounds.x + bounds.w:
                vw = max(vw, lx2 - bounds.x + MARGIN + left_extra)
            if ly2 > bounds.y + bounds.h:
                vh = max(vh, ly2 - bounds.y + MARGIN + top_extra)

    # Expand canvas so annotation boxes that extend beyond node bounds are not clipped.
    for ann in view.annotations:
        if not isinstance(ann, AnnotationBox):
            continue
        br = _nodes_bounding_rect(ann.nodes, layout)
        if br is None:
            continue
        pad = ann.padding if hasattr(ann, 'padding') else 10
        idx = view.annotations.index(ann) if hasattr(view, 'annotations') else -1
        pos = (ann_positions.get(idx) if idx in ann_positions
               else (ann.label_position
                     if hasattr(ann, 'label_position') else 'top'))
        LABEL_H = ann_band_h(ann.label)
        pt = (ann.padding_top    if hasattr(ann, 'padding_top')    and ann.padding_top    is not None else pad)
        pr = (ann.padding_right  if hasattr(ann, 'padding_right')  and ann.padding_right  is not None else pad)
        pb = (ann.padding_bottom if hasattr(ann, 'padding_bottom') and ann.padding_bottom is not None else pad)
        pl = (ann.padding_left   if hasattr(ann, 'padding_left')   and ann.padding_left   is not None else pad)
        if pos == 'inside-bottom': pb += LABEL_H
        if pos == 'inside-top':    pt += LABEL_H
        box_x1 = br.x - pl
        box_y1 = br.y - pt
        box_x2 = br.x + br.w + pr
        box_y2 = br.y + br.h + pb
        # A label OUTSIDE the box (position top/bottom/left/right) renders
        # past the box border: reserve its extent too, or the label is
        # clipped by the canvas edge and the box reads as unlabelled
        # (review round 4: the CMR offering-model label sat at y=-4).
        if pos == 'top':           box_y1 -= LABEL_H
        if pos == 'bottom':        box_y2 += LABEL_H
        if pos == 'left':          box_x1 -= LABEL_H
        if pos == 'right':         box_x2 += LABEL_H
        # Convert to SVG space and check overflow. The far-edge checks
        # MUST use the post-shift origin: the near-edge branches below
        # mutate ox/oy, and measuring x2/y2 against the pre-shift
        # offset under-reserves exactly by the shift (measured: the HA
        # annotation's bottom was reserved at oy=20 and drawn at
        # oy=44 — 4px past the canvas).
        svg_x1 = box_x1 + ox
        svg_y1 = box_y1 + oy
        if svg_x1 < 0:
            # Expand past zero AND leave the white-space margin — a box
            # landing exactly at the canvas edge reads as clipped (the
            # HA replicaset annotation sat flush against the frame).
            expand = -svg_x1 + MARGIN
            ox += expand; vw += expand
        if svg_y1 < 0:
            expand = -svg_y1 + MARGIN
            oy += expand; vh += expand
        svg_x2 = box_x2 + ox
        svg_y2 = box_y2 + oy
        if svg_x2 > vw:
            vw = svg_x2 + MARGIN
        if svg_y2 > vh:
            vh = svg_y2 + MARGIN

    bg = "#1E1E2E" if dark else "#FFFFFF"
    global _canvas_bg
    _canvas_bg = bg
    drawing = dw.Drawing(vw, vh, origin=(0, 0))
    # The children's-book scale (view select `zoom: N`): a pure root
    # transform via pixel_scale — every unit (fonts, boxes, strokes)
    # grows together and nothing is re-measured, so the router's
    # corridor and clash invariants hold unchanged. Applied before the
    # first append; the background covers the full scaled canvas.
    zoom = getattr(view.select, "zoom", 1.0) or 1.0
    if zoom != 1.0:
        drawing.set_pixel_scale(zoom)
    # No canvas background: the page shows through in both modes.
    _add_arrowhead_defs(drawing, dark, edge_styles)

    nodes_g = dw.Group(id="ggarch-nodes")
    edges_g = dw.Group(id="ggarch-edges")
    ann_g   = dw.Group(id="ggarch-annotations")
    hidden = set(view.select.hidden_nodes)
    if hidden:
        # A hidden container also hides edges to any of its descendants.
        pending = list(layout.nodes)
        while pending:
            node = pending.pop()
            if node.id in hidden:
                hidden.update(child.id for child in node.children)
            pending.extend(node.children)
    _render_nodes(nodes_g, layout.nodes, node_styles, ox, oy, view, dark, model,
                  salience=salience)
    for edge in routed.edges:
        _render_edge(edges_g, edge, edge_styles, ox, oy, salience=salience,
                     hidden=hidden,
                     layout=layout)

    for i, ann in enumerate(view.annotations):
        if skip_legend and isinstance(ann, AnnotationLegend):
            continue
        _render_annotation(ann_g, ann, layout, ox, oy, dark, node_styles,
                           edge_styles, routed.edges, vw=vw, vh=vh,
                           ann_positions=ann_positions, view_index=i)

    drawing.append(nodes_g)
    drawing.append(edges_g)
    drawing.append(ann_g)

    return _strip_zero_dy(drawing.as_svg())


# ---------------------------------------------------------------------------
# Arrowhead markers
# ---------------------------------------------------------------------------

def _add_arrowhead_defs(
    drawing: dw.Drawing,
    dark: bool,
    edge_styles: dict[str, EdgeStyle],
) -> None:
    arrow_color = "#AAAAAA" if dark else "#555555"
    s = edge_styles["default"].arrowhead_size
    # refX=s places the tip of the triangle (at x=s) on the path endpoint.
    # refY=s/2 centres the triangle vertically on the path.
    marker = dw.Marker(0, 0, s, s, scale=1, orient="auto", id="arrow",
                       refX=s, refY=s / 2)
    marker.append(dw.Lines(
        0, 0,
        s, s / 2,
        0, s,
        fill=arrow_color,
        close=True,
    ))
    drawing.append_def(marker)
    # Two-way arrows (arrow: both): the start tip must point INTO the
    # source — auto-start-reverse mirrors the orientation at the
    # path's start, so the two tips face each other (review round 2:
    # both tips pointed the same way along the path).
    marker_rev = dw.Marker(0, 0, s, s, scale=1,
                           orient="auto-start-reverse", id="arrow-start",
                           refX=s, refY=s / 2)
    marker_rev.append(dw.Lines(
        0, 0,
        s, s / 2,
        0, s,
        fill=arrow_color,
        close=True,
    ))
    drawing.append_def(marker_rev)
    # ADR-004: the open head — fire-and-forget (no commitment). Same
    # size and neutral colour as the filled head; the SHAPE is the
    # commitment channel.
    marker_open = dw.Marker(0, 0, s, s, scale=1, orient="auto",
                            id="arrow-open", refX=s, refY=s / 2)
    marker_open.append(dw.Lines(
        0, 0,
        s, s / 2,
        0, s,
        fill="none", stroke=arrow_color, stroke_width=1.5, close=False,
    ))
    drawing.append_def(marker_open)
    marker_open_rev = dw.Marker(0, 0, s, s, scale=1,
                                orient="auto-start-reverse",
                                id="arrow-open-start", refX=s, refY=s / 2)
    marker_open_rev.append(dw.Lines(
        0, 0,
        s, s / 2,
        0, s,
        fill="none", stroke=arrow_color, stroke_width=1.5, close=False,
    ))
    drawing.append_def(marker_open_rev)
    # ADR-011: the hollow triangle — the generalization (is-a) head.
    # CLOSED outline, background-filled so the stroke passing under the
    # head stays occluded (the standard UML reading); same neutral
    # colour and size as the other heads — the FILL is the only
    # difference from the filled head, the CLOSURE the only difference
    # from the open one.
    bg = "#1E1E2E" if dark else "#FFFFFF"
    marker_hollow = dw.Marker(0, 0, s, s, scale=1, orient="auto",
                              id="arrow-hollow", refX=s, refY=s / 2)
    marker_hollow.append(dw.Lines(
        0, 0,
        s, s / 2,
        0, s,
        fill=bg, stroke=arrow_color, stroke_width=1.5, close=True,
    ))
    drawing.append_def(marker_hollow)
    marker_hollow_rev = dw.Marker(0, 0, s, s, scale=1,
                                  orient="auto-start-reverse",
                                  id="arrow-hollow-start", refX=s, refY=s / 2)
    marker_hollow_rev.append(dw.Lines(
        0, 0,
        s, s / 2,
        0, s,
        fill=bg, stroke=arrow_color, stroke_width=1.5, close=True,
    ))
    drawing.append_def(marker_hollow_rev)


# ---------------------------------------------------------------------------
# Node rendering
# ---------------------------------------------------------------------------

def _render_nodes(
    g: dw.Group,
    nodes: list[SolvedNode],
    node_styles: dict[str, NodeStyle],
    ox: float,
    oy: float,
    view: DiagramView,
    dark: bool = False,
    model=None,
    salience: dict | None = None,
) -> None:
    hidden = set(getattr(view.select, "hidden_nodes", []) or [])
    ctx = set(getattr(view.select, "context_nodes", []) or [])
    def _draw(g_, node):
        if node.id in hidden:
            # Keep the solved slot and every rendered detail at zero opacity.
            quiet = dw.Group(opacity="0")
            g_.append(quiet)
            g_ = quiet
        # "context: a b" — the type override is view-relative, so it is
        # applied to the solved node the renderer sees, where every
        # downstream decision (style lookup, the record badge rule)
        # reads node.type. The model keeps its own, page-agnostic type.
        if node.id in ctx and node.type != "context-record":
            node = replace(node, type="context-record")
        _render_node(g_, node, node_styles, ox, oy, view, dark,
                     model, salience=salience)
    for node in nodes:
        if node.children:
            _draw(g, node)
    for node in nodes:
        if not node.children:
            _draw(g, node)


# ---------------------------------------------------------------------------
# The salience channel (ADR-004 fourth variable; SPEC "Design item:
# the salience channel")
# ---------------------------------------------------------------------------

SALIENCE_DIM_OPACITY = 0.35  # the shared dim factor (stack model)
# The override arm (ratification A/B): the remainder keeps full
# opacity but loses colour (grayscale) — meaning survives only in the
# emphasized subgraph and the legend.
SALIENCE_OVERRIDE_FILTER = "grayscale(1)"


def _emphasize_state(view: DiagramView, layout: SolvedLayout) -> dict:
    """The emphasized subgraph, derived from the view's declared
    emphasis. Direction-agnostic on edges (emphasis highlights the
    connection); upward-closed on nodes (a container stays loud if any
    descendant is on the path — the path's context keeps its frame).
    Returns {} when the view declares no emphasis: every consumer's
    fast path, zero change to un-emphasized views."""
    if not view.emphasize_path and not view.emphasize_nodes:
        return {}
    declared = set(view.emphasize_path) | set(view.emphasize_nodes)

    # The emphasized subgraph is INDUCED on the declared loud nodes:
    # loud_ids = declared nodes plus all their descendants; an edge is
    # loud when BOTH endpoints are loud (a loud container's anatomy
    # stays loud; a boundary arrow to the dimmed outside dims). The
    # path declaration is the adjacency-checked way to name loud
    # nodes; `nodes` names fan members and siblings the chain cannot
    # visit (the apps are parallel, not sequential).
    loud_ids = set(declared)
    stack = list(layout.nodes)
    while stack:
        n = stack.pop()
        if n.id in loud_ids:
            for c in n.children:
                if c.id not in loud_ids:
                    loud_ids.add(c.id)
                stack.append(c)
        else:
            stack.extend(n.children)

    def _loud_subtree(n) -> bool:
        if n.id in loud_ids:
            return True
        return any(_loud_subtree(c) for c in n.children)

    return {"loud_ids": loud_ids, "subtree_loud": _loud_subtree}


def _is_emphasized_edge(edge, salience: dict) -> bool:
    if not salience:
        return False
    return (edge.source_id in salience["loud_ids"]
            and edge.target_id in salience["loud_ids"])


def _is_emphasized_node(node, salience: dict) -> bool:
    if not salience:
        return True  # no emphasis declared: everything renders normal
    return salience["subtree_loud"](node)


def _render_node(
    g: dw.Group,
    node: SolvedNode,
    node_styles: dict[str, NodeStyle],
    ox: float,
    oy: float,
    view: DiagramView,
    dark: bool = False,
    model=None,
    salience: dict | None = None,
) -> None:
    style = node_styles.get(node.type, node_styles.get("default", NodeStyle()))
    r = node.rect
    x, y, w, h = r.x + ox, r.y + oy, r.w, r.h
    has_children = bool(node.children)
    # Salience dim (stack model): a node outside the emphasized
    # subgraph renders into its own group at the shared dim factor —
    # walls, label and chips dim together. Nodes on the path (or
    # containing it) stay loud. No emphasis declared: zero change.
    if salience and not _is_emphasized_node(node, salience):
        if salience.get("mode") == "override":
            dim_g = dw.Group(filter=SALIENCE_OVERRIDE_FILTER)
        else:
            dim_g = dw.Group(opacity=SALIENCE_DIM_OPACITY)
        g.append(dim_g)
        g = dim_g
    if node.url:
        escaped = node.url.replace("&", "&amp;").replace('"', "&quot;")
        g.append(dw.Raw(f'<a href="{escaped}" target="_blank">'))
        _render_node_content(g, node, node_styles, ox, oy, view, dark,
                             style, x, y, w, h, has_children,
                             model, salience=salience)
        g.append(dw.Raw("</a>"))
    else:
        _render_node_content(g, node, node_styles, ox, oy, view, dark,
                             style, x, y, w, h, has_children,
                             model, salience=salience)


def _render_node_content(
    g: dw.Group,
    node: SolvedNode,
    node_styles: dict[str, NodeStyle],
    ox: float,
    oy: float,
    view: DiagramView,
    dark: bool,
    style: NodeStyle,
    x: float,
    y: float,
    w: float,
    h: float,
    has_children: bool,
    model=None,
    salience: dict | None = None,
) -> None:
    """Render the visual content of a node (shape, children, badge) into g."""
    collective = str(node.properties.get("collective", "") or "")
    if collective:
        # The plurality mark (SPEC "collective nodes", built for the
        # tutorial reveal, 2026-09-22): the node abstracts over the
        # instances of its base kind, so the renderer draws the
        # overlapping-rectangles stack behind the box — two layers
        # stepping up-right by 5px, same fill and stroke, the only
        # visible part the margins that read as MORE OF THE SAME.
        # Nodes whose views expand to `instances:` never take the
        # mark (the mark IS the non-individuated reading); the glyph
        # is a drawing-layer idiom: no anchor moves, no measurement
        # changes, the audit sees the same geometry.
        for depth in (10, 5):
            if style.fill != "none":
                g.append(dw.Rectangle(
                    x + depth, y - depth, w, h,
                    fill=style.fill,
                    stroke=style.stroke,
                    stroke_width=style.stroke_width,
                    rx=style.border_radius, ry=style.border_radius,
                ))
                continue
            # Unfilled boxes: a full back rectangle would show through
            # the front one, so mask the front box out of each layer.
            # The back layers share the front box's corner radius.
            pad = style.stroke_width / 2
            mask = dw.Mask()
            mask.append(dw.Rectangle(x - 40, y - 40, w + 80, h + 80,
                                     fill="white"))
            mask.append(dw.Rectangle(
                x - pad, y - pad, w + 2 * pad, h + 2 * pad, fill="black",
                rx=style.border_radius, ry=style.border_radius))
            g.append(dw.Rectangle(
                x + depth, y - depth, w, h, fill="none",
                stroke=style.stroke, stroke_width=style.stroke_width,
                rx=style.border_radius, ry=style.border_radius, mask=mask))
    if node.id in getattr(view, "focus_nodes", ()):
        # Focus without dimming: a heavier outline and a bold label. A light
        # page needs twice the extra weight: an orange outline one pixel
        # heavier than its neighbours stands out on a dark page but barely
        # on a white one.
        import dataclasses as _dc
        extra = 1 if dark else 2
        style = _dc.replace(style, stroke_width=style.stroke_width + extra,
                            font_weight="bold")
    if node.fields and node.type in ("record", "class"):
        _render_structured_node(g, node, style, x, y, w, h, dark)
    elif node.fields and any(f.port for f in node.fields):
        _render_ported_node(g, node, style, x, y, w, h, dark)
    elif style.shape == "person":
        _render_person(g, x, y, w, h, style, node.label)
    elif style.shape == "cylinder":
        _render_cylinder(g, x, y, w, h, style, node.label)
    else:
        _render_box(g, x, y, w, h, style, node.label, node.lifecycle,
                    is_container=has_children)
    if str(node.properties.get("deployed", "")).lower() == "true":
        _render_deployed_badge(g, x + w, y, style.stroke)
    if node.children:
        _render_nodes(g, node.children, node_styles, ox, oy, view, dark,
                      model, salience=salience)
    if node.cardinality:
        _render_cardinality_badge(g, x + w - 4, y + 4, node.cardinality)
    if style.badge and not (node.fields and node.type in ("record", "class")):
        # Structured records already carry the amber table identity in
        # their header strip; the badge is for the plain-box kinds.
        _render_kind_badge(g, x, y, style.badge)
    scope = node.properties.get("scope", "")
    if scope:
        _render_scope_chip(g, x, y, w, h, scope, dark)
    # ADR-005: chips derive and are upward-closed — a container whose
    # subtree records storage shows the derived chip (a pod is recorded
    # via its agents; hand-copying chips up, and its omission failure
    # mode, are abolished).
    records = node.records
    if not records:
        stack = list(node.children)
        while stack and not records:
            cur = stack.pop(0)
            records = cur.records
            stack.extend(cur.children)
    if records and not view.select.hide_records:
        text = _derived_records_chip(records, model)
        _render_records_chip(g, x, y, w, h, text, dark)


def _lifecycle_stroke_dash(lifecycle: str) -> str:
    return {"init": "6,3", "ephemeral": "2,2"}.get(lifecycle, "")


def _render_box(
    g: dw.Group,
    x: float, y: float, w: float, h: float,
    style: NodeStyle,
    label: str,
    lifecycle: str = "persistent",
    is_container: bool = False,
) -> None:
    from ggarch.layout import CONTAINER_PAD_TOP
    fill        = style.fill if style.fill != "none" else "none"
    stroke      = style.stroke
    stroke_dash = style.stroke_dash or _lifecycle_stroke_dash(lifecycle)
    stroke_width = style.stroke_width
    r           = style.border_radius

    rect_kwargs: dict = dict(
        fill=fill, stroke=stroke,
        stroke_width=stroke_width, rx=r, ry=r,
    )
    if stroke_dash:
        rect_kwargs["stroke_dasharray"] = stroke_dash
    g.append(dw.Rectangle(x, y, w, h, **rect_kwargs))

    # Shrink-to-fit (round 25, the metadata.md defect): a label whose
    # longest manual line measurably overflows the box drops font size
    # down to the LABEL_FLOOR floor — the box never grows.
    fs = _fit_label_font(label, w - 2 * PADDING_X, style.font_size)

    if is_container:
        label_y = y + CONTAINER_PAD_TOP / 2
        _render_label(g, x + w / 2, label_y, label, style, font_size=fs)
    else:
        _render_label(g, x + w / 2, y + h / 2, label, style, font_size=fs)


def _render_ported_node(
    g: dw.Group,
    node: SolvedNode,
    style: NodeStyle,
    x: float, y: float, w: float, h: float,
    dark: bool,
) -> None:
    """A node with ports: its box and label band, then each port as a small
    square centred on its side of the border (filled with the canvas colour,
    so it reads as a socket) with its label inside the node next to it."""
    from ggarch.layout import (PORT_LABEL_FONT, PORT_LABEL_GAP, PORT_SIZE,
                               port_center, port_label_y)
    rect = Rect(x, y, w, h)
    ports = [f for f in node.fields if f.port]
    stroke_dash = style.stroke_dash or _lifecycle_stroke_dash(node.lifecycle)
    box = dict(fill=style.fill if style.fill != "none" else "none",
               stroke=style.stroke, stroke_width=style.stroke_width,
               rx=style.border_radius, ry=style.border_radius)
    if stroke_dash:
        box["stroke_dasharray"] = stroke_dash
    g.append(dw.Rectangle(x, y, w, h, **box))
    fs = _fit_label_font(node.label, w - 2 * PADDING_X, style.font_size)
    _render_label(g, x + w / 2, port_label_y(rect, ports), node.label, style,
                  font_size=fs)
    bg = "#1E1E2E" if dark else "#FFFFFF"
    text = style.font_color or ("#CDD6F4" if dark else "#333333")
    half = PORT_SIZE / 2
    inset = half + PORT_LABEL_GAP
    for p in ports:
        cx, cy, side = port_center(rect, ports, p.id)
        g.append(dw.Rectangle(cx - half, cy - half, PORT_SIZE, PORT_SIZE,
                              fill=bg, stroke=style.stroke,
                              stroke_width=max(style.stroke_width, 1.5)))
        if side == "left":
            tx, ty, anchor = cx + inset, cy, "start"
        elif side == "right":
            tx, ty, anchor = cx - inset, cy, "end"
        elif side == "top":
            tx, ty, anchor = cx, cy + inset + PORT_LABEL_FONT / 2, "middle"
        else:
            tx, ty, anchor = cx, cy - inset - PORT_LABEL_FONT / 2, "middle"
        g.append(dw.Text(p.label, PORT_LABEL_FONT, tx, ty,
                         font_family=LABEL_FONT, fill=text,
                         text_anchor=anchor, dominant_baseline="central"))


def _render_structured_node(
    g: dw.Group,
    node: SolvedNode,
    style: NodeStyle,
    x: float, y: float, w: float, h: float,
    dark: bool,
) -> None:
    """Render a record (table) or class (compartment) node with named fields."""
    from ggarch.layout import FIELD_HEADER_H, FIELD_ROW_H

    stroke       = style.stroke
    fill         = style.fill
    header_fill  = style.stroke  # header uses the stroke colour as background
    font_color   = style.font_color
    row_alt_fill = "#00000010" if not dark else "#FFFFFF08"

    # Outer border.
    g.append(dw.Rectangle(x, y, w, h,
        fill=fill, stroke=stroke, stroke_width=style.stroke_width,
        rx=style.border_radius, ry=style.border_radius,
    ))

    # Header strip.
    g.append(dw.Rectangle(x, y, w, FIELD_HEADER_H,
        fill=header_fill, stroke="none",
        rx=style.border_radius, ry=style.border_radius,
    ))
    # Square off bottom corners of header (overlapping rect).
    if style.border_radius:
        g.append(dw.Rectangle(x, y + FIELD_HEADER_H / 2, w, FIELD_HEADER_H / 2,
            fill=header_fill, stroke="none",
        ))
    # Header label — white text on coloured header.
    header_text = "#FFFFFF" if not dark else "#FFFFFF"
    g.append(dw.Text(
        node.label, FONT_SIZE,
        x + w / 2, y + FIELD_HEADER_H / 2,
        font_family=LABEL_FONT,
        fill=header_text,
        text_anchor="middle",
        dominant_baseline="central",
        font_weight="bold",
    ))

    # Divider line below header.
    g.append(dw.Line(x, y + FIELD_HEADER_H, x + w, y + FIELD_HEADER_H,
        stroke=stroke, stroke_width=1,
    ))

    # Field rows.
    row_text_color = font_color or ("#CDD6F4" if dark else "#333333")
    key_color      = "#E95420"
    type_color     = "#888888" if not dark else "#AAAAAA"

    for i, fld in enumerate(node.fields):
        row_y = y + FIELD_HEADER_H + i * FIELD_ROW_H

        # Alternating row tint.
        if i % 2 == 1:
            g.append(dw.Rectangle(x + 1, row_y, w - 2, FIELD_ROW_H,
                fill=row_alt_fill, stroke="none",
            ))

        # Row divider (skip first).
        if i > 0:
            g.append(dw.Line(x, row_y, x + w, row_y,
                stroke=stroke, stroke_width=0.5, stroke_dasharray="2,2",
            ))

        row_cy = row_y + FIELD_ROW_H / 2
        cursor_x = x + 8

        # Key markers: PK / FK / UK badges.
        if node.type == "record":
            marker = ""
            if fld.pk:  marker = "PK"
            elif fld.fk: marker = "FK"
            elif fld.uk: marker = "UK"
            if marker:
                g.append(dw.Text(
                    marker, 9, cursor_x, row_cy,
                    font_family=LABEL_FONT, fill=key_color,
                    text_anchor="start", dominant_baseline="central",
                    font_weight="bold",
                ))
                cursor_x += 24
        elif node.type == "class":
            # Visibility: pk=public(+), fk=protected(#), uk=private(-)
            vis = "+" if fld.pk else "#" if fld.fk else "-" if fld.uk else " "
            g.append(dw.Text(
                vis, 11, cursor_x, row_cy,
                font_family=LABEL_FONT, fill=key_color,
                text_anchor="start", dominant_baseline="central",
            ))
            cursor_x += 14

        # Field label.
        label_text = fld.label
        if fld.nullable:
            label_text += "?"
        g.append(dw.Text(
            label_text, 11, cursor_x, row_cy,
            font_family=LABEL_FONT, fill=row_text_color,
            text_anchor="start", dominant_baseline="central",
        ))

        # Field type (right-aligned).
        if fld.type:
            g.append(dw.Text(
                fld.type, 10, x + w - 6, row_cy,
                font_family=LABEL_FONT, fill=type_color,
                text_anchor="end", dominant_baseline="central",
                font_style="italic",
            ))


def _render_person(
    g: dw.Group,
    x: float, y: float, w: float, h: float,
    style: NodeStyle,
    label: str,
) -> None:
    """Person node: rounded rect with a small person icon in the top-left corner.

    The icon is small enough to leave the label area unobstructed regardless
    of node height. Same bounding-box and stroke-weight convention as all
    other shapes.
    """
    fill   = style.fill
    stroke = style.stroke
    sw     = style.stroke_width
    r      = style.border_radius

    # Bounding rect.
    g.append(dw.Rectangle(x, y, w, h,
                          fill=fill, stroke=stroke, stroke_width=sw,
                          rx=r, ry=r))

    # Small person icon: head + shoulders, confined to top-left ~14x14px.
    icon_size = min(h * 0.38, 14)
    ix = x + 5
    iy = y + 4
    head_r = icon_size * 0.28
    head_cx = ix + icon_size * 0.40
    head_cy = iy + head_r
    g.append(dw.Circle(head_cx, head_cy, head_r,
                       fill=stroke, stroke="none"))
    shoulder_cy = head_cy + head_r + icon_size * 0.12
    srx = icon_size * 0.40
    sry = icon_size * 0.22
    g.append(dw.Path(
        d=(f"M {head_cx - srx:.1f} {shoulder_cy:.1f} "
           f"A {srx:.1f} {sry:.1f} 0 0 1 "
           f"{head_cx + srx:.1f} {shoulder_cy:.1f} Z"),
        fill=stroke, stroke="none",
    ))

    # Label centred in the box.
    _render_label(g, x + w / 2, y + h / 2, label, style)


def _render_cylinder(
    g: dw.Group,
    x: float, y: float, w: float, h: float,
    style: NodeStyle,
    label: str,
) -> None:
    """Database cylinder: rect body with shallow elliptical caps.

    Cap depth is kept small (8px max) so it reads as a subtle type indicator
    at the same visual weight as a rounded-rect border, not as a competing shape.
    """
    ry   = min(h * 0.10, 8)   # shallow caps
    fill   = style.fill if style.fill != "none" else "none"
    stroke = style.stroke
    sw     = style.stroke_width

    # Body: rect from top-cap-centre to bottom-cap-centre.
    g.append(dw.Rectangle(x, y + ry, w, h - ry * 2,
                          fill=fill, stroke="none"))
    # Side strokes only (left and right verticals).
    g.append(dw.Line(x, y + ry, x, y + h - ry,
                     stroke=stroke, stroke_width=sw))
    g.append(dw.Line(x + w, y + ry, x + w, y + h - ry,
                     stroke=stroke, stroke_width=sw))
    # Bottom cap.
    g.append(dw.Ellipse(x + w / 2, y + h - ry, w / 2, ry,
                        fill=fill, stroke=stroke, stroke_width=sw))
    # Top cap (drawn last to cover the body rect top edge).
    g.append(dw.Ellipse(x + w / 2, y + ry, w / 2, ry,
                        fill=fill, stroke=stroke, stroke_width=sw))

    _render_label(g, x + w / 2, y + h / 2, label, style)


LABEL_FLOOR = 9  # px — node-label shrink-to-fit floor (the edge-label size)

# Sub-pixel estimator ties (the width model runs generous — 7.2px/char
# against a real ~6.2px/char for 13px Ubuntu Sans) must not trigger a
# shrink of their own.
_FIT_TOLERANCE = 2.0  # px


def _fit_label_font(label: str, avail_w: float, base_fs: float) -> float:
    """Shrink-to-fit for node labels (round 25, the metadata.md defect).

    When a node's label measurably overflows its box, reduce the label
    font size until the longest manual line fits — down to a floor
    (LABEL_FLOOR), never growing the box (sizing is content). Uses the
    same CHAR_WIDTH convention the box sizing itself runs (7.2px/char at
    the 13px base), so a label that fits its own size estimate never
    triggers. Shared by topology boxes and sequence participant boxes.
    """
    lines = label.split("\\n")
    longest = max((len(l) for l in lines), default=0)
    if not longest:
        return base_fs
    need = longest * CHAR_WIDTH * base_fs / 13.0
    if need <= avail_w + _FIT_TOLERANCE:
        return base_fs
    return max(LABEL_FLOOR, min(base_fs, base_fs * avail_w / need))


def _render_label(
    g: dw.Group,
    cx: float,
    cy: float,
    label: str,
    style: NodeStyle,
    anchor: str = "middle",
    baseline: str = "central",
    font_size: float | None = None,
) -> None:
    fs = style.font_size if font_size is None else font_size
    lines = label.split("\\n")
    lh = fs * 1.4
    total_h = lh * len(lines)
    start_y = cy - total_h / 2 + lh * 0.5
    for i, line in enumerate(lines):
        g.append(dw.Text(
            line,
            fs,
            cx,
            start_y + i * lh,
            font_family=LABEL_FONT,
            fill=style.font_color,
            text_anchor=anchor,
            dominant_baseline=baseline if i == 0 else "central",
            **({"font_weight": style.font_weight} if style.font_weight else {}),
        ))


def _render_kind_badge(
    g: dw.Group,
    x: float,
    y: float,
    kind: str,
) -> None:
    """Round 24 verdict A: semantic kind moves into a ~14px corner
    badge — the person's top-left icon is the in-house precedent
    (_render_person) — while node fills go light/grey across the
    board. juju: filled orange badge with the Juju J; charm: the same
    badge shape, empty fill, Juju orange border (the wrapped external
    software); record: the amber table mark. The badge is a
    drawing-layer idiom like the person icon: no anchor moves, no
    measurement changes, the audit sees the same geometry."""
    s = _KIND_BADGE_SIZE
    bx, by = x + 5, y + 4
    if kind == "juju":
        mx, my, mw, mh = _JUJU_MARK_BOX
        k = s / max(mw, mh)
        tf = (f"translate({bx + (s - mw * k) / 2 - mx * k:.2f} "
              f"{by + (s - mh * k) / 2 - my * k:.2f}) scale({k:.5f})")
        for d in _JUJU_MARK_PATHS:
            g.append(dw.Path(d=d, fill="#E95420", stroke="none",
                             transform=tf))
    elif kind == "database":
        # Cylinder: elliptical top, straight sides, curved bottom.
        rx, ry = s * 0.42, s * 0.16
        cx = bx + s / 2
        top, bot = by + ry + 0.5, by + s - ry - 0.5
        g.append(dw.Path(
            d=(f"M {cx - rx:.2f} {top:.2f} "
               f"A {rx:.2f} {ry:.2f} 0 0 1 {cx + rx:.2f} {top:.2f} "
               f"A {rx:.2f} {ry:.2f} 0 0 1 {cx - rx:.2f} {top:.2f} "
               f"L {cx - rx:.2f} {bot:.2f} "
               f"A {rx:.2f} {ry:.2f} 0 0 0 {cx + rx:.2f} {bot:.2f} "
               f"L {cx + rx:.2f} {top:.2f}"),
            fill="none", stroke="#E95420", stroke_width=1.2,
            stroke_linejoin="round"))
    elif kind == "charm":
        g.append(dw.Rectangle(bx, by, s, s,
                              fill="none", stroke="#E95420",
                              stroke_width=1.5, rx=3, ry=3))
    elif kind == "record":
        g.append(dw.Rectangle(bx, by, s, s,
                              fill="#E95420", stroke="none", rx=2, ry=2))
        g.append(dw.Line(bx + 2.5, by + s / 2, bx + s - 2, by + s / 2,
                         stroke="#FFFFFF", stroke_width=1.5))
    elif kind == "elsewhere":
        # Additive tags: the record's table mark, then a second badge, an
        # outline square with an arrow leaving its top-right corner, which
        # says the record is described on another page.
        g.append(dw.Rectangle(bx, by, s, s,
                              fill="#E95420", stroke="none", rx=2, ry=2))
        g.append(dw.Line(bx + 2.5, by + s / 2, bx + s - 2, by + s / 2,
                         stroke="#FFFFFF", stroke_width=1.5))
        ox = bx + s + 4
        g.append(dw.Rectangle(ox, by, s, s, fill="none", stroke="#E95420",
                              stroke_width=1.2, rx=2, ry=2))
        g.append(dw.Line(ox + 3.5, by + s - 3.5, ox + s - 3, by + 3,
                         stroke="#E95420", stroke_width=1.4))
        g.append(dw.Lines(ox + s - 7, by + 3, ox + s - 3, by + 3,
                          ox + s - 3, by + 7, fill="none", close=False,
                          stroke="#E95420", stroke_width=1.4))


def _render_deployed_badge(
    g: dw.Group,
    right: float,
    top: float,
    color: str,
) -> None:
    """Deployed entity: a small cloud outline in the top-right corner.

    The top-left corner carries the node's kind; the top-right carries
    where it runs: on a node obtained from a cloud. The outline takes the
    node's border colour, so the ownership channel stays intact (orange
    for Juju-managed, grey for the same thing before Juju). A drawing-
    layer idiom like the kind badge: no anchor moves, no measurement
    changes.
    """
    x0, y0 = right - 22, top + 5
    g.append(dw.Path(
        d=(f"M {x0 + 4:.1f} {y0 + 11:.1f} "
           f"a 3.4 3.4 0 0 1 -0.2 -6.8 "
           f"a 4.6 4.6 0 0 1 8.6 -1.2 "
           f"a 3.6 3.6 0 0 1 1.4 8 Z"),
        fill="none", stroke=color, stroke_width=1.2,
        stroke_linejoin="round", data_deployed="true"))


def _render_cardinality_badge(
    g: dw.Group,
    x: float,
    y: float,
    cardinality: str,
) -> None:
    short = {
        "one-per-deployment": "×1",
        "one-per-model":      "×1/model",
        "one-per-application":"×1/app",
        "one-per-unit":       "×n",
        "one-per-host":       "×1/host",
    }.get(cardinality, f"×{cardinality}")
    badge_w = len(short) * 6 + 8
    badge_h = 14
    g.append(dw.Rectangle(x - badge_w, y, badge_w, badge_h,
                          fill="none", stroke="#888", stroke_width=1,
                          rx=3, ry=3))
    g.append(dw.Text(short, 9, x - badge_w / 2, y + badge_h / 2,
                     font_family=LABEL_FONT, fill="#888",
                     text_anchor="middle", dominant_baseline="central"))


# ---------------------------------------------------------------------------
# Scope chip
# ---------------------------------------------------------------------------

# Small palette of distinguishable colors for scope chips.
# Chosen to be readable against both light and dark backgrounds.
_SCOPE_PALETTE_LIGHT = [
    "#4A90D9",  # blue
    "#7B68EE",  # medium slate blue
    "#2ECC71",  # emerald
    "#E67E22",  # carrot orange (distinct from Juju orange)
    "#E91E8C",  # pink
    "#00BCD4",  # cyan
    "#8BC34A",  # light green
    "#FF5722",  # deep orange
]
_SCOPE_PALETTE_DARK = [
    "#74AADC",
    "#9F8FEF",
    "#58D68D",
    "#F0A060",
    "#F06AAE",
    "#40D8EC",
    "#A8D470",
    "#FF8A65",
]


def _scope_color(scope: str, dark: bool = False) -> str:
    """Derive a stable, deterministic color for a scope string."""
    palette = _SCOPE_PALETTE_DARK if dark else _SCOPE_PALETTE_LIGHT
    idx = zlib.crc32(scope.encode()) % len(palette)
    return palette[idx]


def _render_scope_chip(
    g: dw.Group,
    x: float, y: float, w: float, h: float,
    scope: str,
    dark: bool = False,
) -> None:
    """Render a small colored scope pill at the bottom-right of a node."""
    color = _scope_color(scope, dark)
    # Pill dimensions: small, fixed size.
    ph, pw = 7, min(len(scope) * 4.5 + 6, w * 0.7)
    px = x + w - pw - 3
    py = y + h - ph - 3
    g.append(dw.Rectangle(px, py, pw, ph,
                           fill=color, stroke="none", rx=3, ry=3))
    g.append(dw.Text(scope, 6, px + pw / 2, py + ph / 2,
                     font_family=LABEL_FONT,
                     fill="#FFFFFF",
                     text_anchor="middle",
                     dominant_baseline="central"))

def _derived_records_chip(records_id: str, model) -> str:
    """ADR-005: the chip's text derives from the record's storage truth.

    The record's DDL ground (`model:units`) is the honest answer — the
    same string check-grounding verifies — falling back to the record's
    label first line when ungrounded. The ggarch node id never reaches
    the canvas: it was an author-to-author pointer, not a reader
    signal.
    """
    rec = model.find_node(records_id) if records_id else None
    if rec is None:
        return ""
    ground = rec.properties.get("ground", "")
    if ground:
        return ground
    return (rec.label or rec.id).split("\\n", 1)[0].strip()


def _render_records_chip(
    g: dw.Group,
    x: float, y: float, w: float, h: float,
    text: str,
    dark: bool = False,
) -> None:
    """Render a small amber records pill at the bottom-left of a node
    (ADR-005: the text is derived — see _derived_records_chip)."""
    # Orange ties the chip to the Juju-owned records it points at.
    fill = "#E95420"
    ph, pw = 10, min(len(text) * 4.8 + 8, w * 0.85)
    px = x + 3
    py = y + h - ph - 3
    g.append(dw.Rectangle(px, py, pw, ph,
                          fill=fill, stroke="none", rx=3, ry=3))
    g.append(dw.Text(text, 7, px + pw / 2, py + ph / 2,
                     font_family=LABEL_FONT,
                     fill="#FFFFFF",
                     text_anchor="middle",
                     dominant_baseline="central"))

def draw_path_label(
    g: dw.Group,
    pts,
    label: str,
    fill: str,
    anchor_frac: float = 0.5,
    bow: float = 0.0,
    label_side: float = 0.0,
) -> None:
    """The label follows the arrow (ADR-002): one textPath per wrapped
    line, each on its own path translated perpendicular to the stroke —
    mirrored on right-to-left horizontal legs; vertical legs read along
    the arrow. NO dy stacking: renderers disagree on how a tspan dy
    applies to rotated textPath glyphs (Chrome slides the line along
    the path, dropping the glyphs that fall before the path start —
    the "bad printer" half-printed label, review round 3). Parallel
    paths are renderer-proof. Shared by the diagram and state
    renderers: one label mechanism across view kinds (ADR-003
    decision 10).

    `bow` (ADR-009): when set, the label path is the stroke's quadratic
    bezier translated OUTWARD (the arc's convex side), so a bowed
    corridor pair's labels ride apart with their strokes.
    """
    lg = label_geometry(pts, label, anchor_frac, bow,
                        label_side=label_side)
    lx0, ly0, lx1, ly1 = lg.leg
    if lg.mirror:
        # Read left-to-right (or top-to-bottom) on a right-to-left leg.
        lx0, ly0, lx1, ly1 = lx1, ly1, lx0, ly0
    dx, dy = lx1 - lx0, ly1 - ly0
    leg = math.hypot(dx, dy) or 1.0
    ux, uy = dx / leg, dy / leg          # reading direction
    px, py = uy, -ux                     # the label's side of the stroke
    if bow:
        # Bowed pair: the label rides the arc's OUTER side — the same
        # normal convention label_geometry used for the strip. The
        # normal comes from the UNMIRRORED leg (the bow's frame); the
        # mirrored reading direction must not flip it.
        gx0, gy0, gx1, gy1 = lg.leg
        nx, ny = _chord_normal((gx0, gy0), (gx1, gy1))
        side = 1.0 if bow > 0 else -1.0
        px, py = nx * side, ny * side
    elif label_side:
        # Straight anti-parallel pair (reviewer round 22): the label
        # stacks on the OUTSIDE lane — the side the pair assignment
        # chose (the sign of the chord's world normal), overriding the
        # default reading-direction side.
        gx0, gy0, gx1, gy1 = lg.leg
        nx, ny = _chord_normal((gx0, gy0), (gx1, gy1))
        px, py = nx * label_side, ny * label_side
    # The geometric anchor maps to the mirrored path's own arc length;
    # a non-midpoint anchor flips with the mirror (a point at fraction
    # f from the original start is at 1-f from the mirrored start).
    frac = 1.0 - anchor_frac if lg.mirror else anchor_frac
    for i, line in enumerate(lg.lines):
        # Reading order: the first wrapped line is the topmost
        # (outermost from the stroke), the last nearest — the block
        # reads top-to-bottom. For rotated labels the same formula
        # puts the first-read column outermost (rotate-the-block).
        depth = (LABEL_DESCENT + LABEL_CLEARANCE
                 + (len(lg.lines) - 1 - i) * LABEL_LINE_H)
        ox, oy = px * depth, py * depth
        if bow:
            # The line's path is the stroke's bezier translated by the
            # line's outward offset (a bezier translates exactly). The
            # control comes from the UNMIRRORED leg, like the strip.
            gx0, gy0, gx1, gy1 = lg.leg
            nx, ny = _chord_normal((gx0, gy0), (gx1, gy1))
            cx = (gx0 + gx1) / 2.0 + nx * 2.0 * bow + ox
            cy = (gy0 + gy1) / 2.0 + ny * 2.0 * bow + oy
            line_path = dw.Path(d=(
                f"M {lx0 + ox:.1f} {ly0 + oy:.1f}"
                f" Q {cx:.1f} {cy:.1f} {lx1 + ox:.1f} {ly1 + oy:.1f}"))
        else:
            line_path = dw.Path(d=_path_d(
                [(lx0 + ox, ly0 + oy), (lx1 + ox, ly1 + oy)]))
        g.append(dw.Text(
            line, LABEL_FONT_SIZE, path=line_path,
            text_anchor="middle",
            start_offset=round(frac * lg.leg_len, 1),
            font_family=LABEL_FONT,
            fill=fill,
        ))


# ---------------------------------------------------------------------------
# Edge rendering
# ---------------------------------------------------------------------------

def _path_d(pts: list[tuple[float, float]]) -> str:
    """SVG path data for a polyline of (x, y) points."""
    d = f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"
    for x, y in pts[1:]:
        d += f" L {x:.1f} {y:.1f}"
    return d


def _edge_path_d(pts, bow: float = 0.0) -> str:
    """SVG path data for an edge stroke: a straight polyline, or a
    quadratic bezier through the bowed apex (ADR-009 bow pairs)."""
    if not bow or len(pts) != 2:
        return _path_d(pts)
    from ggarch.geometry import _chord_normal
    (x0, y0), (x1, y1) = ((pts[0].x, pts[0].y), (pts[1].x, pts[1].y)) \
        if hasattr(pts[0], "x") else ((pts[0][0], pts[0][1]),
                                      (pts[1][0], pts[1][1]))
    nx, ny = _chord_normal((x0, y0), (x1, y1))
    cx = (x0 + x1) / 2.0 + nx * 2.0 * bow
    cy = (y0 + y1) / 2.0 + ny * 2.0 * bow
    return f"M {x0:.1f} {y0:.1f} Q {cx:.1f} {cy:.1f} {x1:.1f} {y1:.1f}"


# ---------------------------------------------------------------------------
# ERD edge grammar (data edges): derivation + both-end cardinality
# ---------------------------------------------------------------------------

_CARD_FONT_SIZE = 10
# The Juju mark (the glyph from the Juju logo, without the orange
# square): the logo's own subpaths in its 254.56 x 399.19 space. Each
# subpath starts with a relative moveto, so they stay separate paths.
_JUJU_MARK_PATHS = (
    "m148.45,180.19c-16.07,0-29.15,13.02-29.15,29.02v53.29c2.57-1.02,5.37-1.6,8.3-1.6s5.73.58,8.3,1.6v-53.29c0-6.89,5.63-12.49,12.55-12.49s12.55,5.6,12.55,12.49v12.14h16.6v-12.14c0-16-13.08-29.02-29.15-29.02Z",
    "m141.13,283.22c0,7.44-6.06,13.47-13.53,13.47s-13.53-6.03-13.53-13.47,6.06-13.47,13.53-13.47,13.53,6.03,13.53,13.47Z",
    "m65.05,250.68c-16.07,0-29.15,13.02-29.15,29.02v51.54c2.57-1.02,5.37-1.6,8.3-1.6s5.73.58,8.3,1.6v-51.54c0-6.89,5.63-12.49,12.55-12.49s12.55,5.6,12.55,12.49v12.14h16.6v-12.14c0-16-13.08-29.02-29.15-29.02Z",
    "m57.65,351.96c0,7.39-6.02,13.39-13.45,13.39s-13.45-5.99-13.45-13.39,6.02-13.39,13.45-13.39,13.45,5.99,13.45,13.39Z",
    "m211.01,236.86c-1.15,0-2.32-.09-3.46-.26-1.68-.26-3.3-.71-4.84-1.33v30.43c0,6.82-5.63,12.36-12.55,12.36s-12.55-5.55-12.55-12.36v-34.41h-16.6v34.41c0,15.83,13.08,28.72,29.15,28.72s29.15-12.88,29.15-28.72v-30.43c-2.61,1.04-5.42,1.59-8.3,1.59Z",
    "m224.48,212.4c1.41,9.18-6.41,16.96-15.63,15.56-5.74-.87-10.44-5.55-11.32-11.26-1.42-9.18,6.41-16.97,15.63-15.56,5.74.88,10.44,5.55,11.32,11.27Z",
    "m127.6,305.54c-2.93,0-5.73-.58-8.3-1.6v31.89c0,6.89-5.63,12.49-12.55,12.49s-12.55-5.6-12.55-12.49v-34.78h-16.6v34.78c0,16,13.08,29.02,29.15,29.02s29.15-13.02,29.15-29.02v-31.89c-2.57,1.02-5.37,1.6-8.3,1.6Z",
)
# The glyph's bounding box inside the logo's square (x, y, w, h).
_JUJU_MARK_BOX = (30.0, 180.0, 196.0, 186.0)

_KIND_BADGE_SIZE = 14

# The on-line glyph sits this far inside from the endpoint (round-2
# item 3: cardinality ON the line at each end).
_END_LABEL_INSET = 11.0

# The end-label halo colour — the canvas background, set once per
# render() (dark = #1E1E2E). The stroke passing under the glyph stays
# occluded; the fill carries the digit.
_canvas_bg = "#FFFFFF"

# The end-label dedupe table (per render; keyed by spot/text).
_END_LABEL_SPOTS: dict = {}


def _clear_end_label_spots() -> None:
    """Reset the dedupe table — called once per render()."""
    _END_LABEL_SPOTS.clear()


def _data_edge_nullable(edge: RoutedEdge) -> bool:
    """Dashed = the fk is nullable (an honest absence). Derived from
    the fk field's null: marker — never hand-declared per view."""
    return bool(edge.source_field) and edge.source_nullable


def _data_edge_end_labels(edge: RoutedEdge) -> tuple[str, str]:
    """Derive the (source-end, target-end) cardinality strings.

    The fk (child) end reads the fk field's multiplicity: `1` when the
    column is uniquely indexed (a single-column PK or a UNIQUE key —
    a composite-PK member is NOT individually unique), `m` otherwise.
    The referenced (parent) end reads the referenced key's truth: `1`
    when it is a PK/UNIQUE key — always, in our schema. NO witness,
    NO label: legacy node-qualified edges carry no DDL multiplicity
    truth (their label's "0..N" is the parent→children prose reading),
    so nothing is fabricated for them.
    """
    src = tgt = ""
    if edge.source_field:
        src = "1" if edge.source_unique else "m"
    if edge.target_field:
        tgt = "1" if edge.target_unique else "m"
    elif src:
        # Node-qualified parent (a collapsed chip or key-level box):
        # the referenced key is unique by construction.
        tgt = "1"
    return src, tgt


def _face_point(node: SolvedNode, p) -> str:
    """Which face of the node the endpoint p touches: n/s/e/w."""
    px, py = p[0], p[1]
    r = node.rect
    dx = min(abs(px - r.x), abs(px - (r.x + r.w)))
    dy = min(abs(py - r.y), abs(py - (r.y + r.h)))
    if dy <= dx:
        return "n" if abs(py - r.y) <= abs(py - (r.y + r.h)) else "s"
    return "w" if abs(px - r.x) <= abs(px - (r.x + r.w)) else "e"


def _on_line_spot(pts, head: bool, layout: SolvedLayout | None) \
        -> tuple[float, float]:
    """The on-line glyph centre for one end of the stroke: `_END_LABEL_INSET`
    px inward from the endpoint, walked further along the polyline
    (1px steps, capped) until the point is clear of every node rect's
    interior + 2px — the walk covers the exempt-corridor pass-through
    (a route grazing a neighbour's interior). Falls back to the plain
    inset point when the whole stroke is boxed (degenerate)."""
    seq = pts if head else list(reversed(pts))
    # Cumulative walk from the endpoint.
    walked = 0.0
    fallback = None
    for i in range(len(seq) - 1):
        (x0, y0), (x1, y1) = seq[i], seq[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg < 1e-6:
            continue
        ux, uy = (x1 - x0) / seg, (y1 - y0) / seg
        step = max(0.0, _END_LABEL_INSET - walked)
        while step <= seg:
            px, py = x0 + ux * step, y0 + uy * step
            if fallback is None:
                fallback = (px, py)
            if _clear_of_boxes(px, py, layout):
                return px, py
            step += 1.0
        walked += seg
    return fallback if fallback is not None else (seq[0][0], seq[0][1])


def _clear_of_boxes(px: float, py: float,
                    layout: SolvedLayout | None) -> bool:
    """True when (px, py) is outside every node rect's interior + pad;
    no layout (direct-helper callers) counts as clear."""
    if layout is None:
        return True
    pad = 2.0
    for node in layout.nodes:
        r = node.rect
        if r.x - pad < px < r.x + r.w + pad and \
                r.y - pad < py < r.y + r.h + pad:
            return False
    return True


def _render_data_end_labels(
    g: dw.Group,
    edge: RoutedEdge,
    layout: SolvedLayout | None,
    ox: float,
    oy: float,
    stroke: str,
) -> None:
    """Draw `1` / `m` ON the line at each end (round-2 item 3, amending
    the session-44 just-outside-the-box-face placement): the glyph is
    centred on the stroke a few px inside from the endpoint, over a
    canvas-background halo so the stroke does not strike through the
    digit (the path itself stays one unbroken stroke, ADR-002). Same-
    text glyphs landing within 16px of an already-drawn one draw ONCE
    (two edges converging on one endpoint read the same truth; a
    doubled `1` reads as noise)."""
    src_s, tgt_s = _data_edge_end_labels(edge)
    if not src_s and not tgt_s:
        return
    pts = [(p.x, p.y) for p in edge.points]   # LAYOUT space — rects too
    if len(pts) < 2:
        return
    for text, head in ((src_s, True), (tgt_s, False)):
        if not text:
            continue
        p0, p1 = (pts[0], pts[1]) if head else (pts[-1], pts[-2])
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-6:
            continue  # degenerate zero-length stroke
        # ON the line: centred on the stroke, a few px inside from the
        # endpoint (the halo occludes the stroke locally, the fill
        # carries the digit). The inset point is walked inward along
        # the polyline until it is clear of every box interior: a
        # route may graze a neighbour's interior through an
        # exempt corridor, and a glyph inside a box reads as noise.
        tx, ty = _on_line_spot(pts, head, layout)
        spot = (round(tx / 16), round(ty / 16), text)
        prior = _END_LABEL_SPOTS.get(spot)
        if prior is not None and abs(prior[0] - tx) < 16 \
                and abs(prior[1] - ty) < 16:
            continue
        _END_LABEL_SPOTS[spot] = (tx, ty)
        g.append(dw.Text(
            text, _CARD_FONT_SIZE, tx + ox, ty + oy,
            font_family=LABEL_FONT,
            font_style="italic",
            fill=stroke,
            text_anchor="middle",
            dominant_baseline="central",
            stroke=_canvas_bg,
            stroke_width=3,
            paint_order="stroke",
        ))


def _render_edge(
    g: dw.Group,
    edge: RoutedEdge,
    edge_styles: dict[str, EdgeStyle],
    ox: float,
    oy: float,
    salience: dict | None = None,
    hidden: set | None = None,
    layout: SolvedLayout | None = None,
) -> None:
    # The reveal's 0-opacity (2026-09-22): an edge whose endpoint is
    # hidden prints invisibly — the full diagram routes and renders;
    # the stage only changes the opacity.
    if hidden and (edge.source_id in hidden or edge.target_id in hidden):
        quiet = dw.Group(opacity="0")
        g.append(quiet)
        _render_edge(quiet, edge, edge_styles, ox, oy,
                     salience=salience, hidden=None, layout=layout)
        return
    pts = [(p.x + ox, p.y + oy) for p in edge.points]
    es = edge_styles.get(edge.edge_type, edge_styles.get("default", EdgeStyle()))
    emphasized = _is_emphasized_edge(edge, salience or {})
    # The salience stack (ADR-004 fourth variable): the emphasized
    # stroke raises its weight (saturation is already the type's
    # colour); the remainder dims by the shared factor. Group opacity
    # covers stroke, arrowhead glyphs and the riding label together —
    # element-level opacity would leave marker glyphs loud.
    dim_wrap = None
    if salience and not emphasized:
        if salience.get("mode") == "override":
            dim_wrap = dw.Group(filter=SALIENCE_OVERRIDE_FILTER)
        else:
            dim_wrap = dw.Group(opacity=SALIENCE_DIM_OPACITY)
        g.append(dim_wrap)
        g = dim_wrap
    # ADR-003 decision 9: rounded joins — one attribute, zero
    # geometry, sub-pixel corners; never participates in the search.
    path_kwargs: dict = dict(
        fill="none",
        stroke=es.stroke,
        stroke_width=(3.0 if emphasized else es.stroke_width),
        stroke_linejoin="round",
    )
    if edge.style == "dashed" or es.stroke_dash:
        path_kwargs["stroke_dasharray"] = es.stroke_dash or "6,3"
    elif edge.style == "dotted":
        path_kwargs["stroke_dasharray"] = "2,2"

    # ADR-002: the stroke is content — one unbroken path, never split,
    # never interrupted. Dash rhythm and every edge style stay legible
    # under labelling by construction.
    # ADR-004: the head shape is the commitment channel, resolved per
    # edge style; direction (edge.arrow) is orthogonal to shape.
    # The ERD edge grammar (session 45, the architect's-idiom verdict
    # that supersedes the round-24 crow's-foot): a data edge renders
    # BARE — no arrowhead at either end (direction lives in the DDL,
    # the fk: field badge and the walkthrough prose), no verb label
    # drawn (the label string stays in the grammar for JSON export,
    # search and the validator; its content moves to the walkthrough
    # prose), and cardinality carried by 1/m end labels at BOTH box
    # faces (the excalidraw-cmv hand-placed convention). Dashed stroke
    # = the fk is nullable (an honest absence), derived from the
    # field's null: marker.
    if edge.edge_type == "data":
        if edge.arrow in ("forward", "both"):
            path_kwargs.pop("marker_end", None)
        if edge.arrow in ("back", "both"):
            path_kwargs.pop("marker_start", None)
        nullable = _data_edge_nullable(edge)
        if nullable and not (edge.style == "dashed" or es.stroke_dash):
            path_kwargs["stroke_dasharray"] = "6,3"
        g.append(dw.Path(d=_edge_path_d(pts, edge.bow), **path_kwargs))
        _render_data_end_labels(g, edge, layout, ox, oy, es.stroke)
        return

    suffix = "" if es.arrowhead in ("filled", "none") else f"-{es.arrowhead}"
    if es.arrowhead != "none":
        if edge.arrow in ("forward", "both"):
            path_kwargs["marker_end"] = f"url(#arrow{suffix})"
        if edge.arrow in ("back", "both"):
            path_kwargs["marker_start"] = f"url(#arrow{suffix}-start)"
    g.append(dw.Path(d=_edge_path_d(pts, edge.bow), **path_kwargs))

    if not edge.label:
        return
    draw_path_label(g, pts, edge.label, es.font_color,
                    anchor_frac=edge.label_anchor, bow=edge.bow,
                    label_side=edge.label_side)


# ---------------------------------------------------------------------------
# Annotation rendering
# ---------------------------------------------------------------------------

def _render_annotation(
    g: dw.Group,
    ann,
    layout: SolvedLayout,
    ox: float,
    oy: float,
    dark: bool,
    node_styles: dict | None = None,
    edge_styles: dict | None = None,
    edges: list | None = None,
    vw: float = 0,
    vh: float = 0,
    ann_positions: dict | None = None,
    view_index: int | None = None,
) -> None:
    if isinstance(ann, AnnotationBox):
        pos = None
        if ann_positions is not None and view_index is not None:
            pos = ann_positions.get(view_index)
        bounds = _nodes_bounding_rect(ann.nodes, layout)
        if bounds is not None:
            _render_ann_box(g, ann, bounds, ox, oy, dark, label_position=pos)
    elif isinstance(ann, AnnotationCallout):
        _render_ann_callout(g, ann, layout, ox, oy, dark)
    elif isinstance(ann, AnnotationSeparator):
        _render_ann_separator(g, ann, layout, ox, oy, dark)
    elif isinstance(ann, AnnotationBadge):
        _render_ann_badge(g, ann, layout, ox, oy, dark)
    elif isinstance(ann, AnnotationLegend):
        if node_styles is not None and edge_styles is not None:
            _render_ann_legend(g, ann, layout, ox, oy, dark, node_styles,
                               edge_styles, edges or [], vw=vw, vh=vh)


def _nodes_bounding_rect(node_ids: list[str], layout: SolvedLayout) -> Rect | None:
    rects = []
    for nid in node_ids:
        n = layout.find(nid)
        if n:
            rects.append(n.rect)
    if not rects:
        return None
    min_x = min(r.x for r in rects)
    min_y = min(r.y for r in rects)
    max_x = max(r.x2 for r in rects)
    max_y = max(r.y2 for r in rects)
    return Rect(min_x, min_y, max_x - min_x, max_y - min_y)


def _render_ann_box(
    g: dw.Group,
    ann: AnnotationBox,
    bounds: Rect,
    ox: float, oy: float,
    dark: bool,
    label_position: str | None = None,
) -> tuple[float, float, float, float]:
    """Draw the box and return its approximate painted extents."""
    pt = ann.padding if ann.padding_top is None else ann.padding_top
    pr = ann.padding if ann.padding_right is None else ann.padding_right
    pb = ann.padding if ann.padding_bottom is None else ann.padding_bottom
    pl = ann.padding if ann.padding_left is None else ann.padding_left
    pos = ann.label_position if label_position is None else label_position

    # For inside-* positions, reserve an extra strip for the label.
    LABEL_H = ann_band_h(ann.label)
    if pos == 'inside-bottom':
        pb += LABEL_H
    elif pos == 'inside-top':
        pt += LABEL_H

    x = bounds.x + ox - pl
    y = bounds.y + oy - pt
    w = bounds.w + pl + pr
    h = bounds.h + pt + pb
    color = ann.color or ("#888888" if dark else "#666666")
    if color == "quiet":
        # A quiet grouping line that reads on both pages: darker on a light
        # page (3.5:1 against white), lighter on a dark one.
        color = "#B4B4B4" if dark else "#8A8A8A"
    dash = "6,4" if ann.style == "dashed" else ""

    # Annotation boxes are meta elements (ADR-003 decision 4): an
    # unfilled outline lets edges cross freely instead of routing via gates.
    rect_kwargs: dict = dict(fill="none", stroke=color, stroke_width=1, rx=6, ry=6)
    if dash:
        rect_kwargs["stroke_dasharray"] = dash
    g.append(dw.Rectangle(x, y, w, h, **rect_kwargs))
    x1, y1, x2, y2 = x, y, x + w, y + h

    if ann.label:
        if pos == 'inside-bottom':
            lx, ly, anchor = x + w / 2, y + h - LABEL_H / 2, "middle"
        elif pos == 'inside-top':
            lx, ly, anchor = x + w / 2, y + LABEL_H / 2,     "middle"
        elif pos == 'bottom':
            lx, ly, anchor = x + w / 2, y + h + 14,           "middle"
        elif pos == 'left':
            lx, ly, anchor = x - 14,    y + h / 2,             "end"
        elif pos == 'right':
            lx, ly, anchor = x + w + 14, y + h / 2,            "start"
        else:  # top (default)
            lx, ly, anchor = x + w / 2, y - 14,                "middle"
        # The multi-line convention (the same one node and edge labels
        # follow): manual \n lines render as one Text per line, centred
        # on the band's anchor - never the literal backslash-n.
        lines = ann.label.split("\\n")
        lh = ANN_LABEL_LINE_H
        start_y = ly - lh * (len(lines) - 1) / 2
        # A grouping label is a different kind of text from a node label:
        # opt-in italics, and a readable colour that does not follow a pale
        # border ("text" = the theme's secondary text grey).
        label_fill = ann.label_color or color
        if label_fill == "text":
            label_fill = "#BDBDBD" if dark else "#595959"
        text_kwargs: dict = {}
        if ann.label_style == "italic":
            text_kwargs["font_style"] = "italic"
        # Budget up to one em per character; the SVG font varies by client.
        label_w = 11 * max(map(len, lines))
        label_x = lx - {"start": 0, "middle": label_w / 2, "end": label_w}[anchor]
        x1, x2 = min(x1, label_x), max(x2, label_x + label_w)
        y1, y2 = min(y1, start_y - lh / 2), max(y2, ly + len(lines) * lh / 2)
        for line in lines:
            g.append(dw.Text(
                line, 11, lx, start_y,
                font_family=ANNOTATION_FONT,
                fill=label_fill,
                text_anchor=anchor,
                dominant_baseline="central",
                **text_kwargs,
            ))
            start_y += lh
    return x1, y1, x2, y2


def _render_ann_callout(
    g: dw.Group,
    ann: AnnotationCallout,
    layout: SolvedLayout,
    ox: float, oy: float,
    dark: bool,
) -> None:
    n = layout.find(ann.anchor)
    if n is None:
        return
    r = n.rect
    color = "#555555" if not dark else "#AAAAAA"
    offsets = {
        "above": (r.cx + ox, r.y + oy - 16),
        "below": (r.cx + ox, r.y2 + oy + 16),
        "left":  (r.x + ox - 8, r.cy + oy),
        "right": (r.x2 + ox + 8, r.cy + oy),
    }
    tx, ty = offsets.get(ann.position, offsets["above"])
    lines = ann.text.split("\\n")
    lh = ANN_LABEL_LINE_H
    start_y = ty - lh * (len(lines) - 1) / 2
    for i, line in enumerate(lines):
        g.append(dw.Text(
            line, 11, tx, start_y + i * lh,
            font_family=ANNOTATION_FONT,
            fill=color,
            text_anchor="middle",
            dominant_baseline="auto" if i == 0 else "central",
        ))


def _render_ann_separator(
    g: dw.Group,
    ann: AnnotationSeparator,
    layout: SolvedLayout,
    ox: float, oy: float,
    dark: bool,
) -> None:
    if len(ann.between) < 2:
        return
    a = layout.find(ann.between[0])
    b = layout.find(ann.between[-1])
    if a is None or b is None:
        return
    # Draw a vertical dashed line between the two nodes.
    x = (a.rect.x2 + b.rect.x) / 2 + ox
    min_y = min(a.rect.y, b.rect.y) + oy - 10
    max_y = max(a.rect.y2, b.rect.y2) + oy + 10
    color = "#888888" if dark else "#AAAAAA"
    g.append(dw.Line(x, min_y, x, max_y,
                     stroke=color, stroke_width=1,
                     stroke_dasharray="6,4"))
    if ann.label:
        g.append(dw.Text(
            ann.label, 10, x + 4, (min_y + max_y) / 2,
            font_family=ANNOTATION_FONT,
            fill=color,
            dominant_baseline="central",
        ))


def _render_ann_badge(
    g: dw.Group,
    ann: AnnotationBadge,
    layout: SolvedLayout,
    ox: float, oy: float,
    dark: bool,
) -> None:
    n = layout.find(ann.anchor)
    if n is None:
        return
    r = n.rect
    color = "#555555" if not dark else "#AAAAAA"
    g.append(dw.Text(
        ann.text, 10,
        r.x + ox + 6, r.y + oy + 10,
        font_family=ANNOTATION_FONT,
        fill=color,
        dominant_baseline="central",
    ))


def _render_ann_legend(
    g: dw.Group,
    ann: AnnotationLegend,
    layout: SolvedLayout,
    ox: float,
    oy: float,
    dark: bool,
    node_styles: dict,
    edge_styles: dict,
    edges: list,
    vw: float = 0,
    vh: float = 0,
) -> None:
    """Render a visual key in the gutter reserved by render()."""
    SWATCH_W = 24
    SWATCH_H = 14
    TEXT_X   = _LEGEND_PAD + SWATCH_W + 8
    bg       = "#1E1E2E" if dark else "#FFFFFF"
    border   = "#555555" if dark else "#CCCCCC"
    text_col = "#CDD6F4" if dark else "#333333"

    seen_node_types, seen_edge_types = _legend_items(layout, edges)
    rows = len(seen_node_types) + len(seen_edge_types)
    if rows == 0:
        return
    lw, lh = _legend_dims(seen_node_types, seen_edge_types)

    # Position in the gutter that render() reserved.
    # Right-side gutters: lx = vw - _LEGEND_GAP - lw
    # Left-side gutters:  lx = _LEGEND_GAP
    # Vertical: top aligns near top margin; bottom aligns near bottom.
    if ann.position in ("top-right", "bottom-right"):
        lx = vw - _LEGEND_GAP - lw
    else:
        lx = _LEGEND_GAP
    if ann.position in ("top-left", "top-right"):
        ly = _LEGEND_GAP
    else:
        ly = vh - _LEGEND_GAP - lh

    # Background box.
    g.append(dw.Rectangle(lx, ly, lw, lh,
                          fill=bg, stroke=border, stroke_width=1, rx=4, ry=4))

    y = ly + _LEGEND_PAD
    # Node type swatches.
    for ntype in seen_node_types:
        style = node_styles.get(ntype, node_styles.get("default", NodeStyle()))
        fill   = style.fill if style.fill != "none" else bg
        stroke = style.stroke
        display = ann.labels.get(ntype, ntype)
        g.append(dw.Rectangle(lx + _LEGEND_PAD, y, SWATCH_W, SWATCH_H,
                              fill=fill, stroke=stroke, stroke_width=1, rx=2, ry=2))
        if style.badge:
            _render_kind_badge(g, lx + _LEGEND_PAD, y, style.badge)
        g.append(dw.Text(display, 10, lx + TEXT_X, y + SWATCH_H / 2,
                         font_family=LABEL_FONT, fill=text_col,
                         dominant_baseline="central"))
        y += _LEGEND_ROW

    # Edge type line samples.
    for etype in seen_edge_types:
        es = edge_styles.get(etype, edge_styles.get("default", EdgeStyle()))
        line_kwargs: dict = dict(stroke=es.stroke, stroke_width=es.stroke_width)
        if es.stroke_dash:
            line_kwargs["stroke_dasharray"] = es.stroke_dash
        display = ann.labels.get(etype, etype)
        mid_y = y + SWATCH_H / 2
        g.append(dw.Line(lx + _LEGEND_PAD, mid_y,
                         lx + _LEGEND_PAD + SWATCH_W, mid_y, **line_kwargs))
        # Arrowhead nub — mirrors the arrowhead channel (ADR-004):
        # filled (committed), open (fire-and-forget V), hollow
        # (generalization triangle, background-filled), none (bare line).
        ah = 5
        if es.arrowhead != "none":
            nub_fill = {"filled": es.stroke,
                        "hollow": bg}.get(es.arrowhead, "none")
            g.append(dw.Lines(
                lx + _LEGEND_PAD + SWATCH_W - ah, mid_y - ah / 2,
                lx + _LEGEND_PAD + SWATCH_W,      mid_y,
                lx + _LEGEND_PAD + SWATCH_W - ah, mid_y + ah / 2,
                fill=nub_fill, close=(es.arrowhead == "hollow"),
                stroke=es.stroke, stroke_width=es.stroke_width,
            ))
        g.append(dw.Text(display, 10, lx + TEXT_X, mid_y,
                         font_family=LABEL_FONT, fill=text_col,
                         dominant_baseline="central"))
        y += _LEGEND_ROW


# ---------------------------------------------------------------------------
# Convenience: render both modes
# ---------------------------------------------------------------------------

def render_both(
    routed: RoutedLayout,
    model: Model,
    view: DiagramView,
) -> tuple[str, str]:
    """Return (light_svg, dark_svg)."""
    light = render(routed, model, view, dark=False)
    dark  = render(routed, model, view, dark=True)
    return light, dark
