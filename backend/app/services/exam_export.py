"""Deterministic PDF (ReportLab) and DOCX (python-docx) export for Exam Papers & Answer Keys."""

from __future__ import annotations

import io
import re
from typing import Any
from xml.sax.saxutils import escape

from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _safe_text(val: Any) -> str:
    return escape(str(val or "").strip()).replace("\n", "<br/>")


def _slug_filename(title: str, suffix: str, ext: str) -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", title.strip()).strip("_").lower()
    return f"{cleaned[:60] or 'exam'}_{suffix}.{ext}"


def _section_label(key: str) -> str:
    mapping = {
        "mcqs": "Section A — Multiple Choice Questions",
        "short_questions": "Section B — Short Answer Questions",
        "long_questions": "Section C — Long / Analytical Questions",
    }
    return mapping.get(key, key.replace("_", " ").title())


def _normalize_sections(sections: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    mcqs = list(sections.get("mcqs") or [])
    short_qs = list(sections.get("short_questions") or [])
    long_qs = list(sections.get("long_questions") or [])
    return mcqs, short_qs, long_qs


def export_exam_paper_pdf(
    paper_title: str,
    course_code: str,
    course_title: str,
    total_marks: float,
    duration_minutes: int,
    difficulty: str,
    instructions: str | None,
    sections: dict[str, Any],
    variant: str = "paper",  # "paper" | "answer_key"
) -> tuple[bytes, str]:
    """Render an academic exam paper or answer key / marking scheme to PDF bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title=f"{paper_title} ({variant})",
    )

    styles = getSampleStyleSheet()
    accent_hex = colors.HexColor("#2F5D50")
    charcoal = colors.HexColor("#1F2421")
    muted = colors.HexColor("#5C615E")

    title_style = ParagraphStyle(
        "ExamTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=16,
        textColor=charcoal,
        spaceAfter=4,
        alignment=1,
    )
    subtitle_style = ParagraphStyle(
        "ExamSub",
        parent=styles["Normal"],
        fontName="Helvetica-Bold" if variant == "answer_key" else "Helvetica",
        fontSize=10,
        textColor=accent_hex if variant == "answer_key" else muted,
        spaceAfter=8,
        alignment=1,
    )
    heading_style = ParagraphStyle(
        "SectionHead",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor=accent_hex,
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "ExamBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=charcoal,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "MetaSmall",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=11,
        textColor=muted,
        spaceAfter=6,
    )

    story: list[Any] = []

    story.append(Paragraph(_safe_text(paper_title), title_style))
    badge = "ANSWER KEY & MARKING SCHEME (INSTRUCTOR COPY)" if variant == "answer_key" else "EXAMINATION QUESTION PAPER"
    story.append(Paragraph(f"{_safe_text(course_code)} — {_safe_text(course_title)} | {badge}", subtitle_style))

    meta_table = Table(
        [
            [
                f"Total Marks: {total_marks:g}",
                f"Duration: {duration_minutes} minutes",
                f"Difficulty: {difficulty}",
            ]
        ],
        colWidths=[2.2 * inch, 2.5 * inch, 2.1 * inch],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F2EC")),
                ("TEXTCOLOR", (0, 0), (-1, -1), charcoal),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#E5E0D8")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 8))

    if instructions and variant == "paper":
        story.append(Paragraph(f"<b>Instructions:</b> {_safe_text(instructions)}", body_style))
        story.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#E5E0D8"), spaceAfter=6))

    mcqs, short_qs, long_qs = _normalize_sections(sections)
    q_counter = 1

    if mcqs:
        sec_marks = sum(float(q.get("marks", 0)) for q in mcqs)
        story.append(Paragraph(f"{_section_label('mcqs')} ({sec_marks:g} Marks)", heading_style))
        for q in mcqs:
            marks = float(q.get("marks", 0))
            clo = q.get("clo_code") or ""
            tag = f" [{marks:g} mark(s)]" + (f" ({_safe_text(clo)})" if variant == "answer_key" and clo else "")
            story.append(Paragraph(f"<b>Q{q_counter}.</b> {_safe_text(q.get('question'))}{tag}", body_style))
            options = q.get("options") or []
            for idx, opt in enumerate(options):
                label = chr(65 + idx)
                story.append(Paragraph(f"&nbsp;&nbsp;&nbsp;&nbsp;<b>{label}.</b> {_safe_text(opt)}", body_style))
            if variant == "answer_key":
                story.append(
                    Paragraph(
                        f"<b>Answer:</b> {_safe_text(q.get('correct_answer'))} "
                        f"{(' — ' + _safe_text(q.get('explanation'))) if q.get('explanation') else ''}",
                        meta_style,
                    )
                )
            story.append(Spacer(1, 4))
            q_counter += 1

    if short_qs:
        sec_marks = sum(float(q.get("marks", 0)) for q in short_qs)
        story.append(Paragraph(f"{_section_label('short_questions')} ({sec_marks:g} Marks)", heading_style))
        for q in short_qs:
            marks = float(q.get("marks", 0))
            clo = q.get("clo_code") or ""
            tag = f" [{marks:g} mark(s)]" + (f" ({_safe_text(clo)})" if variant == "answer_key" and clo else "")
            story.append(Paragraph(f"<b>Q{q_counter}.</b> {_safe_text(q.get('question'))}{tag}", body_style))
            if variant == "answer_key":
                if q.get("answer_key"):
                    story.append(Paragraph(f"<b>Model Answer:</b> {_safe_text(q.get('answer_key'))}", meta_style))
                if q.get("marking_scheme"):
                    story.append(Paragraph(f"<b>Marking Scheme:</b> {_safe_text(q.get('marking_scheme'))}", meta_style))
            story.append(Spacer(1, 6))
            q_counter += 1

    if long_qs:
        sec_marks = sum(float(q.get("marks", 0)) for q in long_qs)
        story.append(Paragraph(f"{_section_label('long_questions')} ({sec_marks:g} Marks)", heading_style))
        for q in long_qs:
            marks = float(q.get("marks", 0))
            clo = q.get("clo_code") or ""
            tag = f" [{marks:g} mark(s)]" + (f" ({_safe_text(clo)})" if variant == "answer_key" and clo else "")
            story.append(Paragraph(f"<b>Q{q_counter}.</b> {_safe_text(q.get('question'))}{tag}", body_style))
            if variant == "answer_key":
                if q.get("answer_key"):
                    story.append(Paragraph(f"<b>Model Answer / Outline:</b> {_safe_text(q.get('answer_key'))}", meta_style))
                if q.get("marking_scheme"):
                    story.append(Paragraph(f"<b>Marking Scheme:</b> {_safe_text(q.get('marking_scheme'))}", meta_style))
            story.append(Spacer(1, 8))
            q_counter += 1

    doc.build(story)
    filename = _slug_filename(paper_title, "answer_key" if variant == "answer_key" else "question_paper", "pdf")
    return buf.getvalue(), filename


def export_exam_paper_docx(
    paper_title: str,
    course_code: str,
    course_title: str,
    total_marks: float,
    duration_minutes: int,
    difficulty: str,
    instructions: str | None,
    sections: dict[str, Any],
    variant: str = "paper",  # "paper" | "answer_key"
) -> tuple[bytes, str]:
    """Render an academic exam paper or answer key / marking scheme to DOCX bytes."""
    doc = DocxDocument()

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title_p.add_run(paper_title)
    run.bold = True
    run.font.size = Pt(16)
    run.font.color.rgb = RGBColor(0x1F, 0x24, 0x21)

    badge = "ANSWER KEY & MARKING SCHEME (INSTRUCTOR COPY)" if variant == "answer_key" else "EXAMINATION QUESTION PAPER"
    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    srun = sub_p.add_run(f"{course_code} — {course_title} | {badge}")
    srun.bold = variant == "answer_key"
    srun.font.size = Pt(10)
    srun.font.color.rgb = RGBColor(0x2F, 0x5D, 0x50) if variant == "answer_key" else RGBColor(0x5C, 0x61, 0x5E)

    meta_tbl = doc.add_table(rows=1, cols=3)
    meta_tbl.style = "Table Grid"
    meta_vals = [
        f"Total Marks: {total_marks:g}",
        f"Duration: {duration_minutes} min",
        f"Difficulty: {difficulty}",
    ]
    for idx, val in enumerate(meta_vals):
        cell = meta_tbl.cell(0, idx)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(val)
        r.bold = True
        r.font.size = Pt(9.5)

    doc.add_paragraph()

    if instructions and variant == "paper":
        p = doc.add_paragraph()
        lbl = p.add_run("Instructions: ")
        lbl.bold = True
        p.add_run(instructions)

    mcqs, short_qs, long_qs = _normalize_sections(sections)
    q_counter = 1

    def add_section_heading(text: str) -> None:
        h = doc.add_heading(text, level=2)
        for r in h.runs:
            r.font.color.rgb = RGBColor(0x2F, 0x5D, 0x50)

    if mcqs:
        sec_marks = sum(float(q.get("marks", 0)) for q in mcqs)
        add_section_heading(f"{_section_label('mcqs')} ({sec_marks:g} Marks)")
        for q in mcqs:
            marks = float(q.get("marks", 0))
            clo = q.get("clo_code") or ""
            p = doc.add_paragraph()
            p.add_run(f"Q{q_counter}. ").bold = True
            p.add_run(str(q.get("question") or ""))
            tag = f" [{marks:g} mark(s)]" + (f" ({clo})" if variant == "answer_key" and clo else "")
            p.add_run(tag).italic = True
            for idx, opt in enumerate(q.get("options") or []):
                op = doc.add_paragraph()
                op.paragraph_format.left_indent = Inches(0.35)
                op.add_run(f"{chr(65 + idx)}. ").bold = True
                op.add_run(str(opt))
            if variant == "answer_key":
                ap = doc.add_paragraph()
                ap.paragraph_format.left_indent = Inches(0.25)
                ar = ap.add_run(f"Answer: {q.get('correct_answer') or ''}")
                ar.bold = True
                ar.font.color.rgb = RGBColor(0x2F, 0x5D, 0x50)
                if q.get("explanation"):
                    ap.add_run(f" — {q.get('explanation')}")
            q_counter += 1

    if short_qs:
        sec_marks = sum(float(q.get("marks", 0)) for q in short_qs)
        add_section_heading(f"{_section_label('short_questions')} ({sec_marks:g} Marks)")
        for q in short_qs:
            marks = float(q.get("marks", 0))
            clo = q.get("clo_code") or ""
            p = doc.add_paragraph()
            p.add_run(f"Q{q_counter}. ").bold = True
            p.add_run(str(q.get("question") or ""))
            tag = f" [{marks:g} mark(s)]" + (f" ({clo})" if variant == "answer_key" and clo else "")
            p.add_run(tag).italic = True
            if variant == "answer_key":
                if q.get("answer_key"):
                    ap = doc.add_paragraph()
                    ap.paragraph_format.left_indent = Inches(0.25)
                    ap.add_run("Model Answer: ").bold = True
                    ap.add_run(str(q.get("answer_key")))
                if q.get("marking_scheme"):
                    mp = doc.add_paragraph()
                    mp.paragraph_format.left_indent = Inches(0.25)
                    mp.add_run("Marking Scheme: ").bold = True
                    mp.add_run(str(q.get("marking_scheme")))
            q_counter += 1

    if long_qs:
        sec_marks = sum(float(q.get("marks", 0)) for q in long_qs)
        add_section_heading(f"{_section_label('long_questions')} ({sec_marks:g} Marks)")
        for q in long_qs:
            marks = float(q.get("marks", 0))
            clo = q.get("clo_code") or ""
            p = doc.add_paragraph()
            p.add_run(f"Q{q_counter}. ").bold = True
            p.add_run(str(q.get("question") or ""))
            tag = f" [{marks:g} mark(s)]" + (f" ({clo})" if variant == "answer_key" and clo else "")
            p.add_run(tag).italic = True
            if variant == "answer_key":
                if q.get("answer_key"):
                    ap = doc.add_paragraph()
                    ap.paragraph_format.left_indent = Inches(0.25)
                    ap.add_run("Model Answer / Outline: ").bold = True
                    ap.add_run(str(q.get("answer_key")))
                if q.get("marking_scheme"):
                    mp = doc.add_paragraph()
                    mp.paragraph_format.left_indent = Inches(0.25)
                    mp.add_run("Marking Scheme: ").bold = True
                    mp.add_run(str(q.get("marking_scheme")))
            q_counter += 1

    buf = io.BytesIO()
    doc.save(buf)
    filename = _slug_filename(paper_title, "answer_key" if variant == "answer_key" else "question_paper", "docx")
    return buf.getvalue(), filename
