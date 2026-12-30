"""Deterministic PDF (ReportLab) and DOCX (python-docx) export for structured assignment papers.

Required section order:
1. Assignment Title and Course Information
2. Total Marks and Due Date
3. Assignment Instructions
4. Assignment Objective
5. Assignment Questions & Tasks
6. Marks Distribution
7. Assessment Rubric (Student-Facing Criteria)

Strictly excludes instructor-only notes, private marking keys, and model answers.
"""

from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape

from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def _safe_text(val: Any) -> str:
    return escape(str(val or "").strip()).replace("\n", "<br/>")


def _slug_filename(title: str, ext: str, variant: str = "student") -> str:
    cleaned = re.sub(r"[^\w\-]+", "_", title.strip()).strip("_").lower()
    suffix = "instructor_master_copy" if variant == "instructor_master" else "student_paper"
    return f"{cleaned[:55] or 'assignment'}_{suffix}.{ext}"


def _derive_clos(
    questions: list[dict[str, Any]],
    criteria: list[dict[str, Any]],
    selected_clos: list[str] | None = None,
) -> list[str]:
    seen: list[str] = []
    for raw in [*(selected_clos or [])]:
        clo = str(raw or "").strip().upper()
        if clo and clo not in seen:
            seen.append(clo)
    for item in [*questions, *criteria]:
        clo = str(item.get("clo_code") or "").strip().upper()
        if clo and clo not in seen:
            seen.append(clo)
    return seen


def _format_due_date(due_date: str | None) -> str:
    if not due_date or not due_date.strip():
        return "TBD"
    raw = due_date.strip()
    try:
        return datetime.fromisoformat(raw[:10]).strftime("%d %B %Y")
    except ValueError:
        return raw


def split_instructions_and_objective(
    instructions: str,
    objective: str | None = None,
) -> tuple[str, str | None]:
    """Return (clean_instructions, objective_text).

    Prefers the explicit `objective` field. For legacy assignments that only stored
    an 'Objective:' paragraph inside `instructions`, extracts it cleanly without losing text.
    """
    clean_instr = (instructions or "").strip()
    explicit_obj = (objective or "").strip()
    if explicit_obj:
        return clean_instr, explicit_obj

    match = re.search(
        r"(?:^|\n|\.\s+)\s*Objectives?\s*:\s*(.+?)(?=\n\s*\n|(?:^|\n|\.\s+)\s*(?:Deliverables|Submission(?:\s+Guidelines)?|Formatting|Instructions)\s*:|$)",
        clean_instr,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if match:
        extracted_obj = match.group(1).strip()
        if extracted_obj:
            return clean_instr, extracted_obj
    return clean_instr, None


def _task_heading_text(q: dict[str, Any], idx: int) -> str:
    label = str(q.get("label") or f"Task {idx}").strip()
    title = str(q.get("title") or "").strip()
    return f"{label}: {title}" if title else label


def export_assignment_pdf(
    title: str,
    course_code: str,
    course_title: str,
    total_marks: float,
    due_date: str | None,
    instructions: str,
    questions: list[dict[str, Any]],
    rubric_criteria: list[dict[str, Any]],
    objective: str | None = None,
    selected_clos: list[str] | None = None,
    variant: str = "student",  # "student" | "instructor_master"
    answer_key: list[dict[str, Any]] | None = None,
    answers_approved: bool = False,
) -> tuple[bytes, str]:
    """Render either the student-facing paper (questions only) or instructor master copy (with answers)."""
    is_master = variant == "instructor_master"
    ak_map: dict[str, dict[str, Any]] = {}
    if is_master and answer_key:
        for item in answer_key:
            qid = str(item.get("question_id") or "").strip()
            if qid:
                ak_map[qid] = item

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"{title} ({'Instructor Master Copy' if is_master else 'Student Paper'})",
    )

    styles = getSampleStyleSheet()
    accent = colors.HexColor("#2F5D50")
    terracotta = colors.HexColor("#A65D43")
    charcoal = colors.HexColor("#1F2421")
    muted = colors.HexColor("#5C615E")
    border_col = colors.HexColor("#E5E0D8")
    subtle_bg = colors.HexColor("#F4F2EC")
    master_bg = colors.HexColor("#F6ECE8")

    title_style = ParagraphStyle(
        "AsgTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=16,
        textColor=charcoal,
        spaceAfter=4,
        alignment=1,
    )
    subtitle_style = ParagraphStyle(
        "AsgSub",
        parent=styles["Normal"],
        fontName="Helvetica-Bold" if is_master else "Helvetica",
        fontSize=10,
        textColor=terracotta if is_master else muted,
        spaceAfter=10,
        alignment=1,
    )
    heading_style = ParagraphStyle(
        "AsgHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor=accent,
        spaceBefore=12,
        spaceAfter=5,
        keepWithNext=True,
    )
    part_style = ParagraphStyle(
        "AsgPart",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        textColor=charcoal,
        spaceBefore=9,
        spaceAfter=4,
        keepWithNext=True,
    )
    task_title_style = ParagraphStyle(
        "AsgTaskTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=13,
        textColor=charcoal,
        spaceBefore=4,
        spaceAfter=2,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        "AsgBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.5,
        textColor=charcoal,
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "AsgMeta",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=11.5,
        textColor=muted,
        spaceAfter=6,
    )
    small_style = ParagraphStyle(
        "AsgSmall",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=charcoal,
    )
    answer_label_style = ParagraphStyle(
        "AnsLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12.5,
        textColor=terracotta,
        spaceBefore=3,
        spaceAfter=1,
    )

    clean_instr, resolved_objective = split_instructions_and_objective(instructions, objective)
    clos = _derive_clos(questions, rubric_criteria, selected_clos)
    due_display = _format_due_date(due_date)

    # 1. Assignment Title and Course Information
    badge_text = (
        f"INSTRUCTOR MASTER COPY — QUESTIONS, MODEL ANSWERS &amp; MARKING SCHEME"
        + ("" if answers_approved else " (DRAFT ANSWER KEY)")
        if is_master
        else "STUDENT ASSIGNMENT PAPER"
    )
    story: list[Any] = [
        Paragraph(_safe_text(title), title_style),
        Paragraph(
            f"{_safe_text(course_code)} — {_safe_text(course_title)} | {badge_text}",
            subtitle_style,
        ),
    ]

    # 2. Total Marks and Due Date
    meta_table = Table(
        [
            [
                f"Total Marks: {total_marks:g}",
                f"Due Date: {due_display}",
                f"CLOs: {', '.join(clos) if clos else '—'}",
            ]
        ],
        colWidths=[1.8 * inch, 2.3 * inch, 2.8 * inch],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), subtle_bg),
                ("TEXTCOLOR", (0, 0), (-1, -1), charcoal),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.6, border_col),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 8))

    # 3. Assignment Instructions
    if clean_instr:
        story.append(Paragraph("Assignment Instructions", heading_style))
        for para in re.split(r"\n\s*\n", clean_instr):
            if para.strip():
                story.append(Paragraph(_safe_text(para), body_style))

    # 4. Assignment Objective
    if resolved_objective:
        story.append(Paragraph("Assignment Objective", heading_style))
        for para in re.split(r"\n\s*\n", resolved_objective):
            if para.strip():
                story.append(Paragraph(_safe_text(para), body_style))

    story.append(HRFlowable(width="100%", thickness=0.6, color=border_col, spaceBefore=6, spaceAfter=6))

    # 5. Assignment Questions & Tasks
    story.append(Paragraph("Assignment Questions &amp; Tasks", heading_style))
    if questions:
        current_section: str | None = None
        for idx, q in enumerate(questions, start=1):
            sec = str(q.get("section") or "").strip()
            task_block: list[Any] = []
            if sec and sec != current_section:
                current_section = sec
                task_block.append(Paragraph(_safe_text(sec), part_style))

            heading_lbl = _task_heading_text(q, idx)
            marks = float(q.get("marks") or 0)
            clo = str(q.get("clo_code") or "").strip().upper()
            task_block.append(Paragraph(_safe_text(heading_lbl), task_title_style))

            prompt_text = str(q.get("prompt") or "").strip()
            for para in re.split(r"\n\s*\n", prompt_text):
                if para.strip():
                    task_block.append(Paragraph(_safe_text(para), body_style))

            meta_bits = [f"Marks: {marks:g}"]
            if clo:
                meta_bits.append(f"CLO: {clo}")
            task_block.append(Paragraph(" · ".join(meta_bits), meta_style))

            # Keep shorter tasks intact across page breaks while allowing very long ones to flow safely
            if len(prompt_text) < 1200:
                story.append(KeepTogether(task_block))
            else:
                story.extend(task_block)
            story.append(Spacer(1, 3))
    else:
        story.append(
            Paragraph(
                "No structured individual tasks were added to this assignment. Refer to the instructions above.",
                meta_style,
            )
        )

    # 6. Marks Distribution
    story.append(Paragraph("Marks Distribution", heading_style))
    if questions:
        dist_rows: list[list[Any]] = [["Part / Task", "CLO", "Marks"]]
        q_sum = 0.0
        for idx, q in enumerate(questions, start=1):
            m = float(q.get("marks") or 0)
            q_sum += m
            sec = str(q.get("section") or "").strip()
            lbl = _task_heading_text(q, idx)
            display_name = f"{sec} — {lbl}" if sec else lbl
            dist_rows.append(
                [
                    Paragraph(_safe_text(display_name), small_style),
                    Paragraph(_safe_text(q.get("clo_code") or "—"), small_style),
                    Paragraph(f"{m:g}", small_style),
                ]
            )
        dist_rows.append(
            [
                Paragraph("<b>Total Marks</b>", small_style),
                Paragraph("", small_style),
                Paragraph(f"<b>{q_sum:g}</b>", small_style),
            ]
        )
        dist_tbl = Table(dist_rows, colWidths=[4.5 * inch, 1.2 * inch, 1.2 * inch], repeatRows=1)
        dist_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), subtle_bg),
                    ("BACKGROUND", (0, -1), (-1, -1), subtle_bg),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.5, border_col),
                    ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(dist_tbl)
    else:
        story.append(Paragraph(f"Total Assignment Marks: <b>{total_marks:g}</b>", body_style))

    # 7. Assessment Rubric (Student-Facing Criteria)
    if rubric_criteria:
        story.append(Paragraph("Assessment Rubric (Student-Facing Criteria)", heading_style))
        rows: list[list[Any]] = [["Criterion", "Description &amp; Expectations", "CLO", "Marks"]]
        for c in rubric_criteria:
            levels = c.get("levels") or {}
            desc_parts = [_safe_text(c.get("description"))]
            level_notes = []
            for key, lbl in (
                ("excellent", "Excellent"),
                ("good", "Good"),
                ("satisfactory", "Satisfactory"),
                ("needs_improvement", "Needs Improvement"),
            ):
                txt = str(levels.get(key) or "").strip()
                if txt:
                    level_notes.append(f"<b>{lbl}:</b> {_safe_text(txt)}")
            if level_notes:
                desc_parts.append("<br/>".join(level_notes))
            rows.append(
                [
                    Paragraph(f"<b>{_safe_text(c.get('criterion'))}</b>", small_style),
                    Paragraph("<br/>".join(desc_parts), small_style),
                    Paragraph(_safe_text(c.get("clo_code") or "—"), small_style),
                    Paragraph(f"{float(c.get('max_marks') or 0):g}", small_style),
                ]
            )
        rubric_tbl = Table(
            rows,
            colWidths=[1.55 * inch, 3.85 * inch, 0.8 * inch, 0.7 * inch],
            repeatRows=1,
        )
        rubric_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), subtle_bg),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.5, border_col),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (3, 0), (3, -1), "RIGHT"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(rubric_tbl)

    # Instructor-ONLY Master Copy Answer Key & Marking Scheme (NEVER included in student PDF)
    if is_master:
        story.append(HRFlowable(width="100%", thickness=1.0, color=terracotta, spaceBefore=14, spaceAfter=6))
        story.append(
            Paragraph(
                "Instructor Master Copy — Model Answers &amp; Marking Scheme (Confidential)",
                ParagraphStyle(
                    "MasterHead",
                    parent=heading_style,
                    textColor=terracotta,
                ),
            )
        )
        if not answer_key:
            story.append(
                Paragraph(
                    "No model answers have been recorded for this assignment yet.",
                    meta_style,
                )
            )
        else:
            q_lookup = {str(q.get("id") or f"T{i+1}"): (i + 1, q) for i, q in enumerate(questions)}
            rendered_ids: set[str] = set()
            ordered_items: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = []
            for idx, q in enumerate(questions, start=1):
                qid = str(q.get("id") or f"T{idx}")
                if qid in ak_map:
                    ordered_items.append((qid, ak_map[qid], q))
                    rendered_ids.add(qid)
            for item in answer_key:
                qid = str(item.get("question_id") or "")
                if qid not in rendered_ids:
                    q_match = q_lookup.get(qid, (None, None))[1]
                    ordered_items.append((qid or "OVERALL", item, q_match))

            for pos, (qid, ans, q_ref) in enumerate(ordered_items, start=1):
                box_parts: list[Any] = []
                if q_ref:
                    q_heading = f"{_task_heading_text(q_ref, pos)} ({float(ans.get('max_marks') or q_ref.get('marks') or 0):g} mark(s))"
                    if q_ref.get("clo_code"):
                        q_heading += f" · {q_ref.get('clo_code')}"
                else:
                    q_heading = f"Answer Key — {qid}"
                    if ans.get("max_marks"):
                        q_heading += f" ({float(ans['max_marks']):g} mark(s))"
                box_parts.append(Paragraph(f"<b>{_safe_text(q_heading)}</b>", task_title_style))

                for field_key, field_label in (
                    ("model_answer", "Model Answer"),
                    ("solution_steps", "Suggested Solution / Explanation"),
                    ("expected_outcomes", "Expected Outcomes"),
                    ("marking_scheme", "Detailed Marking Scheme"),
                ):
                    val = str(ans.get(field_key) or "").strip()
                    if val:
                        box_parts.append(Paragraph(f"{field_label}:", answer_label_style))
                        for para in re.split(r"\n\s*\n", val):
                            if para.strip():
                                box_parts.append(Paragraph(_safe_text(para), small_style))

                box_tbl = Table([[box_parts]], colWidths=[6.9 * inch])
                box_tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, -1), master_bg),
                            ("BOX", (0, 0), (-1, -1), 0.6, terracotta),
                            ("LEFTPADDING", (0, 0), (-1, -1), 8),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                            ("TOPPADDING", (0, 0), (-1, -1), 6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ]
                    )
                )
                story.append(box_tbl)
                story.append(Spacer(1, 7))

    doc.build(story)
    return buf.getvalue(), _slug_filename(title, "pdf", variant=variant)


def export_assignment_docx(
    title: str,
    course_code: str,
    course_title: str,
    total_marks: float,
    due_date: str | None,
    instructions: str,
    questions: list[dict[str, Any]],
    rubric_criteria: list[dict[str, Any]],
    objective: str | None = None,
    selected_clos: list[str] | None = None,
    variant: str = "student",  # "student" | "instructor_master"
    answer_key: list[dict[str, Any]] | None = None,
    answers_approved: bool = False,
) -> tuple[bytes, str]:
    """Render either the student-facing paper (questions only) or instructor master copy (with answers)."""
    is_master = variant == "instructor_master"
    doc = DocxDocument()

    clean_instr, resolved_objective = split_instructions_and_objective(instructions, objective)
    clos = _derive_clos(questions, rubric_criteria, selected_clos)
    due_display = _format_due_date(due_date)

    # 1. Assignment Title and Course Information
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = title_p.add_run(title)
    r.bold = True
    r.font.size = Pt(16)
    r.font.color.rgb = RGBColor(0x1F, 0x24, 0x21)

    badge_text = (
        "INSTRUCTOR MASTER COPY — QUESTIONS, MODEL ANSWERS & MARKING SCHEME"
        + ("" if answers_approved else " (DRAFT ANSWER KEY)")
        if is_master
        else "STUDENT ASSIGNMENT PAPER"
    )
    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sr = sub_p.add_run(f"{course_code} — {course_title} | {badge_text}")
    sr.bold = is_master
    sr.font.size = Pt(10)
    sr.font.color.rgb = RGBColor(0xA6, 0x5D, 0x43) if is_master else RGBColor(0x5C, 0x61, 0x5E)

    # 2. Total Marks and Due Date
    meta_tbl = doc.add_table(rows=1, cols=3)
    meta_tbl.style = "Table Grid"
    for idx, val in enumerate(
        [
            f"Total Marks: {total_marks:g}",
            f"Due Date: {due_display}",
            f"CLOs: {', '.join(clos) if clos else '—'}",
        ]
    ):
        cell_p = meta_tbl.cell(0, idx).paragraphs[0]
        cell_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cr = cell_p.add_run(val)
        cr.bold = True
        cr.font.size = Pt(9.5)

    def add_heading(text: str) -> None:
        h = doc.add_heading(text, level=2)
        h.paragraph_format.keep_with_next = True
        for hr in h.runs:
            hr.font.color.rgb = RGBColor(0x2F, 0x5D, 0x50)

    # 3. Assignment Instructions
    if clean_instr:
        add_heading("Assignment Instructions")
        for para in re.split(r"\n\s*\n", clean_instr):
            if para.strip():
                doc.add_paragraph(para.strip())

    # 4. Assignment Objective
    if resolved_objective:
        add_heading("Assignment Objective")
        for para in re.split(r"\n\s*\n", resolved_objective):
            if para.strip():
                doc.add_paragraph(para.strip())

    # 5. Assignment Questions & Tasks
    add_heading("Assignment Questions & Tasks")
    if questions:
        current_section: str | None = None
        for idx, q in enumerate(questions, start=1):
            sec = str(q.get("section") or "").strip()
            if sec and sec != current_section:
                current_section = sec
                sp = doc.add_paragraph()
                sp.paragraph_format.keep_with_next = True
                srun = sp.add_run(sec)
                srun.bold = True
                srun.font.size = Pt(11)
                srun.font.color.rgb = RGBColor(0x2F, 0x5D, 0x50)

            tp = doc.add_paragraph()
            tp.paragraph_format.left_indent = Inches(0.15)
            tp.paragraph_format.keep_with_next = True
            tr = tp.add_run(_task_heading_text(q, idx))
            tr.bold = True
            tr.font.size = Pt(10)

            prompt_text = str(q.get("prompt") or "").strip()
            for para in re.split(r"\n\s*\n", prompt_text):
                if para.strip():
                    pp = doc.add_paragraph(para.strip())
                    pp.paragraph_format.left_indent = Inches(0.15)

            marks = float(q.get("marks") or 0)
            clo = str(q.get("clo_code") or "").strip().upper()
            meta_bits = [f"Marks: {marks:g}"]
            if clo:
                meta_bits.append(f"CLO: {clo}")
            mp = doc.add_paragraph()
            mp.paragraph_format.left_indent = Inches(0.15)
            mr = mp.add_run(" · ".join(meta_bits))
            mr.italic = True
            mr.font.size = Pt(9)
            mr.font.color.rgb = RGBColor(0x5C, 0x61, 0x5E)
    else:
        doc.add_paragraph(
            "No structured individual tasks were added to this assignment. Refer to the instructions above."
        )

    # 6. Marks Distribution
    add_heading("Marks Distribution")
    if questions:
        dist_tbl = doc.add_table(rows=len(questions) + 2, cols=3)
        dist_tbl.style = "Table Grid"
        for col_idx, hdr in enumerate(["Part / Task", "CLO", "Marks"]):
            hp = dist_tbl.cell(0, col_idx).paragraphs[0]
            hp.add_run(hdr).bold = True
        q_sum = 0.0
        for row_idx, q in enumerate(questions, start=1):
            m = float(q.get("marks") or 0)
            q_sum += m
            sec = str(q.get("section") or "").strip()
            lbl = _task_heading_text(q, row_idx)
            dist_tbl.cell(row_idx, 0).text = f"{sec} — {lbl}" if sec else lbl
            dist_tbl.cell(row_idx, 1).text = str(q.get("clo_code") or "—")
            dist_tbl.cell(row_idx, 2).text = f"{m:g}"
        tot_row = len(questions) + 1
        dist_tbl.cell(tot_row, 0).paragraphs[0].add_run("Total Marks").bold = True
        dist_tbl.cell(tot_row, 2).paragraphs[0].add_run(f"{q_sum:g}").bold = True
    else:
        doc.add_paragraph(f"Total Assignment Marks: {total_marks:g}")

    # 7. Assessment Rubric (Student-Facing Criteria)
    if rubric_criteria:
        add_heading("Assessment Rubric (Student-Facing Criteria)")
        rtbl = doc.add_table(rows=len(rubric_criteria) + 1, cols=4)
        rtbl.style = "Table Grid"
        for col_idx, hdr in enumerate(["Criterion", "Description & Expectations", "CLO", "Marks"]):
            rtbl.cell(0, col_idx).paragraphs[0].add_run(hdr).bold = True
        for row_idx, c in enumerate(rubric_criteria, start=1):
            rtbl.cell(row_idx, 0).paragraphs[0].add_run(str(c.get("criterion") or "")).bold = True
            dp = rtbl.cell(row_idx, 1).paragraphs[0]
            dp.add_run(str(c.get("description") or ""))
            levels = c.get("levels") or {}
            for key, lbl in (
                ("excellent", "Excellent"),
                ("good", "Good"),
                ("satisfactory", "Satisfactory"),
                ("needs_improvement", "Needs Improvement"),
            ):
                txt = str(levels.get(key) or "").strip()
                if txt:
                    lp = rtbl.cell(row_idx, 1).add_paragraph()
                    lp.add_run(f"{lbl}: ").bold = True
                    lp.add_run(txt)
            rtbl.cell(row_idx, 2).text = str(c.get("clo_code") or "—")
            rtbl.cell(row_idx, 3).text = f"{float(c.get('max_marks') or 0):g}"

    # Instructor-ONLY Master Copy Answer Key & Marking Scheme (NEVER included in student DOCX)
    if is_master:
        mh = doc.add_heading("Instructor Master Copy — Model Answers & Marking Scheme (Confidential)", level=2)
        for hr in mh.runs:
            hr.font.color.rgb = RGBColor(0xA6, 0x5D, 0x43)
        if not answer_key:
            doc.add_paragraph("No model answers have been recorded for this assignment yet.")
        else:
            q_lookup = {str(q.get("id") or f"T{i+1}"): (i + 1, q) for i, q in enumerate(questions)}
            for pos, ans in enumerate(answer_key, start=1):
                qid = str(ans.get("question_id") or "")
                q_ref = q_lookup.get(qid, (pos, None))[1]
                hp = doc.add_paragraph()
                heading_lbl = _task_heading_text(q_ref, pos) if q_ref else f"Answer Key — {qid or 'OVERALL'}"
                if ans.get("max_marks") or (q_ref and q_ref.get("marks")):
                    m_val = float(ans.get("max_marks") or q_ref.get("marks") or 0)
                    heading_lbl += f" ({m_val:g} mark(s))"
                hrun = hp.add_run(heading_lbl)
                hrun.bold = True
                hrun.font.size = Pt(10.5)
                for field_key, field_label in (
                    ("model_answer", "Model Answer"),
                    ("solution_steps", "Suggested Solution / Explanation"),
                    ("expected_outcomes", "Expected Outcomes"),
                    ("marking_scheme", "Detailed Marking Scheme"),
                ):
                    val = str(ans.get(field_key) or "").strip()
                    if val:
                        lp = doc.add_paragraph()
                        lp.paragraph_format.left_indent = Inches(0.2)
                        lr = lp.add_run(f"{field_label}: ")
                        lr.bold = True
                        lr.font.color.rgb = RGBColor(0xA6, 0x5D, 0x43)
                        lp.add_run(val)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), _slug_filename(title, "docx", variant=variant)
