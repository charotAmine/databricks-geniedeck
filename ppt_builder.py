"""
Ergonomic Slide Builder — python-pptx

Converts the structured slide JSON (from llm_processor) into a polished,
presentation-ready PowerPoint deck.

Design system
─────────────
  Primary    #1B2A4A  (dark navy)
  Accent     #2D82B7  (steel blue)
  Highlight  #E8792F  (warm orange)
  Light BG   #F4F6F9  (off-white)
  Text dark  #1E1E1E
  Text light #FFFFFF
"""

import os
import tempfile
from typing import Any, Dict, List

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# ── Colour palette ───────────────────────────────────────────────────────────

CLR_PRIMARY = RGBColor(0x1B, 0x2A, 0x4A)
CLR_ACCENT = RGBColor(0x2D, 0x82, 0xB7)
CLR_HIGHLIGHT = RGBColor(0xE8, 0x79, 0x2F)
CLR_LIGHT_BG = RGBColor(0xF4, 0xF6, 0xF9)
CLR_TEXT_DARK = RGBColor(0x1E, 0x1E, 0x1E)
CLR_TEXT_LIGHT = RGBColor(0xFF, 0xFF, 0xFF)
CLR_MUTED = RGBColor(0x7A, 0x7A, 0x7A)

FONT_HEADING = "Calibri"
FONT_BODY = "Calibri"

SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)

# Margins
M_LEFT = Inches(0.8)
M_TOP = Inches(0.6)
M_RIGHT = Inches(0.8)
CONTENT_WIDTH = SLIDE_WIDTH - M_LEFT - M_RIGHT


# ── Helpers ──────────────────────────────────────────────────────────────────


def _set_slide_bg(slide, color: RGBColor):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_textbox(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    font_size: int = 18,
    bold: bool = False,
    color: RGBColor = CLR_TEXT_DARK,
    alignment=PP_ALIGN.LEFT,
    font_name: str = FONT_BODY,
    anchor=MSO_ANCHOR.TOP,
):
    txBox = slide.shapes.add_textbox(left, top, width, height)
    tf = txBox.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.paragraphs[0].text = text
    tf.paragraphs[0].font.size = Pt(font_size)
    tf.paragraphs[0].font.bold = bold
    tf.paragraphs[0].font.color.rgb = color
    tf.paragraphs[0].font.name = font_name
    tf.paragraphs[0].alignment = alignment
    txBox.text_frame.paragraphs[0].space_after = Pt(4)
    try:
        tf.vertical_anchor = anchor
    except Exception:
        pass
    return txBox


def _add_bullet_list(
    slide,
    left,
    top,
    width,
    height,
    bullets: List[str],
    font_size: int = 16,
    color: RGBColor = CLR_TEXT_DARK,
    bullet_color: RGBColor | None = None,
):
    txBox = slide.shapes.add_textbox(left, top, width, height)
    tf = txBox.text_frame
    tf.word_wrap = True
    tf.auto_size = None

    for i, bullet in enumerate(bullets):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = bullet
        p.font.size = Pt(font_size)
        p.font.color.rgb = color
        p.font.name = FONT_BODY
        p.space_before = Pt(6)
        p.space_after = Pt(6)
        p.level = 0

        pPr = p._pPr
        if pPr is None:
            from pptx.oxml.ns import qn
            pPr = p._p.get_or_add_pPr()

        from pptx.oxml.ns import qn
        from lxml import etree

        buNone = pPr.find(qn("a:buNone"))
        if buNone is not None:
            pPr.remove(buNone)

        for old in pPr.findall(qn("a:buChar")):
            pPr.remove(old)
        for old in pPr.findall(qn("a:buFont")):
            pPr.remove(old)
        for old in pPr.findall(qn("a:buClr")):
            pPr.remove(old)

        bc = bullet_color or CLR_ACCENT
        buClr = etree.SubElement(pPr, qn("a:buClr"))
        srgb = etree.SubElement(buClr, qn("a:srgbClr"))
        srgb.set("val", str(bc))

        buFont = etree.SubElement(pPr, qn("a:buFont"))
        buFont.set("typeface", "Arial")

        buChar = etree.SubElement(pPr, qn("a:buChar"))
        buChar.set("char", "\u2022")

    return txBox


def _add_accent_bar(slide, left, top, width, height, color: RGBColor = CLR_ACCENT):
    shape = slide.shapes.add_shape(
        1, left, top, width, height  # MSO_SHAPE.RECTANGLE
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    return shape


def _add_slide_number(slide, number: int):
    _add_textbox(
        slide,
        SLIDE_WIDTH - Inches(1),
        SLIDE_HEIGHT - Inches(0.45),
        Inches(0.6),
        Inches(0.35),
        str(number),
        font_size=10,
        color=CLR_MUTED,
        alignment=PP_ALIGN.RIGHT,
    )


# ── Slide builders ───────────────────────────────────────────────────────────


def _build_title_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    _set_slide_bg(slide, CLR_PRIMARY)

    _add_accent_bar(slide, Inches(0), Inches(2.8), SLIDE_WIDTH, Inches(0.06), CLR_ACCENT)

    _add_textbox(
        slide, M_LEFT, Inches(1.6), CONTENT_WIDTH, Inches(1.4),
        data.get("title", ""),
        font_size=40, bold=True, color=CLR_TEXT_LIGHT,
        font_name=FONT_HEADING, alignment=PP_ALIGN.LEFT,
    )

    _add_textbox(
        slide, M_LEFT, Inches(3.2), CONTENT_WIDTH, Inches(0.8),
        data.get("subtitle", ""),
        font_size=20, color=CLR_ACCENT,
        alignment=PP_ALIGN.LEFT,
    )


def _build_section_header(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_PRIMARY)

    _add_accent_bar(slide, M_LEFT, Inches(3.0), Inches(2), Inches(0.05), CLR_HIGHLIGHT)

    _add_textbox(
        slide, M_LEFT, Inches(3.2), CONTENT_WIDTH, Inches(1.2),
        data.get("title", ""),
        font_size=36, bold=True, color=CLR_TEXT_LIGHT,
        font_name=FONT_HEADING,
    )
    _add_slide_number(slide, num)


def _build_content_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_LIGHT_BG)

    _add_accent_bar(slide, Inches(0), Inches(0), Inches(0.08), SLIDE_HEIGHT, CLR_PRIMARY)

    _add_textbox(
        slide, M_LEFT + Inches(0.1), M_TOP, CONTENT_WIDTH, Inches(0.7),
        data.get("title", ""),
        font_size=26, bold=True, color=CLR_PRIMARY,
        font_name=FONT_HEADING,
    )

    _add_accent_bar(
        slide, M_LEFT + Inches(0.1), Inches(1.25),
        Inches(1.5), Inches(0.035), CLR_ACCENT,
    )

    bullets = data.get("bullets", [])
    _add_bullet_list(
        slide, M_LEFT + Inches(0.3), Inches(1.6),
        CONTENT_WIDTH - Inches(0.4), Inches(5.0),
        bullets, font_size=17, color=CLR_TEXT_DARK,
    )
    _add_slide_number(slide, num)


def _build_two_column_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_LIGHT_BG)

    _add_accent_bar(slide, Inches(0), Inches(0), SLIDE_WIDTH, Inches(0.06), CLR_PRIMARY)

    _add_textbox(
        slide, M_LEFT, M_TOP + Inches(0.1), CONTENT_WIDTH, Inches(0.7),
        data.get("title", ""),
        font_size=26, bold=True, color=CLR_PRIMARY,
        font_name=FONT_HEADING,
    )

    col_width = (CONTENT_WIDTH - Inches(0.6)) / 2
    col_top = Inches(1.6)
    gutter = Inches(0.6)

    # Left column
    _add_textbox(
        slide, M_LEFT, col_top, col_width, Inches(0.5),
        data.get("left_title", ""),
        font_size=18, bold=True, color=CLR_ACCENT,
    )
    _add_bullet_list(
        slide, M_LEFT, col_top + Inches(0.6),
        col_width, Inches(4.5),
        data.get("left_bullets", []),
        font_size=15, color=CLR_TEXT_DARK,
    )

    # Divider line
    divider_x = M_LEFT + col_width + gutter / 2 - Inches(0.01)
    _add_accent_bar(
        slide, divider_x, col_top,
        Inches(0.02), Inches(5.0), CLR_MUTED,
    )

    # Right column
    right_left = M_LEFT + col_width + gutter
    _add_textbox(
        slide, right_left, col_top, col_width, Inches(0.5),
        data.get("right_title", ""),
        font_size=18, bold=True, color=CLR_ACCENT,
    )
    _add_bullet_list(
        slide, right_left, col_top + Inches(0.6),
        col_width, Inches(4.5),
        data.get("right_bullets", []),
        font_size=15, color=CLR_TEXT_DARK,
    )
    _add_slide_number(slide, num)


def _build_key_metrics_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_PRIMARY)

    _add_textbox(
        slide, M_LEFT, M_TOP, CONTENT_WIDTH, Inches(0.7),
        data.get("title", "Key Metrics"),
        font_size=28, bold=True, color=CLR_TEXT_LIGHT,
        font_name=FONT_HEADING,
    )

    _add_accent_bar(slide, M_LEFT, Inches(1.25), Inches(1.5), Inches(0.04), CLR_HIGHLIGHT)

    metrics = data.get("metrics", [])[:4]
    if not metrics:
        _add_slide_number(slide, num)
        return

    card_gap = Inches(0.4)
    total_gap = card_gap * (len(metrics) - 1)
    card_width = int((CONTENT_WIDTH - total_gap) / len(metrics))
    card_height = Inches(3.2)
    card_top = Inches(2.4)

    for i, m in enumerate(metrics):
        card_left = M_LEFT + i * (card_width + card_gap)

        card = slide.shapes.add_shape(
            1, card_left, card_top, card_width, card_height
        )
        card.fill.solid()
        card.fill.fore_color.rgb = RGBColor(0x24, 0x3B, 0x63)
        card.line.fill.background()
        card.shadow.inherit = False

        _add_accent_bar(
            slide, card_left, card_top,
            card_width, Inches(0.05), CLR_ACCENT,
        )

        _add_textbox(
            slide,
            card_left + Inches(0.25),
            card_top + Inches(0.4),
            card_width - Inches(0.5),
            Inches(0.5),
            m.get("label", ""),
            font_size=13, bold=True, color=CLR_ACCENT,
            alignment=PP_ALIGN.CENTER,
        )

        _add_textbox(
            slide,
            card_left + Inches(0.25),
            card_top + Inches(1.0),
            card_width - Inches(0.5),
            Inches(1.0),
            m.get("value", ""),
            font_size=36, bold=True, color=CLR_TEXT_LIGHT,
            alignment=PP_ALIGN.CENTER,
            font_name=FONT_HEADING,
        )

        _add_textbox(
            slide,
            card_left + Inches(0.25),
            card_top + Inches(2.2),
            card_width - Inches(0.5),
            Inches(0.6),
            m.get("detail", ""),
            font_size=11, color=CLR_MUTED,
            alignment=PP_ALIGN.CENTER,
        )

    _add_slide_number(slide, num)


def _build_takeaway_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_PRIMARY)

    _add_textbox(
        slide, M_LEFT, M_TOP, CONTENT_WIDTH, Inches(0.7),
        data.get("title", "Key Takeaway"),
        font_size=28, bold=True, color=CLR_TEXT_LIGHT,
        font_name=FONT_HEADING,
    )

    _add_accent_bar(slide, M_LEFT, Inches(1.3), Inches(3), Inches(0.05), CLR_HIGHLIGHT)

    _add_textbox(
        slide, M_LEFT, Inches(2.0), CONTENT_WIDTH, Inches(1.5),
        data.get("message", ""),
        font_size=28, bold=True, color=CLR_HIGHLIGHT,
        font_name=FONT_HEADING,
    )

    supporting = data.get("supporting_points", [])
    if supporting:
        _add_bullet_list(
            slide, M_LEFT + Inches(0.2), Inches(4.0),
            CONTENT_WIDTH - Inches(0.4), Inches(3.0),
            supporting, font_size=16,
            color=CLR_TEXT_LIGHT,
            bullet_color=CLR_ACCENT,
        )
    _add_slide_number(slide, num)


# ── Chart colour series ──────────────────────────────────────────────────────

CHART_COLORS = [
    RGBColor(0x2D, 0x82, 0xB7),  # steel blue
    RGBColor(0xE8, 0x79, 0x2F),  # warm orange
    RGBColor(0x10, 0xB9, 0x81),  # emerald
    RGBColor(0x8B, 0x5C, 0xF6),  # violet
    RGBColor(0xEF, 0x44, 0x44),  # red
    RGBColor(0xF5, 0x9E, 0x0B),  # amber
    RGBColor(0x06, 0xB6, 0xD4),  # cyan
    RGBColor(0xEC, 0x48, 0x99),  # pink
]


def _style_chart_frame(chart_framework, slide, data: Dict, num: int,
                       chart_bottom: float = 5.2):
    """Shared styling: title, accent bar, insight bullets, slide number."""
    _add_textbox(
        slide, M_LEFT + Inches(0.1), M_TOP, CONTENT_WIDTH, Inches(0.7),
        data.get("title", ""),
        font_size=26, bold=True, color=CLR_PRIMARY, font_name=FONT_HEADING,
    )
    _add_accent_bar(
        slide, M_LEFT + Inches(0.1), Inches(1.25),
        Inches(1.5), Inches(0.035), CLR_ACCENT,
    )
    bullets = data.get("bullets", [])
    if bullets:
        _add_bullet_list(
            slide, M_LEFT + Inches(0.2), Inches(chart_bottom),
            CONTENT_WIDTH - Inches(0.4), Inches(2.0),
            bullets, font_size=12, color=CLR_TEXT_DARK,
            bullet_color=CLR_ACCENT,
        )
    _add_slide_number(slide, num)


def _apply_series_colors(chart, count: int):
    """Colour each series or point using the palette."""
    plot = chart.plots[0]
    for i in range(min(count, len(CHART_COLORS))):
        try:
            point = plot.series[0].points[i]
            point.format.fill.solid()
            point.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
        except (IndexError, AttributeError):
            pass


def _build_bar_chart_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_LIGHT_BG)
    _add_accent_bar(slide, Inches(0), Inches(0), Inches(0.08), SLIDE_HEIGHT, CLR_PRIMARY)

    chart_data_raw = data.get("chart_data", {})
    categories = chart_data_raw.get("categories", [])
    series_list = chart_data_raw.get("series", [])
    y_label = chart_data_raw.get("y_axis_label", "")
    has_bullets = bool(data.get("bullets"))

    cd = CategoryChartData()
    cd.categories = categories
    for s in series_list:
        cd.add_series(s.get("name", ""), s.get("values", []))

    chart_left = M_LEFT + Inches(0.2)
    chart_top = Inches(1.6)
    chart_w = CONTENT_WIDTH - Inches(0.4)
    chart_h = Inches(3.4) if has_bullets else Inches(4.5)

    chart_frame = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, chart_left, chart_top, chart_w, chart_h, cd,
    )
    chart = chart_frame.chart
    chart.has_legend = len(series_list) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)
        chart.legend.font.color.rgb = CLR_TEXT_DARK

    plot = chart.plots[0]
    plot.gap_width = 80

    for i, s in enumerate(plot.series):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]

    chart.category_axis.tick_labels.font.size = Pt(9)
    chart.category_axis.tick_labels.font.color.rgb = CLR_TEXT_DARK
    chart.value_axis.tick_labels.font.size = Pt(9)
    chart.value_axis.tick_labels.font.color.rgb = CLR_MUTED
    chart.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)
    if y_label:
        chart.value_axis.has_title = True
        chart.value_axis.axis_title.text_frame.paragraphs[0].text = y_label
        chart.value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(9)
        chart.value_axis.axis_title.text_frame.paragraphs[0].font.color.rgb = CLR_MUTED

    _style_chart_frame(chart_frame, slide, data, num, chart_bottom=5.2 if has_bullets else 6.5)


def _build_line_chart_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_LIGHT_BG)
    _add_accent_bar(slide, Inches(0), Inches(0), Inches(0.08), SLIDE_HEIGHT, CLR_PRIMARY)

    chart_data_raw = data.get("chart_data", {})
    categories = chart_data_raw.get("categories", [])
    series_list = chart_data_raw.get("series", [])
    y_label = chart_data_raw.get("y_axis_label", "")
    has_bullets = bool(data.get("bullets"))

    cd = CategoryChartData()
    cd.categories = categories
    for s in series_list:
        cd.add_series(s.get("name", ""), s.get("values", []))

    chart_h = Inches(3.4) if has_bullets else Inches(4.5)
    chart_frame = slide.shapes.add_chart(
        XL_CHART_TYPE.LINE_MARKERS,
        M_LEFT + Inches(0.2), Inches(1.6),
        CONTENT_WIDTH - Inches(0.4), chart_h, cd,
    )
    chart = chart_frame.chart
    chart.has_legend = len(series_list) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(10)

    for i, s in enumerate(chart.plots[0].series):
        s.format.line.color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
        s.format.line.width = Pt(2.5)
        s.smooth = True

    chart.category_axis.tick_labels.font.size = Pt(9)
    chart.category_axis.tick_labels.font.color.rgb = CLR_TEXT_DARK
    chart.value_axis.tick_labels.font.size = Pt(9)
    chart.value_axis.tick_labels.font.color.rgb = CLR_MUTED
    chart.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)
    if y_label:
        chart.value_axis.has_title = True
        chart.value_axis.axis_title.text_frame.paragraphs[0].text = y_label
        chart.value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(9)
        chart.value_axis.axis_title.text_frame.paragraphs[0].font.color.rgb = CLR_MUTED

    _style_chart_frame(chart_frame, slide, data, num, chart_bottom=5.2 if has_bullets else 6.5)


def _build_pie_chart_slide(prs: Presentation, data: Dict, num: int):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, CLR_LIGHT_BG)
    _add_accent_bar(slide, Inches(0), Inches(0), Inches(0.08), SLIDE_HEIGHT, CLR_PRIMARY)

    chart_data_raw = data.get("chart_data", {})
    categories = chart_data_raw.get("categories", [])
    values = chart_data_raw.get("values", [])
    has_bullets = bool(data.get("bullets"))

    cd = CategoryChartData()
    cd.categories = categories
    cd.add_series("Value", values)

    chart_h = Inches(3.4) if has_bullets else Inches(4.5)
    chart_frame = slide.shapes.add_chart(
        XL_CHART_TYPE.PIE,
        M_LEFT + Inches(1.5), Inches(1.6),
        Inches(5.5), chart_h, cd,
    )
    chart = chart_frame.chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.RIGHT
    chart.legend.include_in_layout = False
    chart.legend.font.size = Pt(11)
    chart.legend.font.color.rgb = CLR_TEXT_DARK

    plot = chart.plots[0]
    for i in range(len(categories)):
        try:
            pt = plot.series[0].points[i]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = CHART_COLORS[i % len(CHART_COLORS)]
        except (IndexError, AttributeError):
            pass

    plot.series[0].data_labels.show_percentage = True
    plot.series[0].data_labels.font.size = Pt(10)
    plot.series[0].data_labels.font.color.rgb = CLR_TEXT_DARK

    _style_chart_frame(chart_frame, slide, data, num, chart_bottom=5.2 if has_bullets else 6.5)


# ── Dispatcher ───────────────────────────────────────────────────────────────

_BUILDERS = {
    "title": _build_title_slide,
    "section_header": _build_section_header,
    "content": _build_content_slide,
    "two_column": _build_two_column_slide,
    "key_metrics": _build_key_metrics_slide,
    "bar_chart": _build_bar_chart_slide,
    "line_chart": _build_line_chart_slide,
    "pie_chart": _build_pie_chart_slide,
    "takeaway": _build_takeaway_slide,
}


def create_ergonomic_deck(
    slide_data: Dict[str, Any],
    output_path: str | None = None,
) -> str:
    """Build a polished PowerPoint deck from structured slide JSON.

    Parameters
    ----------
    slide_data : dict
        Must contain a ``slides`` list (see llm_processor.SLIDE_SCHEMA_DESCRIPTION).
    output_path : str, optional
        Where to save the .pptx file.  Defaults to a temp file.

    Returns
    -------
    str
        Absolute path to the saved .pptx file.
    """
    prs = Presentation()
    prs.slide_width = SLIDE_WIDTH
    prs.slide_height = SLIDE_HEIGHT

    slides = slide_data.get("slides", [])

    for idx, s in enumerate(slides):
        layout = s.get("layout", "content")
        builder = _BUILDERS.get(layout, _build_content_slide)
        builder(prs, s, idx + 1)

        pitch = s.get("pitch", "")
        if pitch:
            notes_slide = prs.slides[-1].notes_slide
            notes_slide.notes_text_frame.text = pitch

    if output_path is None:
        output_path = os.path.join(tempfile.gettempdir(), "deep_research_deck.pptx")

    prs.save(output_path)
    return os.path.abspath(output_path)
