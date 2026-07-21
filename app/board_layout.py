"""Collision-aware layout for cumulative model-generated board operations."""

from __future__ import annotations

from math import hypot
from typing import Any


Bounds = tuple[float, float, float, float]
TEXT_CANDIDATES = ((0, 0), (0, 6), (0, -7), (0, 12), (14, 0), (-14, 0), (16, 8), (-16, 8), (0, 18), (20, -8))
LABEL_CANDIDATES = ((0, -4), (0, 5), (8, -4), (-8, -4), (10, 4), (-10, 4), (0, -9), (0, 10), (0, -14), (16, 0), (-16, 0))
SHAPE_CANDIDATES = ((0, 0), (0, 7), (9, 0), (-9, 0), (0, -8), (12, 9), (-12, 9), (0, 15), (18, 0), (-18, 0))


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, float(value)))


def _point(value: dict[str, Any] | None, *, lower_y: float = 4) -> dict[str, float] | None:
    if not value:
        return None
    return {"x": _clamp(value.get("x", 50), 3, 97), "y": _clamp(value.get("y", 38), lower_y, 72)}


def _copy_point(point: dict[str, float]) -> dict[str, float]:
    return {"x": point["x"], "y": point["y"]}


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
        width = min(float(operation.get("width") or 42), max(12, len(latex) * 1.15))
        rows = max(1, latex.count(r"\\") + latex.count(r"\begin{aligned}") + 1)
        height = min(22, 5.5 * rows)
        return point["x"], point["y"] - height / 2, point["x"] + width, point["y"] + height / 2
    text = str(operation.get("text") or "")
    size = operation.get("size") or "m"
    char_width = {"s": 1.25, "m": 1.7, "l": 2.05}.get(size, 1.7)
    width = min(46, max(8, len(text) * char_width))
    lines = max(1, int((width - 1) // 38) + 1)
    height = {"s": 3.6, "m": 4.8, "l": 6.2}.get(size, 4.8) * lines
    return point["x"], point["y"] - height / 2, point["x"] + width, point["y"] + height / 2


def _shape_box(operation: dict[str, Any]) -> Bounds | None:
    point = operation.get("at")
    if operation.get("op") in {"box", "ellipse"} and point:
        return point["x"], point["y"], point["x"] + float(operation.get("width") or 12), point["y"] + float(operation.get("height") or 8)
    if operation.get("op") == "dot" and point:
        return point["x"] - 2.2, point["y"] - 2.2, point["x"] + 2.2, point["y"] + 2.2
    if operation.get("op") == "axes" and point:
        return point["x"], point["y"], point["x"] + float(operation["width"]), point["y"] + float(operation["height"])
    if operation.get("op") == "notes" and point:
        width = min(29, max(18, max([len(str(operation.get("title") or "")), *[len(str(line)) for line in operation.get("lines") or []]]) * 1.2))
        height = 5 + len(operation.get("lines") or []) * 4
        operation["width"] = width
        operation["height"] = height
        return point["x"], point["y"], point["x"] + width, point["y"] + height
    if operation.get("op") == "polygon" and operation.get("points"):
        xs = [point["x"] for point in operation["points"]]
        ys = [point["y"] for point in operation["points"]]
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
    label = str(operation.get("label") or "")[:32]
    label_at = operation.get("label_at")
    if label and label_at:
        width = min(30, max(8, len(label) * 1.45))
        placed.append((label_at["x"] - width / 2, label_at["y"] - 2.8, label_at["x"] + width / 2, label_at["y"] + 2.8, 1.0))


def _fit_text_point(point: dict[str, float], operation: dict[str, Any]) -> dict[str, float]:
    box = _text_box(operation, point)
    if not box:
        return point
    width, height = box[2] - box[0], box[3] - box[1]
    return {"x": _clamp(point["x"], 3, 97 - width), "y": _clamp(point["y"], 5 + height / 2, 71 - height / 2)}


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


def board_should_turn_page(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> bool:
    """Start a clean board only when the next beat cannot be laid out cleanly."""
    visible = [operation for operation in existing if operation.get("op") != "clear"]
    if not visible:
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
    collision_pressure = sum(
        _overlap_area(old[:4], new[:4]) * old[4] * new[4]
        for old in existing_obstacles
        for new in incoming_obstacles
    )
    if collision_pressure > 5.0:
        return True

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

    return occupied_ratio([*visible, *fitted]) >= 0.72


def _cap_arrow(operation: dict[str, Any], max_length: float = 30) -> None:
    start, end = operation.get("start"), operation.get("end")
    if not start or not end:
        return
    length = hypot(end["x"] - start["x"], end["y"] - start["y"])
    if length <= max_length:
        return
    ratio = max_length / length
    operation["start"] = {"x": end["x"] - (end["x"] - start["x"]) * ratio, "y": end["y"] - (end["y"] - start["y"]) * ratio}


def _snap_to_shape_edge(point: dict[str, float], other: dict[str, float], solids: list[Bounds]) -> dict[str, float]:
    for x1, y1, x2, y2 in reversed(solids):
        if not (x1 < point["x"] < x2 and y1 < point["y"] < y2) or x2 - x1 > 44 or y2 - y1 > 24:
            continue
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = other["x"] - cx, other["y"] - cy
        if not dx and not dy:
            return point
        scale = min(abs((x2 - cx) / dx) if dx else 1e9, abs((y2 - cy) / dy) if dy else 1e9)
        return {"x": _clamp(cx + dx * scale, 3, 97), "y": _clamp(cy + dy * scale, 4, 72)}
    return point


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

    point, box, score = _free_spot(label_box, origin, placed, LABEL_CANDIDATES)
    if score > 1.5:
        point, box, score = _scan_board(label_box, origin, placed)
    if score > 3.5:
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
        operation["points"] = [_point(point, lower_y=16) for point in operation.get("points") or []]
        if operation.get("op") == "text":
            operation["text"] = str(operation.get("text") or "")[:110]
            if len(operation["text"]) > 32 and operation.get("size") == "l":
                operation["size"] = "m"
        if operation.get("op") == "equation":
            operation["latex"] = str(operation.get("latex") or "")[:240]
            operation["width"] = _clamp(operation.get("width") or 42, 10, 82)
        if operation.get("op") in {"box", "ellipse", "axes"} and operation["at"]:
            operation["width"] = _clamp(operation.get("width") or 12, 8, 96 - operation["at"]["x"])
            operation["height"] = _clamp(operation.get("height") or 8, 6, 72 - operation["at"]["y"])
        normalized.append(operation)

    placed: list[tuple[float, float, float, float, float]] = []
    solids: list[Bounds] = []
    for operation in existing_operations or []:
        _register_operation(operation, placed, solids)

    # Pass 1: shapes claim space.  If the requested spot is busy, use the
    # closest free candidate or a whole-board scan.
    for operation in normalized:
        if operation.get("op") not in {"box", "ellipse", "dot", "axes", "notes", "polygon"}:
            continue
        box = _shape_box(operation)
        if not box:
            continue
        region_like = operation.get("op") in {"box", "ellipse"} and (box[2] - box[0] > 32 or box[3] - box[1] > 18)
        if region_like:
            width, height = box[2] - box[0], box[3] - box[1]
            operation["at"] = {"x": _clamp(operation["at"]["x"], 3, 97 - width), "y": _clamp(operation["at"]["y"], 16, 72 - height)}
            continue
        if operation["op"] in {"box", "ellipse", "axes", "notes"}:
            start = _copy_point(operation["at"])
            width, height = box[2] - box[0], box[3] - box[1]

            def shape_box(point: dict[str, float]) -> Bounds:
                return point["x"], point["y"], point["x"] + width, point["y"] + height

            point, candidate, score = _free_spot(shape_box, start, placed, SHAPE_CANDIDATES)
            if score > 1:
                point, candidate, score = _scan_board(shape_box, start, placed)
            if score > 6:
                operation["_drop"] = True
                continue
            operation["at"] = {"x": _clamp(point["x"], 3, 97 - width), "y": _clamp(point["y"], 16, 72 - height)}
            box = _shape_box(operation)
        assert box is not None
        placed.append((*box, 1.0))
        solids.append(box)

    # Pass 2: lines follow their intended targets, avoid drawing through a
    # solid shape, and become low-weight obstacles for later labels/text.
    for operation in normalized:
        if operation.get("op") not in {"line", "arrow"} or not operation.get("start") or not operation.get("end"):
            continue
        if operation["op"] == "arrow":
            operation["start"] = _snap_to_shape_edge(operation["start"], operation["end"], solids)
            operation["end"] = _snap_to_shape_edge(operation["end"], operation["start"], solids)
            _cap_arrow(operation)
        for point in _samples(operation["start"], operation["end"]):
            placed.append((point["x"] - 2.1, point["y"] - 2.1, point["x"] + 2.1, point["y"] + 2.1, 0.22))
    for operation in normalized:
        if operation.get("op") == "curve":
            for point in operation.get("points") or []:
                placed.append((point["x"] - 2.1, point["y"] - 2.1, point["x"] + 2.1, point["y"] + 2.1, 0.22))

    # Pass 3: text and labels get the strongest collision protection.  A label
    # that cannot be made readable is omitted instead of being painted atop a
    # diagram; narration still conveys it.
    for operation in normalized:
        if operation.get("op") not in {"text", "equation"} or not operation.get("at"):
            continue
        origin = _copy_point(operation["at"])

        def text_box(point: dict[str, float]) -> Bounds:
            return _text_box(operation, _fit_text_point(point, operation))  # type: ignore[return-value]

        point, box, score = _free_spot(text_box, origin, placed, TEXT_CANDIDATES)
        if score > 0.75:
            point, box, score = _scan_board(text_box, origin, placed)
        point = _fit_text_point(point, operation)
        box = text_box(point)
        if score > 6:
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
