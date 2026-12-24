"""
A side profile where the sliding lid's integrated front lip meets the bin's side lip (YZ plane),
for Lip on lid / Lip seam gap / Chamfer angle / Full-height chamfer on the wiki, in GitHub's light
and dark themes. The seam gap is drawn larger than the 0.20 mm default so it can be seen clearly.

    python3 tools/wiki/slidingLidSeamDiagram.py
"""

import math
import os

from clearanceDiagram import OUTPUT, THEMES

NAME = 'bin-sliding-lid-seam'

# mm, matching binSlidingLidGenerator.py proportions
LID_THICKNESS = 2.4       # z = 0..2.4
HEADROOM = 0.8            # bodyTopZ = 3.2
LIP_HEIGHT = 3.8          # lipTopZ = 7.0
BODY_TOP_Z = LID_THICKNESS + HEADROOM
LIP_TOP_Z = BODY_TOP_Z + LIP_HEIGHT

FRONT_Y = 3.8             # corner-radius flat front band
SEAM_GAP = 1.2            # drawn instead of 0.20 mm default so it reads clearly
ANGLE_DEG = 60.0
TAN_ANGLE = math.tan(math.radians(ANGLE_DEG))
RUN_ABOVE_LID = (LIP_TOP_Z - LID_THICKNESS) / TAN_ANGLE
RUN_FULL = LIP_TOP_Z / TAN_ANGLE

Y_BIN = FRONT_Y + SEAM_GAP
Y_MAX = 18.0
Z_MIN = -3.4
Z_MAX = LIP_TOP_Z

SCALE = 25
MARGIN_LEFT = 112
MARGIN_RIGHT = 28
MARGIN_TOP = 66
MARGIN_BOTTOM = 112
WIDTH = Y_MAX * SCALE + MARGIN_LEFT + MARGIN_RIGHT
TOTAL_HEIGHT = (Z_MAX - Z_MIN) * SCALE + MARGIN_TOP + MARGIN_BOTTOM


def xy(y: float, z: float) -> tuple[float, float]:
    """Canvas coordinates for a point in mm (+Y right toward back of bin, +Z up)."""
    return (MARGIN_LEFT + y * SCALE, MARGIN_TOP + (Z_MAX - z) * SCALE)


def pt(y: float, z: float) -> str:
    px, py = xy(y, z)
    return f'{px:.1f},{py:.1f}'


def polygon(points: list[tuple[float, float]], fill: str, stroke: str) -> str:
    pts = ' '.join(pt(y, z) for y, z in points)
    return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="1.5" stroke-linejoin="round"/>'


def arrow_head(x: float, y: float, dx: float, dy: float, color: str, length: float = 9, half: float = 4) -> str:
    bx, by = x - dx * length, y - dy * length
    return f'<polygon points="{x:.1f},{y:.1f} {bx - dy * half:.1f},{by + dx * half:.1f} {bx + dy * half:.1f},{by - dx * half:.1f}" fill="{color}"/>'


def gap_dimension(y1: float, y2: float, z: float, color: str, tail: float = 1.0) -> str:
    lx, py = xy(min(y1, y2), z)
    rx, _ = xy(max(y1, y2), z)
    return '\n'.join([
        f'<line x1="{lx - tail * SCALE:.1f}" y1="{py:.1f}" x2="{lx:.1f}" y2="{py:.1f}" stroke="{color}" stroke-width="1.5"/>',
        f'<line x1="{rx:.1f}" y1="{py:.1f}" x2="{rx + tail * SCALE:.1f}" y2="{py:.1f}" stroke="{color}" stroke-width="1.5"/>',
        arrow_head(lx, py, 1, 0, color),
        arrow_head(rx, py, -1, 0, color),
    ])


def label(y: float, z: float, text: str, color: str, anchor: str = 'middle', bold: bool = False, size: int | None = None) -> str:
    px, py = xy(y, z)
    weight = ' font-weight="600"' if bold else ''
    font_size = f' font-size="{size}"' if size is not None else ''
    return f'<text x="{px:.1f}" y="{py + 5:.1f}" text-anchor="{anchor}" fill="{color}"{weight}{font_size}>{text}</text>'


def leader(points: list[tuple[float, float]], color: str) -> str:
    pts = ' '.join(pt(y, z) for y, z in points)
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.2"/>'


def diagram(theme: str) -> str:
    colors = THEMES[theme]
    # Use high-contrast text color for labels placed inside the filled blue bin shape
    on_bin = '#ffffff' if theme == 'light' else '#f0f6fc'
    badge_bg = '#ffffff' if theme == 'light' else '#0d1117'

    # 1. Bin lower wall + side lip (behind the miter seam)
    bin_poly = [
        (0.0, Z_MIN),
        (0.0, 0.0),
        (Y_BIN, 0.0),
        (Y_BIN, LID_THICKNESS),
        (Y_BIN + RUN_ABOVE_LID, LIP_TOP_Z),
        (Y_MAX, LIP_TOP_Z),
        (Y_MAX, Z_MIN),
    ]

    # 2. Lid integrated front lip (in front of the miter seam)
    lid_poly = [
        (0.0, 0.0),
        (0.0, LIP_TOP_Z),
        (FRONT_Y + RUN_ABOVE_LID, LIP_TOP_Z),
        (FRONT_Y, LID_THICKNESS),
        (FRONT_Y, 0.0),
    ]

    # 3. Chamfer angle arc centered at (Y_BIN, LID_THICKNESS)
    arc_r = 1.65
    a_end = math.radians(ANGLE_DEG)
    ax0, ay0 = xy(Y_BIN + arc_r, LID_THICKNESS)
    ax1, ay1 = xy(Y_BIN + arc_r * math.cos(a_end), LID_THICKNESS + arc_r * math.sin(a_end))
    angle_arc = f'<path d="M {ax0:.1f},{ay0:.1f} A {arc_r * SCALE:.1f},{arc_r * SCALE:.1f} 0 0 0 {ax1:.1f},{ay1:.1f}" fill="none" stroke="{colors["mark"]}" stroke-width="1.5"/>'

    # 4. Left sliding direction arrow
    sx0, sy0 = xy(-0.45, 3.6)
    sx1, sy1 = xy(-3.0, 3.6)
    slide_arrow = '\n'.join([
        f'<line x1="{sx0:.1f}" y1="{sy0:.1f}" x2="{sx1:.1f}" y2="{sy1:.1f}" stroke="{colors["line"]}" stroke-width="1.5"/>',
        arrow_head(sx1, sy1, -1, 0, colors['line']),
    ])

    # 5. Track interior dashed hint behind outer wall
    t0x, t0y = xy(Y_BIN, 0.0)
    t1x, t1y = xy(Y_MAX - 1.2, 0.0)
    b0x, b0y = xy(Y_BIN, LID_THICKNESS)
    b1x, b1y = xy(Y_MAX - 1.2, LID_THICKNESS)

    # 6. Full-height chamfer dashed reference line from (Y_BIN, 0) to (Y_BIN + RUN_FULL, LIP_TOP_Z)
    fx0, fy0 = xy(Y_BIN, 0.0)
    fx1, fy1 = xy(Y_BIN + RUN_FULL, LIP_TOP_Z)

    # 7. Horizontal reference for chamfer angle at z = LID_THICKNESS
    rx0, ry0 = xy(Y_BIN, LID_THICKNESS)
    rx1, ry1 = xy(Y_BIN + 2.4, LID_THICKNESS)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH:.0f}" height="{TOTAL_HEIGHT:.0f}" viewBox="0 0 {WIDTH:.0f} {TOTAL_HEIGHT:.0f}" '
        f'font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif" font-size="15">',
        polygon(bin_poly, colors['bin'], colors['binEdge']),
        polygon(lid_poly, colors['plate'], colors['plateEdge']),
        # Dashed track lines showing the lid slab seated behind the wall
        f'<line x1="{t0x:.1f}" y1="{t0y:.1f}" x2="{t1x:.1f}" y2="{t1y:.1f}" stroke="{colors["plateEdge"]}" stroke-width="1.3" stroke-dasharray="5 4"/>',
        f'<line x1="{b0x:.1f}" y1="{b0y:.1f}" x2="{b1x:.1f}" y2="{b1y:.1f}" stroke="{colors["plateEdge"]}" stroke-width="1.3" stroke-dasharray="5 4"/>',
        # Dashed full-height chamfer comparison line
        f'<line x1="{fx0:.1f}" y1="{fy0:.1f}" x2="{fx1:.1f}" y2="{fy1:.1f}" stroke="{on_bin}" stroke-width="1.5" stroke-dasharray="5 4"/>',
        # Horizontal chamfer angle reference & arc
        f'<line x1="{rx0:.1f}" y1="{ry0:.1f}" x2="{rx1:.1f}" y2="{ry1:.1f}" stroke="{colors["mark"]}" stroke-width="1.3" stroke-dasharray="3 3"/>',
        angle_arc,
        # Top labels outside the shapes
        label(2.9, LIP_TOP_Z + 1.0, 'lid (Lip on lid)', colors['text']),
        label(15.2, LIP_TOP_Z + 1.0, 'bin side lip', colors['text']),
        # Full-height chamfer callout up into clean sky space
        leader([(Y_BIN + RUN_FULL, LIP_TOP_Z), (Y_BIN + RUN_FULL, LIP_TOP_Z + 1.35)], colors['line']),
        label(Y_BIN + RUN_FULL, LIP_TOP_Z + 1.9, 'full-height chamfer', colors['line'], 'middle', size=13),
        # Sliding direction indicator on left
        slide_arrow,
        label(-0.5, 4.35, 'slides out', colors['line'], 'end', size=13),
        # Labels inside bin wall / track
        label(12.2, 1.2, 'lid inside track', on_bin, 'middle', size=13),
        label(11.8, -1.7, 'bin wall', on_bin, 'middle'),
        # Chamfer angle label with clean theme-matched backing so red text stays crisp over the blue wall
        leader([(Y_BIN + arc_r * math.cos(math.radians(30)), LID_THICKNESS + arc_r * math.sin(math.radians(30))),
                (Y_BIN + 3.1, LID_THICKNESS + 1.45), (Y_BIN + 3.9, LID_THICKNESS + 1.45)], colors['mark']),
        f'<rect x="{xy(Y_BIN + 4.05, LID_THICKNESS + 1.95)[0]:.1f}" y="{xy(Y_BIN + 4.05, LID_THICKNESS + 1.95)[1]:.1f}" width="114" height="24" rx="4" fill="{badge_bg}" opacity="0.88"/>',
        label(Y_BIN + 4.3, LID_THICKNESS + 1.45, 'chamfer angle', colors['mark'], 'start', True, size=14),
        # Primary red seam gap callout dropping down below the bin wall
        gap_dimension(FRONT_Y, Y_BIN, 1.2, colors['mark'], tail=0.95),
        leader([(FRONT_Y + SEAM_GAP / 2, 0.9), (FRONT_Y + SEAM_GAP / 2, -4.55), (FRONT_Y + SEAM_GAP / 2 + 0.55, -4.55)], colors['mark']),
        label(FRONT_Y + SEAM_GAP / 2 + 0.75, -4.55, 'lip seam gap (horizontal offset)', colors['mark'], 'start', True),
        # Footer note
        f'<text x="{WIDTH / 2:.0f}" y="{TOTAL_HEIGHT - 14:.0f}" text-anchor="middle" fill="{colors["line"]}" font-size="13">'
        'Not to scale, the seam gap is drawn larger to be seen</text>',
        '</svg>',
    ]
    return '\n'.join(parts) + '\n'


if __name__ == '__main__':
    os.makedirs(OUTPUT, exist_ok=True)
    for theme in THEMES:
        path = os.path.join(OUTPUT, f'{NAME}-{theme}.svg')
        with open(path, 'w', encoding='utf-8') as file:
            file.write(diagram(theme))
        print(path)
