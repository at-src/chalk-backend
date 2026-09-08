"""Collision-aware layout for cumulative model-generated board operations."""

from __future__ import annotations

from math import hypot
from typing import Any


Bounds = tuple[float, float, float, float]
TEXT_CANDIDATES = ((0, 0), (0, 6), (0, -7), (0, 12), (14, 0), (-14, 0), (16, 8), (-16, 8), (0, 18), (20, -8))
LABEL_CANDIDATES = ((0, -4), (0, 5), (8, -4), (-8, -4), (10, 4), (-10, 4), (0, -9), (0, 10), (0, -14), (16, 0), (-16, 0))
SHAPE_CANDIDATES = ((0, 0), (0, 7), (9, 0), (-9, 0), (0, -8), (12, 9), (-12, 9), (0, 15), (18, 0), (-18, 0))
PRESERVE_MODEL_LAYOUT = True


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, float(value)))


def _point(value: dict[str, Any] | None, *, lower_y: float = 4) -> dict[str, float] | None:
    if not value:
        return None
    return {"x": _clamp(value.get("x", 50), 3, 97), "y": _clamp(value.get("y", 38), lower_y, 72)}


def _copy_point(point: dict[str, float]) -> dict[str, float]:
    return {"x": point["x"], "y": point["y"]}


def _shift_with_shapes(point: dict[str, float], displacements: list[tuple[Bounds, float, float]]) -> dict[str, float]:
    for (left, top, right, bottom), dx, dy in reversed(displacements):
        if left - 1.5 <= point["x"] <= right + 1.5 and top - 1.5 <= point["y"] <= bottom + 1.5:
            return {"x": _clamp(point["x"] + dx, 3, 97), "y": _clamp(point["y"] + dy, 16, 72)}
    return point


def _overlap_area(first: Bounds, second: Bounds) -> float:
    return max(0.0, min(first[2], second[2]) - max(first[0], second[0])) * max(0.0, min(first[3], second[3]) - max(first[1], second[1]))


def _score(box: Bounds, placed: list[tuple[float, float, float, float, float]]) -> float:
    return sum(_overlap_area(box, item[:4]) * item[4] for item in placed)


def _text_box(operation: dict[str, Any], at: dict[str, float] | None = None) -> Bounds | None:
    point = at or operation.get("at")
    if not point:
        return None
    if operation.get("op") == "equation":
        latex = str(operation.get("latex") or "")
        width = float(operation.get("width") or 42)
        rows = max(1, latex.count(r"\\") + latex.count(r"\begin{aligned}") + 1)
        height = min(22, 5.5 * rows)
        left = point["x"] - width / 2 if operation.get("align") == "center" else point["x"]
        return left, point["y"] - height / 2, left + width, point["y"] + height / 2
    text = str(operation.get("text") or "")
    size = operation.get("size") or "m"
    char_width = {"s": 1.25, "m": 1.7, "l": 2.05}.get(size, 1.7)
    width = min(46, max(8, len(text) * char_width))
    lines = max(1, int((width - 1) // 38) + 1)
    height = {"s": 3.6, "m": 4.8, "l": 6.2}.get(size, 4.8) * lines
    left = point["x"] - width / 2 if operation.get("align") == "center" else point["x"]
    return left, point["y"] - height / 2, left + width, point["y"] + height / 2


def _shape_box(operation: dict[str, Any]) -> Bounds | None:
    point = operation.get("at")
    if operation.get("op") in {"box", "ellipse"} and point:
        return point["x"], point["y"], point["x"] + float(operation.get("width") or 12), point["y"] + float(operation.get("height") or 8)
    if operation.get("op") == "dot" and point:
        return point["x"] - 2.2, point["y"] - 2.2, point["x"] + 2.2, point["y"] + 2.2
    if operation.get("op") == "axes" and point:
        return point["x"], point["y"], point["x"] + float(operation["width"]), point["y"] + float(operation["height"])
    if operation.get("op") == "notes" and point:
        width = _clamp(operation.get("width") or 25, 18, 40)
        height = 7.2 + len(operation.get("lines") or []) * 4.2
        operation["width"] = width
        operation["height"] = height
        return point["x"], point["y"] - 5, point["x"] + width, point["y"] - 5 + height
    if operation.get("op") == "polygon" and operation.get("points"):
        xs = [point["x"] for point in operation["points"]]
        ys = [point["y"] for point in operation["points"]]
        return min(xs), min(ys), max(xs), max(ys)
    if operation.get("op") == "sketch" and operation.get("strokes"):
        points = [point for stroke in operation["strokes"] for point in stroke.get("points") or []]
        if points:
            xs = [point["x"] for point in points]
            ys = [point["y"] for point in points]
            return min(xs), min(ys), max(xs), max(ys)
    return None


def _register_operation(operation: dict[str, Any], placed: list[tuple[float, float, float, float, float]], solids: list[Bounds]) -> None:
    box = _shape_box(operation)
    if box:
        region_like = operation.get("op") in {"box", "ellipse"} and (box[2] - box[0] > 32 or box[3] - box[1] > 18)
        if not region_like:
            placed.append((*box, 1.0))
        if not region_like and operation.get("op") in {"box", "ellipse", "axes", "notes", "polygon"}:
            solids.append(box)
    text_box = _text_box(operation)
    if text_box:
        placed.append((*text_box, 1.0))
    if operation.get("op") in {"line", "arrow"} and operation.get("start") and operation.get("end"):
        for point in _samples(operation["start"], operation["end"]):
            placed.append((point["x"] - 1.5, point["y"] - 1.5, point["x"] + 1.5, point["y"] + 1.5, 0.15))
    if operation.get("op") == "curve":
        for point in operation.get("points") or []:
            placed.append((point["x"] - 1.5, point["y"] - 1.5, point["x"] + 1.5, point["y"] + 1.5, 0.15))
    if operation.get("op") == "sketch":
        for stroke in operation.get("strokes") or []:
            for point in stroke.get("points") or []:
                placed.append((point["x"] - 1.5, point["y"] - 1.5, point["x"] + 1.5, point["y"] + 1.5, 0.15))
    label = str(operation.get("label") or "")[:32]
    label_at = operation.get("label_at")
    if label and label_at:
        width = min(30, max(8, len(label) * 1.45))
        placed.append((label_at["x"] - width / 2, label_at["y"] - 2.8, label_at["x"] + width / 2, label_at["y"] + 2.8, 1.0))


def occupied_coordinate_ledger(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Describe visible board footprints as unavailable coordinate rectangles."""
    ledger: list[dict[str, Any]] = []
    for operation in operations:
        kind = str(operation.get("op") or "")
        if kind == "clear":
            ledger = []
            continue
        boxes: list[Bounds] = []
        primary_box = _shape_box(operation) or _text_box(operation)
        if primary_box:
            boxes.append(primary_box)
        elif kind in {"line", "arrow"} and operation.get("start") and operation.get("end"):
            start, end = operation["start"], operation["end"]
            boxes.append((min(start["x"], end["x"]) - 2, min(start["y"], end["y"]) - 2, max(start["x"], end["x"]) + 2, max(start["y"], end["y"]) + 2))
        elif kind == "curve" and operation.get("points"):
            xs = [point["x"] for point in operation["points"]]
            ys = [point["y"] for point in operation["points"]]
            boxes.append((min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2))
        elif kind == "callout" and operation.get("around") and operation.get("target"):
            around, target = operation["around"], operation["target"]
            boxes.append((min(around["x"], target["x"]) - 3, min(around["y"], target["y"]) - 3, max(around["x"], target["x"]) + 3, max(around["y"], target["y"]) + 3))
        label = str(operation.get("label") or "")
        label_at = operation.get("label_at")
        if label and label_at:
            width = min(30, max(8, len(label) * 1.45))
            boxes.append((label_at["x"] - width / 2, label_at["y"] - 2.8, label_at["x"] + width / 2, label_at["y"] + 2.8))
        if not boxes:
            continue
        ledger.append({
            "id": str(operation.get("id") or "")[:48],
            "type": kind,
            "rectangles": [[round(_clamp(left, 0, 100), 1), round(_clamp(top, 0, 75), 1), round(_clamp(right, 0, 100), 1), round(_clamp(bottom, 0, 75), 1)] for left, top, right, bottom in boxes],
        })
    return ledger[-40:]


def _fit_text_point(point: dict[str, float], operation: dict[str, Any]) -> dict[str, float]:
    box = _text_box(operation, point)
    if not box:
        return point
    width, height = box[2] - box[0], box[3] - box[1]
    if operation.get("align") == "center":
        fitted_x = _clamp(point["x"], 3 + width / 2, 97 - width / 2)
    else:
        fitted_x = _clamp(point["x"], 3, 97 - width)
    return {"x": fitted_x, "y": _clamp(point["y"], 5 + height / 2, 71 - height / 2)}


def _free_spot(box_at: Any, start: dict[str, float], placed: list[tuple[float, float, float, float, float]], candidates: tuple[tuple[int, int], ...]) -> tuple[dict[str, float], Bounds, float]:
    best: tuple[dict[str, float], Bounds, float] | None = None
    for dx, dy in candidates:
        point = {"x": _clamp(start["x"] + dx, 3, 97), "y": _clamp(start["y"] + dy, 4, 72)}
        box = box_at(point)
        score = _score(box, placed)
        if score <= 0.5:
            return point, box, score
        if best is None or score < best[2]:
            best = point, box, score
    assert best is not None
    return best


def _scan_board(box_at: Any, start: dict[str, float], placed: list[tuple[float, float, float, float, float]], *, y_start: int = 16) -> tuple[dict[str, float], Bounds, float]:
    best: tuple[dict[str, float], Bounds, float] | None = None
    for y in range(y_start, 70, 4):
        for x in range(3, 96, 4):
            point = {"x": float(x), "y": float(y)}
            box = box_at(point)
            score = _score(box, placed) + 0.025 * (abs(x - start["x"]) + abs(y - start["y"]))
            if best is None or score < best[2]:
                best = point, box, score
    assert best is not None
    return best


def _samples(start: dict[str, float], end: dict[str, float], step: float = 5) -> list[dict[str, float]]:
    count = max(1, int(hypot(end["x"] - start["x"], end["y"] - start["y"]) / step))
    return [{"x": start["x"] + (end["x"] - start["x"]) * index / count, "y": start["y"] + (end["y"] - start["y"]) * index / count} for index in range(count + 1)]


def _segment_distance(point: dict[str, float], start: dict[str, float], end: dict[str, float]) -> float:
    dx, dy = end["x"] - start["x"], end["y"] - start["y"]
    if not dx and not dy:
        return hypot(point["x"] - start["x"], point["y"] - start["y"])
    ratio = _clamp(((point["x"] - start["x"]) * dx + (point["y"] - start["y"]) * dy) / (dx * dx + dy * dy), 0, 1)
    return hypot(point["x"] - (start["x"] + ratio * dx), point["y"] - (start["y"] + ratio * dy))


def _merge_redundant_strokes(operations: list[dict[str, Any]]) -> None:
    strokes = [operation for operation in operations if operation.get("op") in {"line", "arrow"} and operation.get("start") and operation.get("end")]
    for index, first in enumerate(strokes):
        if first.get("_drop"):
            continue
        for second in strokes[index + 1:]:
            if second.get("_drop"):
                continue
            first_length = hypot(first["end"]["x"] - first["start"]["x"], first["end"]["y"] - first["start"]["y"])
            second_length = hypot(second["end"]["x"] - second["start"]["x"], second["end"]["y"] - second["start"]["y"])
            if min(first_length, second_length) < 2:
                continue
            longer, shorter = (first, second) if first_length >= second_length else (second, first)
            longer_length = max(first_length, second_length)
            if max(_segment_distance(shorter["start"], longer["start"], longer["end"]), _segment_distance(shorter["end"], longer["start"], longer["end"])) > 1.8:
                continue
            dx, dy = longer["end"]["x"] - longer["start"]["x"], longer["end"]["y"] - longer["start"]["y"]
            projections = [((point["x"] - longer["start"]["x"]) * dx + (point["y"] - longer["start"]["y"]) * dy) / (longer_length * longer_length) for point in (shorter["start"], shorter["end"])]
            overlap = max(0.0, min(1.0, max(projections)) - max(0.0, min(projections))) * longer_length
            if overlap < min(first_length, second_length) * 0.7:
                continue
            arrow = first if first.get("op") == "arrow" else second if second.get("op") == "arrow" else None
            if arrow and longer.get("op") == "line":
                arrow_dx = arrow["end"]["x"] - arrow["start"]["x"]
                arrow_dy = arrow["end"]["y"] - arrow["start"]["y"]
                if dx * arrow_dx + dy * arrow_dy < 0:
                    longer["start"], longer["end"] = longer["end"], longer["start"]
                longer["op"] = "arrow"
            if not longer.get("label") and shorter.get("label"):
                longer["label"] = shorter["label"]
            shorter["_drop"] = True


def operations_near_point(operations: list[dict[str, Any]], x: float, y: float, limit: int = 3) -> list[dict[str, str]]:
    """Resolve a board click to the nearest meaningful drawn elements."""
    point = {"x": float(x), "y": float(y)}
    ranked: list[tuple[float, dict[str, str]]] = []
    for operation in operations:
        kind = str(operation.get("op") or "")
        if kind == "clear":
            continue
        box = _shape_box(operation) or _text_box(operation)
        if box:
            nearest_x = _clamp(point["x"], box[0], box[2])
            nearest_y = _clamp(point["y"], box[1], box[3])
            distance = hypot(point["x"] - nearest_x, point["y"] - nearest_y)
        elif kind in {"line", "arrow"} and operation.get("start") and operation.get("end"):
            distance = _segment_distance(point, operation["start"], operation["end"])
        elif kind == "curve" and len(operation.get("points") or []) > 1:
            points = operation["points"]
            distance = min(_segment_distance(point, points[index], points[index + 1]) for index in range(len(points) - 1))
        elif kind == "callout" and operation.get("around") and operation.get("target"):
            distance = min(hypot(point["x"] - operation["around"]["x"], point["y"] - operation["around"]["y"]), _segment_distance(point, operation["around"], operation["target"]))
        else:
            continue
        label = operation.get("label") or operation.get("text") or operation.get("latex") or operation.get("title") or kind
        ranked.append((distance, {"id": str(operation.get("id") or ""), "type": kind, "label": str(label)[:90]}))
    return [item for distance, item in sorted(ranked, key=lambda pair: pair[0])[:limit] if distance <= 12]


def operations_in_bounds(operations: list[dict[str, Any]], left: float, top: float, right: float, bottom: float, limit: int = 6) -> list[dict[str, str]]:
    """Resolve a freehand selection to meaningful elements intersecting its bounds."""
    selection = (min(left, right), min(top, bottom), max(left, right), max(top, bottom))
    resolved: list[dict[str, str]] = []
    for operation in operations:
        kind = str(operation.get("op") or "")
        if kind == "clear":
            continue
        box = _shape_box(operation) or _text_box(operation)
        if box is None and kind in {"line", "arrow"} and operation.get("start") and operation.get("end"):
            box = (min(operation["start"]["x"], operation["end"]["x"]) - 1.5, min(operation["start"]["y"], operation["end"]["y"]) - 1.5, max(operation["start"]["x"], operation["end"]["x"]) + 1.5, max(operation["start"]["y"], operation["end"]["y"]) + 1.5)
        elif box is None and kind == "curve" and operation.get("points"):
            xs = [point["x"] for point in operation["points"]]
            ys = [point["y"] for point in operation["points"]]
            box = (min(xs) - 1.5, min(ys) - 1.5, max(xs) + 1.5, max(ys) + 1.5)
        elif box is None and kind == "callout" and operation.get("around") and operation.get("target"):
            box = (min(operation["around"]["x"], operation["target"]["x"]) - 3, min(operation["around"]["y"], operation["target"]["y"]) - 3, max(operation["around"]["x"], operation["target"]["x"]) + 3, max(operation["around"]["y"], operation["target"]["y"]) + 3)
        if box is None or _overlap_area(selection, box) <= 0:
            continue
        label = operation.get("label") or operation.get("text") or operation.get("latex") or operation.get("title") or kind
        resolved.append({"id": str(operation.get("id") or ""), "type": kind, "label": str(label)[:90]})
        if len(resolved) >= limit:
            break
    return resolved


def board_should_turn_page(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> bool:
    """Start a clean board only when the next beat cannot be laid out cleanly."""
    visible = [operation for operation in existing if operation.get("op") != "clear"]
    existing_equations = [operation for operation in visible if operation.get("op") == "equation" and operation.get("at")]
    incoming_equations = [operation for operation in incoming if operation.get("op") == "equation"]
    if incoming_equations and existing_equations and max(operation["at"]["y"] for operation in existing_equations) >= 50:
        return True
    if len(visible) < 10:
        return False

    content = [operation for operation in incoming if operation.get("op") != "clear"]
    fitted = sanitize_operations(content, existing_operations=visible)
    if len(fitted) < len(content):
        return True

    existing_obstacles: list[tuple[float, float, float, float, float]] = []
    incoming_obstacles: list[tuple[float, float, float, float, float]] = []
    existing_solids: list[Bounds] = []
    incoming_solids: list[Bounds] = []
    for operation in visible:
        _register_operation(dict(operation), existing_obstacles, existing_solids)
    for operation in fitted:
        _register_operation(dict(operation), incoming_obstacles, incoming_solids)
    def occupied_ratio(operations: list[dict[str, Any]]) -> float:
        columns, rows = 24, 14
        occupied: set[tuple[int, int]] = set()
        for operation in operations:
            box = _shape_box(operation) or _text_box(operation)
            if box:
                left = max(0, min(columns - 1, int(box[0] / 100 * columns)))
                right = max(0, min(columns - 1, int(box[2] / 100 * columns)))
                top = max(0, min(rows - 1, int(max(14, box[1]) / 75 * rows)))
                bottom = max(0, min(rows - 1, int(box[3] / 75 * rows)))
                for row in range(top, bottom + 1):
                    for column in range(left, right + 1):
                        occupied.add((column, row))
            elif operation.get("op") in {"line", "arrow"} and operation.get("start") and operation.get("end"):
                for point in _samples(operation["start"], operation["end"], 3):
                    occupied.add((max(0, min(columns - 1, int(point["x"] / 100 * columns))), max(0, min(rows - 1, int(point["y"] / 75 * rows)))))
            elif operation.get("op") == "curve":
                for point in operation.get("points") or []:
                    occupied.add((max(0, min(columns - 1, int(point["x"] / 100 * columns))), max(0, min(rows - 1, int(point["y"] / 75 * rows)))))
        usable_cells = columns * (rows - 2)
        return len(occupied) / usable_cells

    return occupied_ratio([*visible, *fitted]) >= 0.88


def page_start_is_self_contained(operations: list[dict[str, Any]]) -> bool:
    """Reject page turns that would leave dependent marks without their diagram."""
    kinds = {str(operation.get("op") or "") for operation in operations}
    dependent = kinds & {"curve", "callout", "highlight", "underline"}
    anchors = kinds & {"line", "arrow", "box", "ellipse", "polygon", "sketch", "axes"}
    return not dependent or bool(anchors)


def _snap_to_shape_edge(point: dict[str, float], other: dict[str, float], solids: list[Bounds]) -> dict[str, float]:
    for x1, y1, x2, y2 in reversed(solids):
        if not (x1 <= point["x"] <= x2 and y1 <= point["y"] <= y2) or x2 - x1 > 44 or y2 - y1 > 24:
            continue
        if other["x"] >= x2:
            return {"x": x2, "y": _clamp(other["y"], y1, y2)}
        if other["x"] <= x1:
            return {"x": x1, "y": _clamp(other["y"], y1, y2)}
        if other["y"] <= y1:
            return {"x": _clamp(other["x"], x1, x2), "y": y1}
        if other["y"] >= y2:
            return {"x": _clamp(other["x"], x1, x2), "y": y2}
        return point
    return point


def _same_shape(first: dict[str, float], second: dict[str, float], solids: list[Bounds]) -> bool:
    return any(x1 <= first["x"] <= x2 and y1 <= first["y"] <= y2 and x1 <= second["x"] <= x2 and y1 <= second["y"] <= y2 for x1, y1, x2, y2 in solids)


def _snap_to_near_shape(point: dict[str, float], direction: dict[str, float], solids: list[Bounds]) -> dict[str, float]:
    best: tuple[float, dict[str, float]] | None = None
    for x1, y1, x2, y2 in solids:
        if x2 - x1 > 44 or y2 - y1 > 24:
            continue
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        if (cx - point["x"]) * direction["x"] + (cy - point["y"]) * direction["y"] <= 0:
            continue
        nearest = {"x": _clamp(point["x"], x1, x2), "y": _clamp(point["y"], y1, y2)}
        distance = hypot(point["x"] - nearest["x"], point["y"] - nearest["y"])
        if distance <= 12 and (best is None or distance < best[0]):
            best = distance, nearest
    return best[1] if best else point


def _place_label(operation: dict[str, Any], placed: list[tuple[float, float, float, float, float]]) -> None:
    label = str(operation.get("label") or "")[:28]
    if not label:
        return
    if operation.get("op") in {"line", "arrow"}:
        start, end = operation.get("start"), operation.get("end")
        if not start or not end:
            return
        origin = {"x": (start["x"] + end["x"]) / 2, "y": (start["y"] + end["y"]) / 2}
    elif operation.get("op") == "curve" and operation.get("points"):
        points = operation["points"]
        origin = points[len(points) // 2]
    else:
        point = operation.get("at")
        if not point:
            return
        origin = {"x": point["x"] + 3, "y": point["y"] - 3}
    width = min(30, max(8, len(label) * 1.45))

    def label_box(point: dict[str, float]) -> Bounds:
        fitted = {"x": _clamp(point["x"], 2 + width / 2, 98 - width / 2), "y": _clamp(point["y"], 17, 70)}
        return fitted["x"] - width / 2, fitted["y"] - 2.4, fitted["x"] + width / 2, fitted["y"] + 2.4

    candidates = LABEL_CANDIDATES[:7] if operation.get("op") == "dot" else LABEL_CANDIDATES
    point, box, score = _free_spot(label_box, origin, placed, candidates)
    if score > 1.5:
        point, box, score = _scan_board(label_box, origin, placed)
    if score > 3.5 or operation.get("op") == "dot" and hypot(point["x"] - operation["at"]["x"], point["y"] - operation["at"]["y"]) > 13:
        operation["label"] = None
        return
    operation["label_at"] = {"x": _clamp(point["x"], 2 + width / 2, 98 - width / 2), "y": _clamp(point["y"], 17, 70)}
    placed.append((box[0], box[1], box[2], box[3], 1.0))


def sanitize_operations(operations: list[dict[str, Any]], existing_operations: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Normalize one beat while respecting everything already on the board."""
    normalized: list[dict[str, Any]] = []
    for raw in operations:
        operation = dict(raw)
        operation["at"] = _point(operation.get("at"), lower_y=16)
        operation["start"] = _point(operation.get("start"), lower_y=16)
        operation["end"] = _point(operation.get("end"), lower_y=16)
        operation["around"] = _point(operation.get("around"), lower_y=16)
        operation["target"] = _point(operation.get("target"), lower_y=16)
        operation["label_at"] = _point(operation.get("label_at"), lower_y=16)
        operation["points"] = [_point(point, lower_y=16) for point in operation.get("points") or []]
        if operation.get("op") == "sketch":
            operation["strokes"] = [{"points": [_point(point, lower_y=16) for point in stroke.get("points") or []], "closed": bool(stroke.get("closed"))} for stroke in operation.get("strokes") or []]
        if operation.get("op") == "text":
            operation["text"] = str(operation.get("text") or "")[:110]
            if len(operation["text"]) > 32 and operation.get("size") == "l":
                operation["size"] = "m"
        if operation.get("op") == "equation":
            operation["latex"] = str(operation.get("latex") or "")[:240]
            operation["width"] = _clamp(operation.get("width") or 42, 10, 82)
        if operation.get("op") == "notes":
            operation["width"] = _clamp(operation.get("width") or 25, 18, 40)
            operation["height"] = 7.2 + len(operation.get("lines") or []) * 4.2
        if operation.get("op") in {"box", "ellipse", "axes"} and operation["at"]:
            operation["width"] = _clamp(operation.get("width") or 12, 8, 96 - operation["at"]["x"])
            operation["height"] = _clamp(operation.get("height") or 8, 6, 72 - operation["at"]["y"])
        normalized.append(operation)

    if PRESERVE_MODEL_LAYOUT:
        return [operation for operation in normalized if operation.get("op") not in {"line", "arrow"} or not operation.get("start") or not operation.get("end") or hypot(operation["end"]["x"] - operation["start"]["x"], operation["end"]["y"] - operation["start"]["y"]) >= 0.75]

    placed: list[tuple[float, float, float, float, float]] = []
    solids: list[Bounds] = []
    displacements: list[tuple[Bounds, float, float]] = []
    for operation in existing_operations or []:
        _register_operation(operation, placed, solids)
    for operation in normalized:
        if operation.get("op") == "sketch":
            box = _shape_box(operation)
            if box:
                placed.append((*box, 0.7))

    # Pass 1: shapes claim space.  If the requested spot is busy, use the
    # closest free candidate or a whole-board scan.
    for operation in normalized:
        if operation.get("op") not in {"box", "ellipse", "axes", "notes", "polygon"}:
            continue
        box = _shape_box(operation)
        if not box:
            continue
        original_box = box
        region_like = operation.get("op") in {"box", "ellipse"} and (box[2] - box[0] > 32 or box[3] - box[1] > 18)
        if region_like:
            width, height = box[2] - box[0], box[3] - box[1]
            original_at = _copy_point(operation["at"])
            operation["at"] = {"x": _clamp(operation["at"]["x"], 3, 97 - width), "y": _clamp(operation["at"]["y"], 16, 72 - height)}
            if operation["at"] != original_at:
                displacements.append((original_box, operation["at"]["x"] - original_at["x"], operation["at"]["y"] - original_at["y"]))
            continue
        if operation["op"] in {"box", "ellipse", "axes", "notes"}:
            start = _copy_point(operation["at"])
            width, height = box[2] - box[0], box[3] - box[1]

            def shape_box(point: dict[str, float]) -> Bounds:
                fitted_x = _clamp(point["x"], 3, 97 - width)
                fitted_y = _clamp(point["y"], 16, 72 - height)
                return fitted_x, fitted_y, fitted_x + width, fitted_y + height

            original_score = _score(shape_box(start), placed)
            if original_score <= 3:
                point, candidate, score = start, shape_box(start), original_score
            else:
                point, candidate, score = _free_spot(shape_box, start, placed, SHAPE_CANDIDATES)
            if score > 5:
                point, candidate, score = _scan_board(shape_box, start, placed)
            if score > 14:
                operation["_drop"] = True
                continue
            operation["at"] = {"x": _clamp(point["x"], 3, 97 - width), "y": _clamp(point["y"], 16, 72 - height)}
            box = _shape_box(operation)
            dx, dy = operation["at"]["x"] - start["x"], operation["at"]["y"] - start["y"]
            if dx or dy:
                displacements.append((original_box, dx, dy))
        assert box is not None
        placed.append((*box, 1.0))
        solids.append(box)

    # Dependent marks retain their relationship to any shape moved above.
    # Dots are intentionally not collision-relocated: a dot inside a graph or
    # shape is semantic data, not a competing card.
    for operation in normalized:
        if operation.get("op") == "dot" and operation.get("at"):
            operation["at"] = _shift_with_shapes(operation["at"], displacements)
            dot_box = _shape_box(operation)
            if dot_box:
                placed.append((*dot_box, 0.65))
        elif operation.get("op") in {"highlight", "underline"} and operation.get("at"):
            operation["at"] = _shift_with_shapes(operation["at"], displacements)
        elif operation.get("op") == "callout":
            if operation.get("around"):
                operation["around"] = _shift_with_shapes(operation["around"], displacements)
            if operation.get("target"):
                operation["target"] = _shift_with_shapes(operation["target"], displacements)

    # Pass 2: lines follow their intended targets, avoid drawing through a
    # solid shape, and become low-weight obstacles for later labels/text.
    for operation in normalized:
        if operation.get("op") not in {"line", "arrow"} or not operation.get("start") or not operation.get("end"):
            continue
        operation["start"] = _shift_with_shapes(operation["start"], displacements)
        operation["end"] = _shift_with_shapes(operation["end"], displacements)
        if operation["op"] == "arrow":
            if _same_shape(operation["start"], operation["end"], solids):
                operation["_drop"] = True
                continue
            operation["start"] = _snap_to_shape_edge(operation["start"], operation["end"], solids)
            operation["end"] = _snap_to_shape_edge(operation["end"], operation["start"], solids)
            direction = {"x": operation["end"]["x"] - operation["start"]["x"], "y": operation["end"]["y"] - operation["start"]["y"]}
            if hypot(direction["x"], direction["y"]) < 2:
                operation["_drop"] = True
                continue
            operation["start"] = _snap_to_near_shape(operation["start"], {"x": -direction["x"], "y": -direction["y"]}, solids)
            operation["end"] = _snap_to_near_shape(operation["end"], direction, solids)
        for point in _samples(operation["start"], operation["end"]):
            placed.append((point["x"] - 2.1, point["y"] - 2.1, point["x"] + 2.1, point["y"] + 2.1, 0.22))
    axes = next((item for item in normalized if item.get("op") == "axes" and item.get("at")), None)
    for operation in normalized:
        if operation.get("op") == "curve":
            operation["points"] = [_shift_with_shapes(point, displacements) for point in operation.get("points") or []]
            curve_label = str(operation.get("label") or "").lower()
            if axes and operation["points"] and any(word in curve_label for word in ("projectile", "trajectory", "ball", "flight")):
                baseline = axes["at"]["y"] + axes["height"]
                axis_left = axes["at"]["x"]
                axis_right = axis_left + axes["width"]
                if axis_left <= operation["points"][-1]["x"] <= axis_right:
                    operation["points"][-1]["y"] = baseline
            for point in operation.get("points") or []:
                placed.append((point["x"] - 2.1, point["y"] - 2.1, point["x"] + 2.1, point["y"] + 2.1, 0.22))

    _merge_redundant_strokes(normalized)

    # Pass 3: text and labels get the strongest collision protection.  A label
    # that cannot be made readable is omitted instead of being painted atop a
    # diagram; narration still conveys it.
    for operation in normalized:
        if operation.get("op") not in {"text", "equation"} or not operation.get("at"):
            continue
        origin = _copy_point(operation["at"])

        def text_box(point: dict[str, float]) -> Bounds:
            return _text_box(operation, _fit_text_point(point, operation))  # type: ignore[return-value]

        original = _fit_text_point(origin, operation)
        original_box = text_box(original)
        original_score = _score(original_box, placed)
        if original_score <= 2.5:
            point, box, score = original, original_box, original_score
        else:
            point, box, score = _free_spot(text_box, origin, placed, TEXT_CANDIDATES)
        if score > 4:
            point, box, score = _scan_board(text_box, origin, placed)
        point = _fit_text_point(point, operation)
        box = text_box(point)
        if score > 12:
            operation["_drop"] = True
            continue
        operation["at"] = point
        placed.append((box[0] - 1.5, box[1] - 1.5, box[2] + 1.5, box[3] + 1.5, 1.0))

    for operation in normalized:
        if operation.get("op") in {"line", "arrow", "dot", "curve"} and not operation.get("_drop"):
            _place_label(operation, placed)

    for operation in normalized:
        if operation.get("op") != "callout" or not operation.get("target"):
            continue
        label = str(operation.get("label") or "")[:44]
        width = min(34, max(10, len(label) * 1.35))
        origin = operation["target"]

        def callout_box(point: dict[str, float]) -> Bounds:
            fitted = {"x": _clamp(point["x"], 3, 97 - width), "y": _clamp(point["y"], 18, 69)}
            return fitted["x"], fitted["y"] - 3, fitted["x"] + width, fitted["y"] + 2

        point, box, score = _free_spot(callout_box, origin, placed, LABEL_CANDIDATES)
        if score > 1.5:
            point, box, score = _scan_board(callout_box, origin, placed)
        operation["target"] = {"x": _clamp(point["x"], 3, 97 - width), "y": _clamp(point["y"], 18, 69)}
        placed.append((*box, 1.0))

    return [operation for operation in normalized if not operation.get("_drop")]
