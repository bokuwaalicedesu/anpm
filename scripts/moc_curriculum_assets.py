"""Save each arm's actual text and a consistently rendered preview of its receipt."""

from html import escape
from pathlib import Path
import re
import subprocess
import textwrap


def save_assets(folder, relative, title, answer):
    dest = folder / relative
    dest.mkdir(parents=True, exist_ok=True)
    output = dest / "answer.txt"
    output.write_text(answer + "\n", encoding="utf-8")
    match = re.match(r"^\s*(?:\*\*)?(?:USD\s*|\$)([\d,.]+)", answer)
    if not match:
        return [str(output.relative_to(folder))]
    lines = [line for line in answer.strip().splitlines()[1:] if line.strip()]
    if not lines:
        lines = [answer.strip()]
    rows = [piece for line in lines for piece in textwrap.wrap(line, width=60)]
    height = 200 + 25 * len(rows)
    details = "".join(
        f'<text x="36" y="{166 + i * 25}" fill="#223d38" font-size="16">{escape(row)}</text>'
        for i, row in enumerate(rows)
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="680" height="{height}" viewBox="0 0 680 {height}">'
        f'<rect width="680" height="{height}" fill="#f4f2e8"/>'
        '<g font-family="DejaVu Sans" fill="#173b33"><text x="36" y="44" font-size="20">'
        + escape(title)
        + '</text><text x="36" y="104" font-size="44" font-weight="bold">USD '
        + escape(match[1].rstrip("."))
        + '</text><path d="M36 126 H644" stroke="#9fb0a5"/>'
        + details
        + "</g></svg>"
    )
    (dest / "receipt.svg").write_text(svg, encoding="utf-8")
    subprocess.run(
        ["gdk-pixbuf-thumbnailer", "-s", "680", str(dest / "receipt.svg"), str(dest / "receipt.png")],
        check=True,
        capture_output=True,
    )
    return [
        str((dest / name).relative_to(folder)) for name in ("answer.txt", "receipt.svg", "receipt.png")
    ]
