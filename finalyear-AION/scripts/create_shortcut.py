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
    """The AION logo (cyan "A" on a dark rounded square), as a multi-size .ico."""
    from PIL import Image, ImageDraw, ImageFont

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=56, fill=(11, 24, 36, 255),
                           outline=(34, 211, 238, 255), width=10)
    try:
        font = ImageFont.truetype("segoeuib.ttf", 170)
    except OSError:
        try:
            font = ImageFont.truetype("arialbd.ttf", 170)
        except OSError:
            font = ImageFont.load_default()
    box = draw.textbbox((0, 0), "A", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    draw.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1] - 4), "A", font=font, fill=(34, 211, 238, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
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
