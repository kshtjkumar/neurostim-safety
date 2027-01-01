"""Build the SoftwareX / preprint manuscript as an editable .docx and font-embedded .pdf.

Source: manuscript_draft.md (this folder). Figures: figures/*.png (run
figures/make_figures.py first). The .docx is built on Elsevier's official template
(softwarex-osp-template.docx, v6, March 2026 -- download it next to this script from
https://legacyfileshare.elsevier.com/promis_misc/softwarex-osp-template.docx); template
instruction text and vendor metadata/sensitivity labels are scrubbed cleanly. The .pdf
embeds Unicode TrueType fonts (DejaVu Sans / DejaVu Sans Mono) and sets invariant
metadata so it passes arXiv PDF preflight cleanly.

Requires python-docx, reportlab, pillow, and matplotlib (for bundled DejaVu TTFs):
    python build_manuscript.py
"""

from __future__ import annotations

import re
import zipfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "manuscript_draft.md"
TEMPLATE = HERE / "softwarex-osp-template.docx"
FIGURES = {
    "1": HERE / "figures" / "figure1_architecture.png",
    "2": HERE / "figures" / "figure2_dbs3389_summary.png",
}
AUTHOR = re.compile(r"(\[AUTHOR:.*?\])", re.S)
FIGURE = re.compile(r"^\[Figure (\d) here\. Caption: (.*)\]$", re.S)
REF_LINE = re.compile(r"^\[\d+\]\s")

DOC_TITLE = (
    "neurostim-safety: electrode and tissue safety limits for neural stimulation, "
    "each traced to its source"
)
DOC_AUTHOR = "Kshitij Kumar"
DOC_SUBJECT = "Original Software Publication / Preprint (v0.16.1)"
DOC_KEYWORDS = (
    "neural stimulation; charge injection; electrode safety; deep brain stimulation; "
    "Shannon criterion; Python"
)


def blocks(text: str) -> list[tuple[str, object]]:
    """Split the Markdown into (kind, payload) blocks: h1/h2/h3, p, ul, table, code, fig."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()
    out: list[tuple[str, object]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            j = i + 1
            while not lines[j].startswith("```"):
                j += 1
            out.append(("code", "\n".join(lines[i + 1 : j])))
            i = j + 1
            continue
        m = re.match(r"^(#{1,3}) (.*)", line)
        if m:
            out.append((f"h{len(m.group(1))}", m.group(2).strip()))
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            out.append(("table", rows))
            continue
        if line.startswith("- "):
            items = []
            while i < len(lines) and (lines[i].startswith("- ") or lines[i].startswith("  ")):
                if lines[i].startswith("- "):
                    items.append(lines[i][2:].strip())
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            out.append(("ul", items))
            continue
        para = [line.strip()]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#|\||- |```)", lines[i]):
            para.append(lines[i].strip())
            i += 1
        joined = " ".join(para)
        fm = FIGURE.match(joined)
        out.append(("fig", (fm.group(1), fm.group(2))) if fm else ("p", joined))
    return out


def inline_runs(text: str) -> list[tuple[str, str]]:
    """(style, text) runs: 'author' for [AUTHOR ...], 'code', 'bold', 'italic', 'plain'."""
    runs: list[tuple[str, str]] = []
    for part in AUTHOR.split(text):
        if AUTHOR.fullmatch(part):
            runs.append(("author", part))
            continue
        for tok in re.split(r"(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)", part):
            if not tok:
                continue
            if tok.startswith("`"):
                runs.append(("code", tok[1:-1]))
            elif tok.startswith("**"):
                runs.append(("bold", tok[2:-2]))
            elif tok.startswith("*"):
                runs.append(("italic", tok[1:-1]))
            else:
                runs.append(("plain", tok))
    return runs


def _scrub_docx_package(target: Path) -> None:
    """Remove Reed Elsevier template Purview labels, vendor app Company, and unused external rels."""
    drop_prefixes = ("docMetadata/", "customXml/")
    drop_exact = {"docProps/custom.xml"}

    with zipfile.ZipFile(target, "r") as zin:
        entries = {name: zin.read(name) for name in zin.namelist()}

    doc_xml = entries["word/document.xml"].decode("utf-8")

    # 1. Drop unused external relationships (e.g. template mozart2 / softwarex@elsevier.com).
    rels_key = "word/_rels/document.xml.rels"
    if rels_key in entries:
        rels_root = ET.fromstring(entries[rels_key])
        for rel in list(rels_root):
            if rel.attrib.get("TargetMode") == "External":
                rid = rel.attrib.get("Id", "")
                if rid and f'r:id="{rid}"' not in doc_xml:
                    rels_root.remove(rel)
            elif any(
                rel.attrib.get("Target", "").lstrip("/").startswith(p)
                for p in ("../customXml/", "customXml/")
            ):
                rels_root.remove(rel)
        entries[rels_key] = ET.tostring(rels_root, encoding="utf-8", xml_declaration=True)

    # 2. Remove Purview/custom relationships from root _rels/.rels.
    root_rels_key = "_rels/.rels"
    if root_rels_key in entries:
        rr = ET.fromstring(entries[root_rels_key])
        for rel in list(rr):
            tgt = rel.attrib.get("Target", "").lstrip("/")
            if tgt in drop_exact or tgt.startswith(drop_prefixes):
                rr.remove(rel)
        entries[root_rels_key] = ET.tostring(rr, encoding="utf-8", xml_declaration=True)

    # 3. Clean [Content_Types].xml overrides for dropped parts.
    ct_key = "[Content_Types].xml"
    if ct_key in entries:
        ct = ET.fromstring(entries[ct_key])
        for el in list(ct):
            part = el.attrib.get("PartName", "").lstrip("/")
            if part in drop_exact or part.startswith(drop_prefixes):
                ct.remove(el)
        entries[ct_key] = ET.tostring(ct, encoding="utf-8", xml_declaration=True)

    # 4. Scrub template app properties (Company, TitlesOfParts, DocSecurity, stale counts).
    app_key = "docProps/app.xml"
    if app_key in entries:
        app_txt = entries[app_key].decode("utf-8")
        app_txt = re.sub(r"<Company>.*?</Company>", "<Company></Company>", app_txt, flags=re.S)
        app_txt = app_txt.replace("SoftwareX_article_template.docx", DOC_TITLE)
        app_txt = re.sub(
            r"<DocSecurity>.*?</DocSecurity>", "<DocSecurity>0</DocSecurity>", app_txt, flags=re.S
        )
        for tag in (
            "Pages",
            "Words",
            "Characters",
            "CharactersWithSpaces",
            "Lines",
            "Paragraphs",
        ):
            app_txt = re.sub(rf"<{tag}>.*?</{tag}>", "", app_txt, flags=re.S)
        entries[app_key] = app_txt.encode("utf-8")

    # 5. Rewrite zip without dropped template parts.
    tmp = target.with_suffix(".docx.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in entries.items():
            if name in drop_exact or name.startswith(drop_prefixes):
                continue
            zout.writestr(name, data)
    tmp.replace(target)


def build_docx(parts: list[tuple[str, object]], target: Path) -> None:
    import docx
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_COLOR_INDEX
    from docx.shared import Mm, Pt

    table_count = sum(1 for kind, _ in parts if kind == "table")
    if table_count != 1:
        raise ValueError(
            f"build_docx expects exactly 1 metadata table matching the template, got {table_count}"
        )

    doc = docx.Document(str(TEMPLATE))
    body = doc.element.body
    # Elsevier's own code-metadata table (C1-C8), kept with its formatting and filled below.
    metadata_tbl = deepcopy(doc.tables[0]._tbl)
    for child in list(body):
        if child.tag.endswith("sectPr"):
            continue
        body.remove(child)

    # Ensure a dedicated Caption style exists for figure captions.
    if "Caption" not in {s.name for s in doc.styles}:
        cap_style = doc.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
        cap_style.base_style = doc.styles["Normal"]
        cap_style.font.name = "Arial"
        cap_style.font.size = Pt(9)
        cap_style.paragraph_format.space_before = Pt(2)
        cap_style.paragraph_format.space_after = Pt(6)

    # Scrub template core properties cleanly.
    cp = doc.core_properties
    cp.title = DOC_TITLE
    cp.author = DOC_AUTHOR
    cp.last_modified_by = DOC_AUTHOR
    cp.subject = DOC_SUBJECT
    cp.keywords = DOC_KEYWORDS
    cp.comments = ""
    stamp = datetime(2027, 1, 2, tzinfo=timezone.utc)
    cp.created = stamp
    cp.modified = stamp

    sub_map = {"₂": "2", "₅": "5"}

    def fill(par, text: str, *, table_cell: bool = False) -> None:
        for style, chunk in inline_runs(text):
            for seg in re.split(r"([₂₅])", chunk):
                if not seg:
                    continue
                is_sub = seg in sub_map
                run = par.add_run(sub_map[seg] if is_sub else seg)
                if is_sub:
                    run.font.subscript = True
                if style == "author":
                    run.font.highlight_color = WD_COLOR_INDEX.YELLOW
                elif style == "code":
                    run.font.name = "Courier New"
                    run.font.size = Pt(8.5 if table_cell else 9)
                elif style == "bold":
                    run.bold = True
                    if table_cell:
                        run.font.name = "Arial"
                        run.font.size = Pt(9)
                elif style == "italic":
                    run.italic = True
                    if table_cell:
                        run.font.name = "Arial"
                        run.font.size = Pt(9)
                elif table_cell:
                    run.font.name = "Arial"
                    run.font.size = Pt(9)

    for kind, payload in parts:
        if kind in ("h1", "h2", "h3"):
            level = {"h1": 0, "h2": 1, "h3": 2}[kind]
            if level == 0:
                par = doc.add_paragraph(style="Title")
                fill(par, str(payload))
            else:
                par = doc.add_heading(level=level)
                par.paragraph_format.keep_with_next = True
                fill(par, str(payload))
        elif kind == "p":
            txt = str(payload)
            par = doc.add_paragraph(style="Normal")
            if REF_LINE.match(txt):
                par.paragraph_format.left_indent = Mm(6)
                par.paragraph_format.first_line_indent = Mm(-6)
                par.paragraph_format.space_after = Pt(3)
            fill(par, txt)
        elif kind == "ul":
            for item in payload:  # type: ignore[union-attr]
                par = doc.add_paragraph(style="List Paragraph")
                par.paragraph_format.left_indent = Mm(7)
                par.paragraph_format.first_line_indent = Mm(-3.5)
                fill(par, "• " + str(item))
        elif kind == "code":
            par = doc.add_paragraph(style="Normal")
            run = par.add_run(str(payload))
            run.font.name = "Courier New"
            run.font.size = Pt(8.5)
        elif kind == "table":
            from docx.table import Table as DocxTable

            body.insert(len(body) - 1, metadata_tbl)  # before the final sectPr
            table = DocxTable(metadata_tbl, doc._body)
            rows = payload  # type: ignore[assignment]
            for r, cells in enumerate(rows[1:], start=1):  # skip our header row
                cell = table.cell(r, len(table.columns) - 1)
                for extra_par in cell.paragraphs[1:]:
                    extra_par._element.getparent().remove(extra_par._element)
                p0 = cell.paragraphs[0]
                for child in list(p0._p):
                    if child.tag.endswith("}r") or child.tag.endswith("}hyperlink"):
                        p0._p.remove(child)
                fill(p0, str(cells[-1]), table_cell=True)
        elif kind == "fig":
            number, caption = payload  # type: ignore[misc]
            pic_par = doc.add_paragraph(style="Normal")
            pic_par.paragraph_format.keep_with_next = True
            pic_par.add_run().add_picture(str(FIGURES[number]), width=Mm(165))
            cap_par = doc.add_paragraph(style="Caption")
            fill(cap_par, f"**Fig. {number}.** {caption}")

    doc.save(str(target))
    _scrub_docx_package(target)


def _find_dejavu_font_dir() -> Path:
    """Locate bundled DejaVu TrueType fonts (Matplotlib mpl-data)."""
    try:
        import matplotlib

        candidate = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        if (candidate / "DejaVuSans.ttf").is_file():
            return candidate
    except ImportError:
        pass
    raise FileNotFoundError(
        "Could not find DejaVuSans.ttf via matplotlib; run with the package's virtualenv."
    )


def build_pdf(parts: list[tuple[str, object]], target: Path) -> None:
    from xml.sax.saxutils import escape

    from PIL import Image as PILImage
    from reportlab import rl_config
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        Image,
        KeepTogether,
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    rl_config.invariant = 1

    ttf_dir = _find_dejavu_font_dir()
    fonts = {
        "DejaVuSans": "DejaVuSans.ttf",
        "DejaVuSans-Bold": "DejaVuSans-Bold.ttf",
        "DejaVuSans-Oblique": "DejaVuSans-Oblique.ttf",
        "DejaVuSans-BoldOblique": "DejaVuSans-BoldOblique.ttf",
        "DejaVuSansMono": "DejaVuSansMono.ttf",
        "DejaVuSansMono-Bold": "DejaVuSansMono-Bold.ttf",
    }
    for font_name, filename in fonts.items():
        if font_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font_name, str(ttf_dir / filename)))
    registerFontFamily(
        "DejaVuSans",
        normal="DejaVuSans",
        bold="DejaVuSans-Bold",
        italic="DejaVuSans-Oblique",
        boldItalic="DejaVuSans-BoldOblique",
    )
    registerFontFamily(
        "DejaVuSansMono",
        normal="DejaVuSansMono",
        bold="DejaVuSansMono-Bold",
        italic="DejaVuSansMono",
        boldItalic="DejaVuSansMono-Bold",
    )
    rl_config.canvas_basefontname = "DejaVuSans"

    ss = getSampleStyleSheet()
    body = ParagraphStyle(
        "body",
        parent=ss["BodyText"],
        fontName="DejaVuSans",
        fontSize=9.0,
        leading=12.0,
        spaceAfter=4.2,
    )
    bullet_style = ParagraphStyle(
        "bullet",
        parent=body,
        leftIndent=12,
        bulletIndent=4,
        bulletFontName="DejaVuSans",
        bulletFontSize=9.0,
    )
    ref_style = ParagraphStyle(
        "ref",
        parent=body,
        fontSize=7.4,
        leading=8.9,
        leftIndent=18,
        firstLineIndent=-18,
        spaceAfter=1.1,
    )
    small = ParagraphStyle(
        "small",
        parent=body,
        fontName="DejaVuSans",
        fontSize=7.8,
        leading=10.0,
    )
    code_style = ParagraphStyle(
        "code",
        fontName="DejaVuSansMono",
        fontSize=7.6,
        leading=9.6,
        leftIndent=6,
        spaceBefore=2,
        spaceAfter=4,
    )
    styles = {
        "h1": ParagraphStyle(
            "t",
            parent=ss["Title"],
            fontName="DejaVuSans-Bold",
            fontSize=13.5,
            leading=17.5,
            spaceAfter=6,
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=ss["Heading2"],
            fontName="DejaVuSans-Bold",
            fontSize=11.0,
            leading=14.0,
            spaceBefore=9,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "h3": ParagraphStyle(
            "h3",
            parent=ss["Heading3"],
            fontName="DejaVuSans-Bold",
            fontSize=9.8,
            leading=12.5,
            spaceBefore=6,
            spaceAfter=3,
            keepWithNext=True,
        ),
    }

    def markup(text: str) -> str:
        out = []
        for style, chunk in inline_runs(text):
            chunk = escape(chunk)
            chunk = chunk.replace("₂", "<sub>2</sub>").replace("₅", "<sub>5</sub>")
            if style == "author":
                out.append(f'<font backColor="#FFF3A0">{chunk}</font>')
            elif style == "code":
                out.append(f'<font face="DejaVuSansMono">{chunk}</font>')
            elif style == "bold":
                out.append(f"<b>{chunk}</b>")
            elif style == "italic":
                out.append(f"<i>{chunk}</i>")
            else:
                out.append(chunk)
        return "".join(out)

    def draw_page_number(canvas, doc_obj) -> None:
        canvas.saveState()
        canvas.setFont("DejaVuSans", 8)
        canvas.setFillColor(colors.HexColor("#57606a"))
        canvas.drawCentredString(A4[0] / 2.0, 11 * mm, str(doc_obj.page))
        canvas.restoreState()

    story = []
    for kind, payload in parts:
        if kind in styles:
            story.append(Paragraph(markup(str(payload)), styles[kind]))
        elif kind == "p":
            txt = str(payload)
            if REF_LINE.match(txt):
                story.append(KeepTogether([Paragraph(markup(txt), ref_style)]))
            else:
                story.append(Paragraph(markup(txt), body))
        elif kind == "ul":
            for item in payload:  # type: ignore[union-attr]
                story.append(Paragraph(markup(str(item)), bullet_style, bulletText="•"))
        elif kind == "code":
            story.append(Preformatted(str(payload), code_style))
        elif kind == "table":
            rows = payload  # type: ignore[assignment]
            data = [[Paragraph(markup(str(c)), small) for c in row] for row in rows]
            table = Table(data, colWidths=[12 * mm, 52 * mm, 106 * mm], repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EDF2")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("FONTNAME", (0, 0), (-1, -1), "DejaVuSans"),
                    ]
                )
            )
            story += [table, Spacer(1, 5)]
        elif kind == "fig":
            number, caption = payload  # type: ignore[misc]
            path = FIGURES[number]
            with PILImage.open(path) as img:
                w, h = img.size
            width = 168 * mm
            story.append(
                KeepTogether(
                    [
                        Image(str(path), width=width, height=width * h / w),
                        Spacer(1, 2),
                        Paragraph(markup(f"**Fig. {number}.** {caption}"), small),
                        Spacer(1, 5),
                    ]
                )
            )

    doc = SimpleDocTemplate(
        str(target),
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=DOC_TITLE,
        author=DOC_AUTHOR,
        subject=DOC_SUBJECT,
    )
    doc.build(story, onFirstPage=draw_page_number, onLaterPages=draw_page_number)


if __name__ == "__main__":
    parts = blocks(SOURCE.read_text(encoding="utf-8"))
    build_docx(parts, HERE / "manuscript_draft.docx")
    build_pdf(parts, HERE / "manuscript_draft.pdf")
    print("written: manuscript_draft.docx, manuscript_draft.pdf")
