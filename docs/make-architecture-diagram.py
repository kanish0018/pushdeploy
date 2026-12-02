#!/usr/bin/env python3
"""Draw the PushDeploy architecture diagram.

Run it and it writes docs/architecture.svg next to itself:

    python docs/make-architecture-diagram.py

It uses only the Python standard library: the SVG is plain text, built
up from small helpers for boxes and arrows. Pass a different output
path as the first argument to write the diagram somewhere else:

    python docs/make-architecture-diagram.py /tmp/architecture.svg

The diagram is one page, 1280 by 720, in the same colours as the demo
site and the dashboard: dark navy background (#0f172a), gold (#fbbf24)
for the main flow, sky blue (#38bdf8) for the dashboard branch.
"""

import sys
from pathlib import Path

# The canvas. 1280 by 720 is a video frame, so the same diagram can be
# screenshotted for the demo video without resizing.
WIDTH = 1280
HEIGHT = 720

# Colours.
NAVY = "#0f172a"      # page background
PANEL = "#1e293b"     # box fill
GOLD = "#fbbf24"      # main flow: borders, arrows, title
SKY = "#38bdf8"       # dashboard branch: borders, arrows
GREY = "#94a3b8"      # small text
WHITE = "#ffffff"     # main text
MUTED = "#cbd5e1"     # note text

FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"


def _escape(text):
    """Make text safe to put inside SVG markup."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def box(parts, x, y, w, h, title, subtitle, colour):
    """One labelled box: a rounded rectangle with a bold name on top
    and a smaller explanation underneath, both centred."""
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" '
        f'fill="{PANEL}" stroke="{colour}" stroke-width="2"/>'
    )
    cx = x + w // 2
    parts.append(
        f'<text x="{cx}" y="{y + 27}" text-anchor="middle" '
        f'font-family="{FONT}" font-size="19" font-weight="700" '
        f'fill="{WHITE}">{_escape(title)}</text>'
    )
    parts.append(
        f'<text x="{cx}" y="{y + 50}" text-anchor="middle" '
        f'font-family="{FONT}" font-size="13" '
        f'fill="{GREY}">{_escape(subtitle)}</text>'
    )


def arrow(parts, x1, y1, x2, y2, colour, label=None):
    """A straight arrow from one point to another, with an arrowhead.
    An optional label sits above the middle of the line."""
    marker = "head-gold" if colour == GOLD else "head-sky"
    parts.append(
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
        f'stroke="{colour}" stroke-width="2" marker-end="url(#{marker})"/>'
    )
    if label:
        mx = (x1 + x2) // 2
        my = (y1 + y2) // 2
        parts.append(
            f'<text x="{mx}" y="{my - 8}" text-anchor="middle" '
            f'font-family="{FONT}" font-size="12" font-style="italic" '
            f'fill="{GREY}">{_escape(label)}</text>'
        )


def note(parts, x, y, w, h, heading, lines):
    """A dashed side note: a heading in gold, then plain text lines."""
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" '
        f'fill="{PANEL}" stroke="{GREY}" stroke-width="1.5" '
        f'stroke-dasharray="6 4"/>'
    )
    parts.append(
        f'<text x="{x + 20}" y="{y + 28}" '
        f'font-family="{FONT}" font-size="15" font-weight="700" '
        f'fill="{GOLD}">{_escape(heading)}</text>'
    )
    for i, line in enumerate(lines):
        parts.append(
            f'<text x="{x + 20}" y="{y + 52 + i * 19}" '
            f'font-family="{FONT}" font-size="13.5" '
            f'fill="{MUTED}">{_escape(line)}</text>'
        )


def build_svg():
    """The whole diagram as one SVG string."""
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}">',
        "<defs>",
        # Two arrowheads, one per colour, reused by every arrow.
        # A marker's colour is fixed when it is defined, so each
        # colour needs its own.
        '<marker id="head-gold" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{GOLD}"/>'
        "</marker>",
        '<marker id="head-sky" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{SKY}"/>'
        "</marker>",
        "</defs>",
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{NAVY}"/>',
        # Title.
        f'<text x="40" y="52" font-family="{FONT}" font-size="28" '
        f'font-weight="700" fill="{GOLD}">'
        "PushDeploy — how a push becomes a live site</text>",
        f'<text x="40" y="80" font-family="{FONT}" font-size="16" '
        f'fill="{GREY}">One push. Nobody types a command.</text>',
    ]

    # Row 1: the push, left to right. Four boxes, 240 wide, 40 apart.
    row1_y = 120
    row1 = [
        ("GitHub", "you push code to main"),
        ("Webhook", "GitHub calls out: new code"),
        ("API Gateway", "the front door"),
        ("Lambda", "starts the build"),
    ]
    x = 100
    for title, subtitle in row1:
        box(parts, x, row1_y, 240, 64, title, subtitle, GOLD)
        x += 280
    # Arrows between the row 1 boxes.
    for i in range(3):
        arrow(parts, 340 + i * 280, row1_y + 32, 380 + i * 280, row1_y + 32, GOLD)

    # Row 2: the build and the delivery, right to left — the flow
    # turns at the end of row 1 and comes back along the row below.
    row2_y = 270
    row2 = [
        ("Visitor", "opens the site"),
        ("CloudFront", "serves it worldwide"),
        ("S3", "holds the finished files"),
        ("CodeBuild", "builds the site"),
    ]
    x = 100
    for title, subtitle in row2:
        box(parts, x, row2_y, 240, 64, title, subtitle, GOLD)
        x += 280
    # Down from Lambda (end of row 1) into CodeBuild (end of row 2).
    arrow(parts, 1060, row1_y + 64, 1060, row2_y, GOLD)
    # Arrows between the row 2 boxes, pointing left.
    for i in range(3):
        arrow(parts, 940 - i * 280, row2_y + 32, 900 - i * 280, row2_y + 32, GOLD)

    # Row 3: the dashboard branch, right to left, fed by CodeBuild.
    row3_y = 420
    row3 = [
        ("Dashboard", "every deployment, in one place"),
        ("API Lambda", "serves the latest 20"),
        ("DynamoDB", "one record per build"),
        ("Record Lambda", "writes the record"),
        ("EventBridge", "wakes up on build events"),
    ]
    widths = [240, 200, 200, 200, 200]
    gaps = [40, 40, 40, 40]
    total = sum(widths) + sum(gaps)
    x = (WIDTH - total) // 2
    xs = []
    for w, (title, subtitle) in zip(widths, row3):
        box(parts, x, row3_y, w, 64, title, subtitle, SKY)
        xs.append((x, w))
        x += w + 40
    # Down from CodeBuild into EventBridge, the last box of row 3.
    arrow(
        parts, 1060, row2_y + 64, xs[4][0] + xs[4][1] // 2, row3_y, SKY,
        label="build changes state",
    )
    # Arrows between the row 3 boxes, pointing left.
    for i in range(4):
        left = xs[i + 1]
        right = xs[i]
        arrow(
            parts,
            left[0], row3_y + 32,
            right[0] + right[1], row3_y + 32,
            SKY,
        )

    # Side notes at the bottom.
    note(
        parts, 100, 540, 520, 124,
        "Previews & rollback",
        [
            "Every build also saves a snapshot under",
            "previews/<short commit>/ in the bucket. That folder is",
            "the preview link for the push — and the source a",
            "rollback copies back from.",
        ],
    )
    note(
        parts, 660, 540, 520, 124,
        "Your own domain",
        [
            "Route 53 holds the DNS records and ACM issues a",
            "free certificate (requested in us-east-1, the only",
            "region CloudFront accepts). The domain points at",
            "the same distribution.",
        ],
    )

    parts.append(
        f'<text x="{WIDTH // 2}" y="692" text-anchor="middle" '
        f'font-family="{FONT}" font-size="13" fill="{GREY}">'
        "PushDeploy — your own Netlify, on AWS</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main(argv=None):
    """Write the diagram. Default output is architecture.svg next
    to this script; pass a path to write it somewhere else."""
    args = list(sys.argv[1:] if argv is None else argv)
    here = Path(__file__).resolve().parent
    output = Path(args[0]) if args else here / "architecture.svg"
    output.write_text(build_svg(), encoding="utf-8")
    print(f"Wrote {output} ({WIDTH}x{HEIGHT})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
