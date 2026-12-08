"""Create a disposable demo folder for presenting AION.

Run explicitly:   python scripts/make_demo_sandbox.py [target_folder]
Default target:   %USERPROFILE%\\AION-Demo

The folder imitates a messy Downloads folder (mixed file types, exact duplicates,
a partial download, a multi-page report) so every demo in docs/DEMOS.md can be
shown without touching real personal folders. The script refuses to write into a
folder that already exists and is not empty, so it never overwrites anything.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPORT_PAGES = [
    ("Quarterly Budget Report",
     "This report summarises spending for the third quarter. Total spending was 4.2 million rupees, "
     "which is 6 percent below the approved budget. The largest category was staff salaries at 58 percent. "
     "Equipment purchases were delayed to the next quarter because of supplier shortages."),
    ("Risks and Recommendations",
     "The main risk is rising cloud hosting cost, which grew 18 percent compared with the previous quarter. "
     "We recommend moving archival data to cold storage and reviewing unused virtual machines every month. "
     "The budget for training should be kept, because staff turnover fell after the training programme began."),
]

NOTES = (
    "Meeting notes - project review\n\n"
    "The team agreed to reduce cloud hosting cost by moving archives to cold storage.\n"
    "Training budget stays the same. Equipment purchases move to next quarter.\n"
    "Action: review unused virtual machines every month.\n"
)


def _pdf(path: Path, pages: list[tuple[str, str]]) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

    styles = getSampleStyleSheet()
    story = []
    for i, (title, text) in enumerate(pages):
        story += [Paragraph(title, styles["Heading1"]), Paragraph(text, styles["BodyText"])]
        if i < len(pages) - 1:
            story.append(PageBreak())
    SimpleDocTemplate(str(path), pagesize=A4).build(story)


def _docx(path: Path, text: str) -> None:
    from docx import Document

    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    doc.save(str(path))


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "AION-Demo"
    target = target.expanduser().resolve()
    if target.exists() and any(target.iterdir()):
        print(f"Refusing: {target} already exists and is not empty. Delete it yourself or choose another folder.")
        return 1
    target.mkdir(parents=True, exist_ok=True)

    _pdf(target / "Budget Report Q3.pdf", REPORT_PAGES)
    # Byte-identical copy, so the Duplicate Finder has something real to find.
    (target / "Budget Report Q3 (copy).pdf").write_bytes((target / "Budget Report Q3.pdf").read_bytes())
    _docx(target / "Meeting Notes.docx", NOTES)
    (target / "meeting-notes.txt").write_text(NOTES, encoding="utf-8")
    (target / "todo.txt").write_text("Buy printer ink\nSubmit project report\n", encoding="utf-8")
    (target / "todo - Copy.txt").write_text("Buy printer ink\nSubmit project report\n", encoding="utf-8")
    png = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")
    for name in ("holiday photo.png", "screenshot 2026.png"):
        (target / name).write_bytes(png)
    (target / "song.mp3").write_bytes(b"ID3" + b"\0" * 2048)
    (target / "backup.zip").write_bytes(b"PK\x05\x06" + b"\0" * 18)
    (target / "setup-tool.msi").write_bytes(b"\0" * 4096)
    (target / "script.py").write_text("print('hello from the demo')\n", encoding="utf-8")
    (target / "big-video.crdownload").write_bytes(b"\0" * 1024)  # partial download: organizer skips it

    print(f"Demo folder ready: {target}")
    print("In AION: grant access to this folder when asked, then follow docs/DEMOS.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
