import math
from functools import lru_cache
from html import escape


@lru_cache
def neural_orb() -> str:
    width, rows = 20, 11
    points = []

    for row in range(rows):
        lat = -1.36 + row * 2.72 / (rows - 1)
        ring = math.cos(lat)
        for column in range(width):
            angle = column * math.tau / width + 0.2 * row
            x = ring * math.cos(angle)
            z = ring * math.sin(angle)
            y = math.sin(lat)
            points.append((180 + 100 * x + 23 * y, 151 - 101 * y + 16 * z, z))

    lines, nodes = [], []
    for row in range(rows):
        for column in range(width):
            index = row * width + column
            x, y, depth = points[index]
            opacity = 0.12 + 0.29 * (depth + 1) / 2
            position = f"left:{x / 3.6:.2f}%;top:{y / 3.02:.2f}%"
            adjacent = [row * width + (column + 1) % width]
            if row < rows - 1:
                adjacent.append(index + width)

            for neighbor in adjacent:
                nx, ny, _ = points[neighbor]
                length = math.hypot(nx - x, ny - y) / 3.6
                rotation = math.degrees(math.atan2(ny - y, nx - x))
                lines.append(
                    f'<i class="twin-wire" style="{position};width:{length:.2f}%;'
                    f'transform:rotate({rotation:.1f}deg);opacity:{opacity:.2f}"></i>'
                )

            if column % 3 == 0 or depth > 0.75:
                pulse = " twin-pulse" if index % 43 == 0 else ""
                size = "4px" if depth > 0.5 else "2px"
                nodes.append(
                    f'<i class="twin-node{pulse}" style="{position};width:{size};'
                    f'height:{size};opacity:{opacity + .28:.2f}"></i>'
                )

    return (
        '<div class="twin-orb" aria-hidden="true">'
        '<i class="twin-ring twin-ring-one"></i><i class="twin-ring twin-ring-two"></i>'
        + "".join(lines + nodes)
        + '</div>'
    )


def render_twin(slot, totals: dict, configured: bool, status: str = "Workspace ready") -> None:
    def signal(name: str, detail: str) -> str:
        return (
            f'<div class="twin-signal"><small>{escape(name)}</small>'
            f'<strong>{escape(detail)}</strong></div>'
        )

    samples = totals["samples"]
    sample_label = "sample" if samples == 1 else "samples"

    left = "".join([
        signal("Identity", f"{totals['identity']} confirmed"),
        signal("Memory", f"{totals['memories']} current"),
        signal("Decision", f"{totals['decisions']} journaled"),
    ])
    right = "".join([
        signal("Mirror", "Model configured" if configured else "Model setup needed"),
        signal("Learning", f"{totals['learning']} to review"),
        signal("Personality", f"{samples} {sample_label}"),
    ])

    busy = " twin-running" if status != "Workspace ready" else ""
    slot.html(f"""
        <section class="twin-array{busy}" aria-label="Digital twin engine overview">
            <div class="twin-array-head">
                <h2>Twin overview</h2><span role="status">{escape(status)}</span>
            </div>
            <div class="twin-array-grid">
                <div class="twin-array-side">{left}</div>
                <div class="twin-array-visual">{neural_orb()}</div>
                <div class="twin-array-side">{right}</div>
            </div>
        </section>
    """)