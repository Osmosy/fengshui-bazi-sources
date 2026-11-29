#!/usr/bin/env python3
"""Отрисовка шаблона формы воды по `graph.json`: SVG, PNG и маска.

Шаблон — это схема формы из 水龍經, а не копия ксилографии: узлы и края заданы в долях холста,
края бывают полилинией и дугой. Из одного `graph.json` детерминированно получаются три файла:

- `template.svg` — векторный рисунок (что видно человеку);
- `template.png` — тот же рисунок растром (для показа и сверки);
- `mask.png` — маска воды: белое там, где русло, чёрное там, где суша. Ячейка 穴 в маску не входит.

Почему маска считается из графа, а не рисуется руками: шаблон должен быть воспроизводим. Любая
правка формы — правка `graph.json`, остальное пересчитывается; расхождение маски с графом ловится
тестом, а не глазом.

Запуск:

    python scripts/render_template.py shuilongjing/templates/T-002-slj-1-07
    python scripts/render_template.py --all shuilongjing/templates
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

CANVAS = 1024
INK = (28, 28, 28)
PAPER = (247, 243, 232)


def _arc_points(edge: dict, steps: int = 72) -> list[tuple[float, float]]:
    """Точки дуги: центр, радиус, углы в градусах (0° — вправо, по часовой стрелке, ось Y вниз)."""
    arc = edge["arc"]
    cx, cy = arc["center"]
    radius = arc["radius"]
    a0, a1 = arc.get("from_deg", 0.0), arc["to_deg"]
    pts = []
    for i in range(steps + 1):
        angle = math.radians(a0 + (a1 - a0) * i / steps)
        pts.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return pts


def edge_points(edge: dict) -> list[tuple[float, float]]:
    if "arc" in edge:
        return _arc_points(edge)
    return [tuple(p) for p in edge["points"]]


def _scale(points: list[tuple[float, float]], size: int) -> list[tuple[float, float]]:
    """Граф задан в долях холста 0…1; растру нужны пиксели."""
    return [(x * size, y * size) for x, y in points]


def draw_mask(graph: dict, size: int, path: Path) -> float:
    """Маска воды: белое русло на чёрном фоне. Возвращает долю воды."""
    from PIL import Image, ImageDraw

    img = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(img)
    for edge in graph["edges"]:
        if edge.get("role") == "xue":
            continue
        if edge.get("role") == "bead":
            cx, cy = _scale([tuple(edge["center"])], size)[0]
            r = edge["radius"] * size
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
            continue
        width = max(1, int(round(edge.get("width", graph.get("channel_width", 0.02)) * size)))
        pts = _scale(edge_points(edge), size)
        draw.line(pts, fill=255, width=width, joint="curve")
        # круглые концы: PIL не рисует их сам, а форма с резким срезом не совпадает с кистью
        r = width / 2.0
        for x, y in (pts[0], pts[-1]):
            draw.ellipse([x - r, y - r, x + r, y + r], fill=255)
    img.save(path)
    hist = img.histogram()
    water = sum(hist[128:]) / float(size * size)
    return water


def draw_png(graph: dict, size: int, path: Path) -> None:
    """Рисунок для глаза: тушь на бумаге, 穴 кружком."""
    from PIL import Image, ImageDraw

    scale = 2                       # рисуем вдвое крупнее и уменьшаем — сглаживание без numpy
    big = size * scale
    img = Image.new("RGB", (big, big), PAPER)
    draw = ImageDraw.Draw(img)
    for edge in graph["edges"]:
        width = max(1, int(round(edge.get("width", graph.get("channel_width", 0.02)) * big)))
        if edge.get("role") == "bead":
            cx, cy = _scale([tuple(edge["center"])], big)[0]
            r = edge["radius"] * big
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=INK)
            continue
        pts = _scale(edge_points(edge), big)
        if edge.get("role") == "xue":
            # 穴 рисуется поверх всего и светлым: внутри чёрной «жемчужины» иначе не видно
            r = max(3, width)
            x, y = pts[0]
            draw.ellipse([x - r, y - r, x + r, y + r], fill=PAPER, outline=INK,
                         width=max(2, scale * 2))
            continue
        if edge.get("role") == "bead":
            cx, cy = _scale([tuple(edge["center"])], big)[0]
            r = edge["radius"] * big
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=INK)
            continue
        draw.line(pts, fill=INK, width=width, joint="curve")
        r = width / 2.0
        for x, y in (pts[0], pts[-1]):
            draw.ellipse([x - r, y - r, x + r, y + r], fill=INK)
    img.resize((size, size), Image.LANCZOS).save(path)


def draw_svg(graph: dict, path: Path) -> None:
    """SVG в тех же долях: 0…1000, axis Y вниз."""
    size = 1000
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
             f'viewBox="0 0 {size} {size}">',
             f'<rect width="{size}" height="{size}" fill="#f7f3e8"/>']
    for edge in graph["edges"]:
        width = edge.get("width", graph.get("channel_width", 0.02)) * size
        if edge.get("role") == "bead":
            cx, cy = _scale([tuple(edge["center"])], size)[0]
            r = edge["radius"] * size
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#1c1c1c"/>')
            continue
        pts = _scale(edge_points(edge), size)
        if edge.get("role") == "bead":
            cx, cy = _scale([tuple(edge["center"])], size)[0]
            r = edge["radius"] * size
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#1c1c1c"/>')
            continue
        if edge.get("role") == "xue":
            x, y = pts[0]
            r = max(6.0, width * 1.6)
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="#f7f3e8" '
                         f'stroke="#1c1c1c" stroke-width="{max(3.0, width / 2):.1f}"/>')
            continue
        d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        parts.append(f'<path d="{d}" fill="none" stroke="#1c1c1c" stroke-width="{width:.1f}" '
                     f'stroke-linecap="round" stroke-linejoin="round"/>')
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def render(directory: Path, *, canvas: int = CANVAS, mask_size: int = 512,
           write_json: bool = True) -> dict:
    """Пересчитать шаблон в каталоге: svg, png, mask и (по желанию) сводку в graph.json."""
    directory = Path(directory)
    graph_path = directory / "graph.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    draw_svg(graph, directory / "template.svg")
    draw_png(graph, canvas, directory / "template.png")
    water = draw_mask(graph, mask_size, directory / "mask.png")
    summary = {"canvas_px": canvas, "mask_px": mask_size,
               "water_share": round(water, 4), "edges": len(graph["edges"])}
    if write_json:
        meta_path = directory / "render.json"
        meta_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dirs", nargs="*", help="каталоги шаблонов")
    p.add_argument("--all", default=None, help="каталог с шаблонами: отрисовать все подпапки")
    args = p.parse_args(argv)
    targets = list(args.dirs)
    if args.all:
        base = Path(args.all)
        targets += [str(d) for d in sorted(base.iterdir())
                    if d.is_dir() and (d / "graph.json").exists()]
    if not targets:
        print("нечего отрисовывать: укажите каталог шаблона или --all")
        return 2
    for target in targets:
        summary = render(Path(target))
        print(f"{target}: вода {summary['water_share']:.1%}, краёв {summary['edges']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
