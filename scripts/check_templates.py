#!/usr/bin/env python3
"""Проверка шаблонов форм воды: граф, маска и воспроизводимость.

Что проверяется:

- `graph.json` читается и содержит обязательные ключи; координаты всех узлов и краёв в 0…1;
- на каждый край есть узлы, на которые он ссылается (если ссылается), и есть ровно одна 穴;
- `mask.png` совпадает по пикселям с маской, пересчитанной из графа: шаблон воспроизводим, а не нарисован руками;
- маска не пустая и не залитая: доля воды в разумных пределах;
- у формы с «жемчужинами» число бусин совпадает с заявленным в графе.

Запуск: `python scripts/check_templates.py` (из корня репозитория).
Код возврата 1, если хоть одна проверка не прошла.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "shuilongjing" / "templates"
REQUIRED = ("schema", "id", "source_form", "title_zh", "crop", "canvas", "nodes", "edges")
MIN_WATER, MAX_WATER = 0.02, 0.40


def _renderer():
    spec = importlib.util.spec_from_file_location("render_template",
                                                  ROOT / "scripts" / "render_template.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _in_canvas(value: float) -> bool:
    return -1e-9 <= value <= 1 + 1e-9


def check_template(directory: Path, renderer) -> list[str]:
    """Все проверки одного шаблона. Возвращает список проблем (пустой — всё хорошо)."""
    problems: list[str] = []
    graph_path = directory / "graph.json"
    if not graph_path.exists():
        return [f"{directory.name}: нет graph.json"]
    graph = json.loads(graph_path.read_text(encoding="utf-8"))

    for key in REQUIRED:
        if key not in graph:
            problems.append(f"{directory.name}: в graph.json нет ключа «{key}»")
    if problems:
        return problems

    node_ids = {node["id"] for node in graph["nodes"]}
    for node in graph["nodes"]:
        if not (_in_canvas(node["x"]) and _in_canvas(node["y"])):
            problems.append(f"{directory.name}: узел {node['id']} вне холста")
        if node.get("kind") not in {"entry", "bend", "confluence", "outlet", "xue"}:
            problems.append(f"{directory.name}: узел {node['id']} с незнакомым видом "
                            f"{node.get('kind')!r}")

    xue_edges = [edge for edge in graph["edges"] if edge.get("role") == "xue"]
    if len(xue_edges) != 1:
        problems.append(f"{directory.name}: 穴 должна быть ровно одна, найдено {len(xue_edges)}")

    for edge in graph["edges"]:
        eid = edge.get("id", "?")
        for key in ("from", "to"):
            if key in edge and edge[key] not in node_ids:
                problems.append(f"{directory.name}: край {eid} ссылается на несуществующий "
                                f"узел {edge[key]}")
        if edge.get("role") == "bead":
            if "center" not in edge or "radius" not in edge:
                problems.append(f"{directory.name}: «жемчужина» {eid} без центра или радиуса")
                continue
            cx, cy = edge["center"]
            if not (_in_canvas(cx) and _in_canvas(cy)):
                problems.append(f"{directory.name}: «жемчужина» {eid} вне холста")
        elif edge.get("role") == "xue":
            for x, y in edge["points"]:
                if not (_in_canvas(x) and _in_canvas(y)):
                    problems.append(f"{directory.name}: 穴 вне холста")
        elif "arc" in edge:
            cx, cy = edge["arc"]["center"]
            if not (_in_canvas(cx) and _in_canvas(cy)):
                problems.append(f"{directory.name}: центр дуги {eid} вне холста")
        else:
            for x, y in edge.get("points") or []:
                if not (_in_canvas(x) and _in_canvas(y)):
                    problems.append(f"{directory.name}: край {eid} выходит за холст")
                    break

    beads = [edge for edge in graph["edges"] if edge.get("role") == "bead"]
    if "beads" in graph and len(beads) != graph["beads"]:
        problems.append(f"{directory.name}: в графе заявлено {graph['beads']} жемчужин, "
                        f"нарисовано {len(beads)}")

    # маска: пересчитать во временный каталог и сравнить по пикселям
    # (байты PNG зависят от версии Pillow/zlib — побайтовое сравнение ложно падает
    # на машинах с другим окружением при одинаковой картинке)
    mask_path = directory / "mask.png"
    if not mask_path.exists():
        problems.append(f"{directory.name}: нет mask.png")
        return problems
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "mask.png"
        water = renderer.draw_mask(graph, 512, fresh)
        stored = Image.open(mask_path).convert("L")
        rendered = Image.open(fresh).convert("L")
        if stored.size != rendered.size:
            problems.append(f"{directory.name}: mask.png не совпадает с маской из graph.json "
                            f"(размер {stored.size} против {rendered.size}; "
                            f"пересчитайте render_template.py)")
        else:
            diff = ImageChops.difference(stored, rendered)
            bad_pixels = sum(diff.histogram()[1:])  # все пиксели с ненулевой разницей
            if bad_pixels:
                problems.append(f"{directory.name}: mask.png не совпадает с маской из "
                                f"graph.json: отличаются {bad_pixels} пикс. "
                                f"(пересчитайте render_template.py)")
        if not (MIN_WATER <= water <= MAX_WATER):
            problems.append(f"{directory.name}: доля воды {water:.1%} вне разумных пределов "
                            f"{MIN_WATER:.0%}…{MAX_WATER:.0%}")

    for name in ("template.svg", "template.png", "render.json"):
        if not (directory / name).exists():
            problems.append(f"{directory.name}: нет {name}")
    return problems


def main() -> int:
    renderer = _renderer()
    dirs = [d for d in sorted(TEMPLATES.iterdir()) if d.is_dir() and (d / "graph.json").exists()]
    if not dirs:
        print("шаблонов нет")
        return 1
    problems: list[str] = []
    for directory in dirs:
        found = check_template(directory, renderer)
        status = "ок" if not found else f"проблем {len(found)}"
        print(f"{directory.name}: {status}")
        problems += found
    if problems:
        print()
        for item in problems:
            print(" -", item)
        return 1
    print(f"\nвсего шаблонов: {len(dirs)}, проблем нет")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
