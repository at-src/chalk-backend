from __future__ import annotations

from typing import Any


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, float(value)))


def _point(value: dict[str, Any] | None, *, lower_y: float = 4) -> dict[str, float] | None:
    if not value:
        return None
    return {"x": _clamp(value.get("x", 50), 3, 97), "y": _clamp(value.get("y", 38), lower_y, 72)}


def _bbox(operation: dict[str, Any]) -> tuple[float, float, float, float] | None:
    if operation["op"] == "text" and operation.get("at"):
        text = str(operation.get("text") or "")
        width = min(46, max(8, len(text) * (1.55 if operation.get("size") == "s" else 1.85)))
        height = 3.5 + max(0, (len(text) - 32) // 32) * 4.5
        x, y = operation["at"]["x"], operation["at"]["y"]
        return x, y - height, min(98, x + width), y + 1.2
    if operation["op"] in {"box", "ellipse"} and operation.get("at"):
        x, y = operation["at"]["x"], operation["at"]["y"]
        return x, y, min(98, x + float(operation.get("width") or 12)), min(73, y + float(operation.get("height") or 8))
    if operation["op"] == "dot" and operation.get("at"):
        x, y = operation["at"]["x"], operation["at"]["y"]
        return x - 2, y - 2, x + 2, y + 2
    return None


def _overlaps(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> bool:
    return first[0] < second[2] - 1 and first[2] > second[0] + 1 and first[1] < second[3] - 1 and first[3] > second[1] + 1


def sanitize_operations(operations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep model-supplied board marks inside the canvas and apart from each other."""
    placed: list[tuple[float, float, float, float]] = []
    sanitized: list[dict[str, Any]] = []
    for raw in operations:
        operation = dict(raw)
        operation["at"] = _point(operation.get("at"))
        operation["start"] = _point(operation.get("start"))
        operation["end"] = _point(operation.get("end"))
        if operation["op"] == "text":
            operation["text"] = str(operation.get("text") or "")[:160]
            original = operation["at"] or {"x": 8, "y": 10}
            for x, y in ((original["x"], original["y"]), (original["x"], original["y"] + 7), (original["x"], original["y"] - 7), (7, original["y"]), (52, original["y"]), (7, 62), (52, 62)):
                operation["at"] = {"x": _clamp(x, 4, 94), "y": _clamp(y, 6, 70)}
                box = _bbox(operation)
                if box and not any(_overlaps(box, existing) for existing in placed):
                    break
        box = _bbox(operation)
        if box:
            placed.append(box)
        sanitized.append(operation)
    return sanitized
