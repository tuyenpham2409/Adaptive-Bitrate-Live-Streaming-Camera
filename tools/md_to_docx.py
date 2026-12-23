#!/usr/bin/env python3
"""Convert the project's Markdown documents (docs/final_report.md) to a Word file.

Supports what the report uses: # / ## / ### headings, paragraphs with **bold** and `code`, pipe tables,
bullet and numbered lists, 4-space indented code blocks, and images ![caption](relative/path.png) with a caption.
Needs python-docx (pip install python-docx). Images are resolved relative to the Markdown file.

    python3 tools/md_to_docx.py docs/final_report.md "docs/reports/Final report.docx"
"""
import os
import re
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def add_inline(par, text, size=None, bold=False, italic=False):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = par.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = par.add_run(part[1:-1])
            run.font.name = "Consolas"
            run._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
            run.font.size = Pt((size or 11) - 1)
            run.italic = italic
            continue
        else:
            run = par.add_run(part)
            run.bold = bold
        run.italic = italic
        if size:
            run.font.size = Pt(size)


def shade(cell, color):
    tcPr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    tcPr.append(shd)


def add_table(doc, rows):
    header, body = rows[0], rows[1:]
    ncol = len(header)
    t = doc.add_table(rows=1, cols=ncol)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        c.text = ""
        add_inline(c.paragraphs[0], h, size=9, bold=True)
        shade(c, "D9E2F3")
    for r in body:
        cells = t.add_row().cells
        for i in range(ncol):
            cells[i].text = ""
            add_inline(cells[i].paragraphs[0], r[i] if i < len(r) else "", size=9)
    # column widths in proportion to the longest text of each column (so ID / Week columns stay narrow)
    total = 17.0                          # A4 width 21.0 cm minus 2 x 2.0 cm margins
    lens = [max(len(re.sub(r"[*`]", "", (r[c] if c < len(r) else ""))) for r in rows) for c in range(ncol)]
    weights = [max(min(n, 70), 18) ** 0.8 for n in lens]
    widths = [total * w / sum(weights) for w in weights]
    t.autofit = False
    for c, w in enumerate(widths):
        t.columns[c].width = Cm(w)          # also writes <w:gridCol>, which LibreOffice and Word use for the layout
    for row in t.rows:
        for c, w in enumerate(widths):
            row.cells[c].width = Cm(w)
    # repeat header row on every page
    trPr = t.rows[0]._tr.get_or_add_trPr()
    th = OxmlElement("w:tblHeader")
    th.set(qn("w:val"), "true")
    trPr.append(th)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def convert(md_path, out_path):
    base = os.path.dirname(os.path.abspath(md_path))
    lines = open(md_path, encoding="utf-8").read().splitlines()
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)       # A4 (python-docx defaults to Letter); the printed copy is A4
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin = sec.bottom_margin = Cm(1.8)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(5)
    for name, size in (("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11.5)):
        st = doc.styles[name]
        st.font.name = "Calibri"
        st.font.size = Pt(size)
        st.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)

    i, first_h1, n = 0, True, len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            level, text = len(m.group(1)), m.group(2)
            if level == 1 and first_h1:
                p = doc.add_paragraph(style="Title")
                add_inline(p, text, size=22)
                first_h1 = False
            else:
                doc.add_heading(text, level=level - (0 if first_h1 is False and level > 1 else 0))
            i += 1
            continue
        m = re.match(r"^!\[(.*)\]\((.*)\)\s*$", line)
        if m:
            cap, rel = m.group(1), m.group(2)
            path = os.path.normpath(os.path.join(base, rel))
            if os.path.exists(path):
                doc.add_picture(path, width=Cm(13.5) if "uml" not in rel else Cm(10.5))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                doc.paragraphs[-1].paragraph_format.keep_with_next = True
            else:
                print("missing image", path, file=sys.stderr)
            cp = doc.add_paragraph()
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_inline(cp, f"Figure: {cap}", size=9, italic=True)
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < n and lines[i].startswith("|"):
                if not re.match(r"^\|[\s:|-]+\|$", lines[i]):
                    rows.append(split_row(lines[i]))
                i += 1
            add_table(doc, rows)
            continue
        if line.startswith("    "):
            code = []
            while i < n and (lines[i].startswith("    ") or not lines[i].strip()):
                code.append(lines[i][4:])
                i += 1
            while code and not code[-1].strip():
                code.pop()
            p = doc.add_paragraph()
            run = p.add_run("\n".join(code))
            run.font.name = "Consolas"
            run.font.size = Pt(8.5)
            p.paragraph_format.left_indent = Cm(0.6)
            continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
        if m:
            style = "List Number" if m.group(2)[0].isdigit() else "List Bullet"
            p = doc.add_paragraph(style=style)
            add_inline(p, m.group(3))
            i += 1
            continue
        # paragraph: join following lines that are plain text (not blank / table / list / heading / image)
        buf = [line.strip()]
        i += 1
        while i < n and lines[i].strip() and not re.match(r"^(#|\||!\[|\s*([-*]|\d+\.)\s|    )", lines[i]):
            buf.append(lines[i].strip())
            i += 1
        # a block of short "Key: value" lines (title page) keeps its line breaks
        if all(len(b) < 160 for b in buf) and len(buf) > 1 and all(re.match(r"^[A-Z][A-Za-z ]+:", b) for b in buf):
            for b in buf:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                add_inline(p, b)
            doc.add_paragraph()
        else:
            add_inline(doc.add_paragraph(), " ".join(buf))
    doc.save(out_path)
    return out_path


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    print("wrote", convert(sys.argv[1], sys.argv[2]))
