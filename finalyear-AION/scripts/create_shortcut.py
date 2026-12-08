"""Puts an AION icon on the Desktop and in the Start menu.

    python scripts/create_shortcut.py            (or double-click create_shortcut.bat)

The shortcut starts the desktop app (``python -m backend.desktop.app``) with
pythonw.exe, so no console window appears. All paths are worked out from this
project folder, nothing is hard-coded. Run it again after moving the project.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "backend" / "desktop" / "aion.ico"


def make_icon(path: Path = ICON) -> Path:
    """The AION logo (dark speech bubble on a lime tile), as a multi-size .ico.

    Matches frontend/src/components/Logo.tsx. Drawn at 16x on a 64-unit grid, then scaled down smoothly.
    """
    from PIL import Image, ImageDraw

    k = 16
    big = 64 * k
    u = lambda *v: tuple(x * k for x in v)  # noqa: E731
    # Lime diagonal gradient (#bef264 -> #84cc16), clipped to a rounded square.
    grad = Image.new("RGBA", (big, big))
    top, bottom = (190, 242, 100), (132, 204, 22)
    gd = ImageDraw.Draw(grad)
    for i in range(2 * big):
        t = i / (2 * big - 1)
        colour = tuple(round(top[c] + (bottom[c] - top[c]) * t) for c in range(3)) + (255,)
        gd.line([(i, 0), (0, i)], fill=colour, width=2)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle(u(2, 2, 62, 62), radius=18 * k, fill=255)
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(img)
    white = (11, 15, 25, 255)  # bubble colour
    draw.rounded_rectangle(u(16, 13, 50, 41), radius=9 * k, fill=white)   # bubble
    draw.polygon([u(22, 36), u(30, 40), u(22, 48)], fill=white)            # tail
    for cx in (27, 39):                                                     # friendly eyes
        draw.ellipse(u(cx - 3, 24, cx + 3, 30), fill=(163, 230, 53, 255))
    spark = [(50, 43), (51.8, 47.2), (56, 49), (51.8, 50.8), (50, 55), (48.2, 50.8), (44, 49), (48.2, 47.2)]
    draw.polygon([u(x, y) for x, y in spark], fill=(11, 15, 25, 255))

    path.parent.mkdir(parents=True, exist_ok=True)
    img.resize((256, 256), Image.LANCZOS).save(
        path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path


def python_windowless() -> Path:
    for venv in (ROOT / ".venv", ROOT.parent / ".venv"):
        exe = venv / "Scripts" / "pythonw.exe"
        if exe.exists():
            return exe
    exe = Path(sys.executable).with_name("pythonw.exe")
    return exe if exe.exists() else Path(sys.executable)


def create_shortcuts() -> list[Path]:
    import win32com.client  # type: ignore

    shell = win32com.client.Dispatch("WScript.Shell")
    icon = make_icon()
    target = python_windowless()
    places = [Path(shell.SpecialFolders("Desktop")), Path(shell.SpecialFolders("Programs"))]
    made = []
    for folder in places:
        link_path = folder / "AION.lnk"
        link = shell.CreateShortCut(str(link_path))
        link.TargetPath = str(target)
        link.Arguments = "-m backend.desktop.app"
        link.WorkingDirectory = str(ROOT)
        link.IconLocation = f"{icon},0"
        link.Description = "AION - everyday AI agents (Ctrl+Shift+Space brings it to the front)"
        link.Save()
        made.append(link_path)
    return made


if __name__ == "__main__":
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        print("Build the interface first:  cd frontend && npm run build")
    for p in create_shortcuts():
        print("Created", p)
