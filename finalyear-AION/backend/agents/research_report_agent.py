from __future__ import annotations

from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from backend.agents.base_agent import BaseAgent


class ResearchReportAgent(BaseAgent):
    name = "ResearchReportAgent"

    @staticmethod
    def _escape_pdf_text(value: str) -> str:
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def _generate_fallback_pdf(
        self,
        topic: str,
        sources: list[dict[str, str]],
        title: str | None = None,
    ) -> bytes:
        report_title = title.strip() if title and title.strip() else f"{topic.strip().title()} Research Report"
        lines = [
            report_title,
            "Prepared by AION",
            "",
            "Introduction",
            (
                f"This report organizes publicly available search-result information about {topic.strip()}. "
                "Findings are summaries of the cited source excerpts and should be checked against the "
                "original publications before making decisions."
            ),
            "",
            "Main Sections",
        ]

        for index, source in enumerate(sources, start=1):
            title_text = source.get("title", "").strip() or f"Source {index}"
            summary = source.get("summary", "").strip() or "No excerpt was available."
            url = source.get("url", "").strip()
            lines.extend([f"{index}. {title_text}", summary])
            if url:
                lines.append(f"Source URL: {url}")
            lines.append("")

        lines.extend(["Important Findings", ""])
        for index, source in enumerate(sources, start=1):
            summary = source.get("summary", "").strip()
            if summary:
                lines.append(f"{index}. {summary}")

        lines.extend([
            "",
            "Conclusion",
            (
                f"The collected excerpts provide an initial overview of {topic.strip()}. "
                "The cited sources offer starting points for deeper review; this report does not replace reading the full source material."
            ),
            "",
            "Sources and References",
        ])
        for index, source in enumerate(sources, start=1):
            title_text = source.get("title", "").strip() or f"Source {index}"
            url = source.get("url", "").strip()
            reference = f"{index}. {title_text}"
            if url:
                reference += f" — {url}"
            lines.append(reference)

        text_commands: list[str] = []
        y_position = 760
        for line in lines:
            if not line:
                continue
            safe_line = self._escape_pdf_text(line[:120])
            text_commands.append(f"BT /F1 12 Tf 72 {y_position} Td ({safe_line}) Tj ET")
            y_position -= 18
        content_stream = " ".join(text_commands).encode("latin-1")

        objects = [
            "<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content_stream)} >>\nstream\n{content_stream.decode('latin-1')}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]

        pdf = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for index, obj in enumerate(objects, start=1):
            offsets.append(len(pdf))
            pdf.extend(f"{index} 0 obj\n{obj}\nendobj\n".encode("latin-1"))

        xref_offset = len(pdf)
        pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
        pdf.extend(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            pdf.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))
        pdf.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("latin-1"))
        return bytes(pdf)

    @staticmethod
    def build_paper(topic: str, sources: list[dict[str, Any]], title: str | None = None,
                    collection: dict[str, Any] | None = None,
                    comparison: list[str] | None = None) -> dict[str, Any]:
        """Assemble the evidence-based paper structure (no rendering)."""
        from backend.research.synthesis import build_paper

        if not topic.strip():
            raise ValueError("A research topic is required")
        if not sources:
            raise ValueError("At least one source is required to generate a report")
        return build_paper(topic, sources, title, collection, comparison)

    def generate_research_pdf(
        self,
        topic: str,
        sources: list[dict[str, Any]],
        title: str | None = None,
        collection: dict[str, Any] | None = None,
        comparison: list[str] | None = None,
    ) -> bytes:
        """Generate an IEEE-style, two-column research paper PDF with citations."""
        paper = self.build_paper(topic, sources, title, collection, comparison)
        try:
            from backend.research.render import render_pdf
        except ModuleNotFoundError:
            return self._generate_fallback_pdf(topic, sources, title)
        return render_pdf(paper)

    def generate_research_docx(
        self,
        topic: str,
        sources: list[dict[str, Any]],
        title: str | None = None,
        collection: dict[str, Any] | None = None,
        comparison: list[str] | None = None,
    ) -> bytes:
        """Generate the same paper as an editable Word document."""
        from backend.research.render import render_docx

        return render_docx(self.build_paper(topic, sources, title, collection, comparison))

    def execute(self, action: str, parameters: dict[str, Any]) -> Any:
        params = dict(parameters)
        output_format = params.pop("format", "pdf")
        params.pop("goal", None)
        if action != "generate_research_pdf":
            raise ValueError(f"Unsupported action: {action}")
        if output_format == "docx":
            return self.generate_research_docx(**params)
        return self.generate_research_pdf(**params)
