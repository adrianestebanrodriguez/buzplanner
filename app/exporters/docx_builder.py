"""Exportador del Plan de Negocio ejecutivo en Word (`.docx`, python-docx).

Estructura del documento:
1. Portada (marca, título del plan, proyecto, ubicación y fecha).
2. Resumen financiero (tarjetas de indicadores, tabla de proyección P&G,
   unit economics y uso de fondos).
3. Capítulos del plan (markdown simple: ## / ###, viñetas, **negritas**).
4. Fuentes de investigación (si existen) y notas de auditoría.
5. Guion del Pitch Deck.
6. Pie de página con número de página y marca.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.exporters.common import (
    build_chart_images,
    cleanup_chart_images,
    datos_proyecto,
    fecha_larga,
    inline_tokens,
    output_path,
    parse_markdown,
)
from app.schemas.input_schema import ETAPAS, MODELOS_NEGOCIO, USO_FONDOS_CATEGORIAS

# Paleta de marca
HEX_BRAND = "0F766E"
HEX_BRAND_DARK = "115E59"
HEX_ACCENT = "2563EB"
HEX_DARK = "0F172A"
HEX_SLATE = "475569"
HEX_SUBTLE = "E2E8F0"
HEX_ICE = "F8FAFC"
HEX_SOFT_BG = "F1F5F9"
HEX_SUCCESS = "16A34A"
HEX_WARNING = "D97706"
HEX_ERROR = "DC2626"
HEX_MINT = "D1FAE5"
HEX_AMBER_BG = "FEF3C7"
HEX_AMBER_TXT = "92400E"
HEX_RED_BG = "FEE2E2"
HEX_RED_TXT = "991B1B"

RGB_DARK = RGBColor.from_string(HEX_DARK)
RGB_SLATE = RGBColor.from_string(HEX_SLATE)
RGB_BRAND = RGBColor.from_string(HEX_BRAND)
RGB_BRAND_DARK = RGBColor.from_string(HEX_BRAND_DARK)
RGB_ACCENT = RGBColor.from_string(HEX_ACCENT)
RGB_WHITE = RGBColor.from_string("FFFFFF")
RGB_WARN = RGBColor.from_string(HEX_AMBER_TXT)
RGB_ERR = RGBColor.from_string(HEX_RED_TXT)

FUENTE_TITULO = "Calibri"
FUENTE_CUERPO = "Calibri"
FUENTE_MONO = "Consolas"


# ---------------------------------------------------------------------------
# Utilidades de bajo nivel (XML de Word)
# ---------------------------------------------------------------------------
def _shade(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _cell_margins(cell, top: int = 70, bottom: int = 70, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for tag, value in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{tag}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _table_borders(table, color: str = "CBD5E1", size: int = 4) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tbl_pr.append(borders)


def _cell_border_bottom(cell, color: str = HEX_BRAND, size: int = 12) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "0")
    bottom.set(qn("w:color"), color)
    borders.append(bottom)
    tc_pr.append(borders)


def _paragraph_border_bottom(paragraph, color: str = HEX_BRAND, size: int = 8) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color)
    pbdr.append(bottom)
    p_pr.append(pbdr)


def _paragraph_shading(paragraph, hex_color: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    p_pr.append(shd)


def _add_field(paragraph, instr: str, size: float = 8.5, color: RGBColor | None = None) -> None:
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = f" {instr} "
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t")
    txt.text = "1"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr_el)
    run._r.append(fld_sep)
    run._r.append(txt)
    run._r.append(fld_end)
    run.font.size = Pt(size)
    run.font.name = FUENTE_CUERPO
    if color is not None:
        run.font.color.rgb = color


def _keep_with_next(paragraph) -> None:
    paragraph.paragraph_format.keep_with_next = True


# ---------------------------------------------------------------------------
# Helpers de contenido
# ---------------------------------------------------------------------------
def _add_text_runs(paragraph, text: str, *, size: float = 10.5, color: RGBColor = RGB_DARK, bold_all: bool = False) -> None:
    for fragmento, negrita, cursiva in inline_tokens(text):
        run = paragraph.add_run(fragmento)
        run.font.name = FUENTE_CUERPO
        run.font.size = Pt(size)
        run.font.color.rgb = color
        run.bold = bool(negrita or bold_all)
        run.italic = bool(cursiva)


def _add_bullet(doc: Document, text: str, *, size: float = 10.5, color: RGBColor = RGB_DARK, numbered: bool = False) -> None:
    p = doc.add_paragraph(style="List Number" if numbered else "List Bullet")
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.2
    _add_text_runs(p, text, size=size, color=color)


def _add_paragraph(doc: Document, text: str, *, size: float = 10.5, color: RGBColor = RGB_DARK, justify: bool = True) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(7)
    p.paragraph_format.line_spacing = 1.25
    if justify:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _add_text_runs(p, text, size=size, color=color)


def _add_h2(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(5)
    _keep_with_next(p)
    run = p.add_run(text)
    run.font.name = FUENTE_TITULO
    run.font.size = Pt(13)
    run.bold = True
    run.font.color.rgb = RGB_BRAND_DARK
    _paragraph_border_bottom(p, color=HEX_SUBTLE, size=6)


def _add_h3(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(3)
    _keep_with_next(p)
    run = p.add_run(text)
    run.font.name = FUENTE_TITULO
    run.font.size = Pt(11)
    run.bold = True
    run.font.color.rgb = RGB_DARK


def _add_markdown(doc: Document, texto: str) -> None:
    for tipo, contenido in parse_markdown(texto):
        if tipo == "h2":
            _add_h2(doc, contenido)
        elif tipo == "h3":
            _add_h3(doc, contenido)
        elif tipo == "bullet":
            _add_bullet(doc, contenido)
        elif tipo == "numbered":
            _add_bullet(doc, contenido, numbered=True)
        else:
            _add_paragraph(doc, contenido)


def _heading(doc: Document, numero: str | None, titulo: str, *, page_break: bool = False) -> None:
    if page_break:
        doc.add_page_break()
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(8)
    _keep_with_next(p)
    if numero:
        r_num = p.add_run(f"{numero}  ")
        r_num.font.name = FUENTE_TITULO
        r_num.font.size = Pt(18)
        r_num.bold = True
        r_num.font.color.rgb = RGB_BRAND
    r = p.add_run(titulo)
    r.font.name = FUENTE_TITULO
    r.font.size = Pt(18)
    r.bold = True
    r.font.color.rgb = RGB_DARK
    _paragraph_border_bottom(p, color=HEX_BRAND, size=10)


def _set_cell_text(
    cell,
    text: str,
    *,
    bold: bool = False,
    color: RGBColor = RGB_DARK,
    size: float = 9,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    mono: bool = False,
) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run(str(text))
    run.font.name = FUENTE_MONO if mono else FUENTE_CUERPO
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = color
    _cell_margins(cell)


def _table_base(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float], *, numeric_from: int = 1, font_size: float = 8.5) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _table_borders(table)
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        _set_cell_text(cell, h, bold=True, color=RGB_WHITE, size=font_size, align=WD_ALIGN_PARAGRAPH.LEFT if i < numeric_from else WD_ALIGN_PARAGRAPH.RIGHT)
        _shade(cell, HEX_BRAND)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            _set_cell_text(
                cells[i],
                value,
                size=font_size,
                bold=(i == 0),
                align=WD_ALIGN_PARAGRAPH.LEFT if i < numeric_from else WD_ALIGN_PARAGRAPH.RIGHT,
                mono=(i >= numeric_from),
            )
    for row in table.rows:
        for i, cell in enumerate(row.cells):
            cell.width = Cm(widths[i])
    # Repetir fila de encabezado si la tabla parte en otra página
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _callout(doc: Document, text: str, *, fill: str = HEX_MINT, color: RGBColor = RGB_BRAND_DARK, bold_prefix: str = "") -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.rows[0].cells[0]
    _shade(cell, fill)
    _cell_margins(cell, top=110, bottom=110, left=160, right=160)
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.2
    if bold_prefix:
        rb = p.add_run(bold_prefix + " ")
        rb.bold = True
        rb.font.size = Pt(9.5)
        rb.font.name = FUENTE_CUERPO
        rb.font.color.rgb = color
    _add_text_runs(p, text, size=9.5, color=color)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _configurar_estilos(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = FUENTE_CUERPO
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGB_DARK
    r_pr = normal.element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.append(r_fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        r_fonts.set(qn(attr), FUENTE_CUERPO)
    # Viñetas y numeración
    for style_name in ("List Bullet", "List Number"):
        style = doc.styles[style_name]
        style.font.name = FUENTE_CUERPO
        style.font.size = Pt(10.5)


def _configurar_pagina(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)
    section.header_distance = Cm(1.0)
    section.footer_distance = Cm(1.0)


def _pie_de_pagina(doc: Document, nombre_proyecto: str) -> None:
    section = doc.sections[0]
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(4)
    # Tabla invisible de 2 columnas para alinear izquierda/derecha
    p.text = ""
    run = p.add_run(f"Progresio Engine  ·  Plan de Negocio — {nombre_proyecto}  ·  Confidencial")
    run.font.name = FUENTE_CUERPO
    run.font.size = Pt(8)
    run.font.color.rgb = RGB_SLATE
    run2 = p.add_run("\t\t")
    run2.font.size = Pt(8)
    r_pag = p.add_run("Página ")
    r_pag.font.name = FUENTE_CUERPO
    r_pag.font.size = Pt(8)
    r_pag.font.color.rgb = RGB_SLATE
    _add_field(p, "PAGE", size=8, color=RGB_SLATE)
    r_de = p.add_run(" de ")
    r_de.font.name = FUENTE_CUERPO
    r_de.font.size = Pt(8)
    r_de.font.color.rgb = RGB_SLATE
    _add_field(p, "NUMPAGES", size=8, color=RGB_SLATE)
    _paragraph_border_bottom_top_border_fix(p)


def _paragraph_border_bottom_top_border_fix(paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    top = OxmlElement("w:top")
    top.set(qn("w:val"), "single")
    top.set(qn("w:sz"), "4")
    top.set(qn("w:space"), "6")
    top.set(qn("w:color"), HEX_SUBTLE)
    pbdr.append(top)
    p_pr.append(pbdr)


# ---------------------------------------------------------------------------
# Secciones del documento
# ---------------------------------------------------------------------------
def _portada(doc: Document, inp: dict[str, Any], res: dict[str, Any]) -> None:
    fin = res.get("finanzas") or {}
    fmt = fin.get("formato") or {}

    for _ in range(3):
        doc.add_paragraph()

    p_marca = doc.add_paragraph()
    p_marca.paragraph_format.space_after = Pt(4)
    r = p_marca.add_run("PROGRESIO ENGINE")
    r.font.name = FUENTE_TITULO
    r.font.size = Pt(11)
    r.bold = True
    r.font.color.rgb = RGB_BRAND
    r_pr = r._r.get_or_add_rPr()
    spacing = OxmlElement("w:spacing")
    spacing.set(qn("w:val"), "60")
    r_pr.append(spacing)

    p_titulo = doc.add_paragraph()
    p_titulo.paragraph_format.space_after = Pt(10)
    r = p_titulo.add_run("Plan de Negocio")
    r.font.name = FUENTE_TITULO
    r.font.size = Pt(36)
    r.bold = True
    r.font.color.rgb = RGB_DARK

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(18)
    r = p_sub.add_run(str(inp.get("nombre_proyecto", "")))
    r.font.name = FUENTE_TITULO
    r.font.size = Pt(22)
    r.bold = True
    r.font.color.rgb = RGB_BRAND_DARK

    p_desc = doc.add_paragraph()
    p_desc.paragraph_format.space_after = Pt(6)
    r = p_desc.add_run(str(inp.get("propuesta_valor", ""))[:260])
    r.font.name = FUENTE_CUERPO
    r.font.size = Pt(12)
    r.italic = True
    r.font.color.rgb = RGB_SLATE
    _paragraph_border_bottom(p_desc, color=HEX_BRAND, size=14)

    doc.add_paragraph()

    ubicacion = ", ".join(x for x in [str(inp.get("ciudad", "")).strip(), str(inp.get("pais", "")).strip()] if x)
    meta = [
        ("Sector", str(inp.get("sector", ""))),
        ("Ubicación", ubicacion),
        ("Etapa", ETAPAS.get(str(inp.get("etapa", "")), str(inp.get("etapa", "")))),
        ("Modelo de negocio", MODELOS_NEGOCIO.get(str(inp.get("modelo_negocio", "")), str(inp.get("modelo_negocio", "")))),
        ("Capital solicitado", fmt.get("capital_solicitado", "N/D")),
        ("Fecha", fecha_larga()),
    ]
    table = doc.add_table(rows=0, cols=2)
    table.autofit = False
    for label, valor in meta:
        cells = table.add_row().cells
        _set_cell_text(cells[0], label.upper(), size=8, bold=True, color=RGB_SLATE)
        _set_cell_text(cells[1], valor, size=10.5, color=RGB_DARK)
        cells[0].width = Cm(5.0)
        cells[1].width = Cm(11.5)
        _cell_margins(cells[0], top=60, bottom=60, left=0, right=80)
        _cell_margins(cells[1], top=60, bottom=60, left=0, right=80)

    for _ in range(3):
        doc.add_paragraph()

    # Tarjetas KPI de portada (4 columnas)
    kpis = [
        ("VAN", fmt.get("van", "N/D")),
        ("TIR", fmt.get("tir", "N/D")),
        ("Payback", fmt.get("payback", "N/D")),
        ("Punto de equilibrio", fmt.get("punto_equilibrio_clientes", "N/D")),
    ]
    kpi_table = doc.add_table(rows=2, cols=len(kpis))
    kpi_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    kpi_table.autofit = False
    _table_borders(kpi_table, color="CCFBF1", size=4)
    for i, (label, valor) in enumerate(kpis):
        top = kpi_table.rows[0].cells[i]
        bottom = kpi_table.rows[1].cells[i]
        _set_cell_text(top, label.upper(), size=7.5, bold=True, color=RGB_BRAND)
        _set_cell_text(bottom, valor, size=12, bold=True, color=RGB_DARK)
        for cell in (top, bottom):
            _shade(cell, "F0FDFA")
            _cell_margins(cell, top=90, bottom=40 if cell is top else 110, left=120, right=120)
            cell.width = Cm(16.6 / len(kpis))
        top.paragraphs[0].paragraph_format.space_after = Pt(2)

    p_nota = doc.add_paragraph()
    p_nota.paragraph_format.space_before = Pt(14)
    r = p_nota.add_run(
        "Documento generado por Progresio Engine. Cifras financieras calculadas de forma determinista en Python "
        "a partir de los supuestos del emprendedor. Las proyecciones son estimaciones y no garantizan resultados futuros."
    )
    r.font.name = FUENTE_CUERPO
    r.font.size = Pt(7.5)
    r.italic = True
    r.font.color.rgb = RGB_SLATE


def _seccion_resumen_financiero(doc: Document, inp: dict[str, Any], res: dict[str, Any], modo_demo: bool) -> None:
    fin = res["finanzas"]
    fmt = fin.get("formato") or {}
    ind = fin.get("indicadores") or {}
    ue = fin.get("unit_economics") or {}
    pe = fin.get("punto_equilibrio") or {}
    proyeccion = fin.get("proyeccion") or []
    moneda = fin.get("moneda", "COP")

    _heading(doc, None, "Resumen Financiero", page_break=True)
    intro = (
        "Indicadores calculados por el motor determinista de Progresio con tasa de descuento de "
        f"{fmt.get('tasa_descuento', 'N/D')}, impuesto de renta del 35 % y horizonte de 5 años. "
        f"Moneda: {moneda}."
    )
    _add_paragraph(doc, intro, size=10, color=RGB_SLATE)

    # Tarjetas KPI (2 filas x 4)
    tarjetas = [
        ("VAN", fmt.get("van", "N/D"), f"Tasa de descuento {fmt.get('tasa_descuento', 'N/D')}"),
        ("TIR", fmt.get("tir", "N/D"), "Rentabilidad anual implícita"),
        ("Payback", fmt.get("payback", "N/D"), f"Descontado: {fmt.get('payback_descontado', 'N/D')}"),
        ("Punto de equilibrio", fmt.get("punto_equilibrio_clientes", "N/D"), str(fmt.get("punto_equilibrio_mes", "N/D"))),
        ("Ingresos año 5", fmt.get("ingresos_anio_5", "N/D"), f"Año 1: {fmt.get('ingresos_anio_1', 'N/D')}"),
        ("LTV / CAC", fmt.get("ltv_cac", "N/D"), f"LTV {fmt.get('ltv', 'N/D')} · CAC {fmt.get('cac', 'N/D')}"),
        ("Margen de contribución", fmt.get("margen_contribucion", "N/D"), f"Precio {fmt.get('precio_promedio', 'N/D')}"),
        ("Capital solicitado", fmt.get("capital_solicitado", "N/D"), f"Inversión inicial {fmt.get('inversion_inicial', 'N/D')}"),
    ]
    for fila in range(2):
        grupo = tarjetas[fila * 4 : (fila + 1) * 4]
        table = doc.add_table(rows=3, cols=4)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        _table_borders(table, color=HEX_SUBTLE, size=4)
        for i, (label, valor, pie) in enumerate(grupo):
            c0, c1, c2 = table.rows[0].cells[i], table.rows[1].cells[i], table.rows[2].cells[i]
            _set_cell_text(c0, label.upper(), size=7, bold=True, color=RGB_SLATE)
            _set_cell_text(c1, valor, size=12.5, bold=True, color=RGB_BRAND_DARK)
            _set_cell_text(c2, pie, size=7, color=RGB_SLATE)
            for cell in (c0, c1, c2):
                _shade(cell, "FFFFFF")
                cell.width = Cm(16.6 / 4)
                _cell_margins(cell, top=45, bottom=45, left=110, right=110)
            c0.paragraphs[0].paragraph_format.space_before = Pt(4)
            c2.paragraphs[0].paragraph_format.space_after = Pt(4)
        doc.add_paragraph().paragraph_format.space_after = Pt(0)

    # --- Tabla P&G -------------------------------------------------------
    if proyeccion:
        _add_h2(doc, "Estado de Resultados Proyectado (P&G)")
        headers = ["Concepto"] + [str(a.get("etiqueta", f"Año {i + 1}")) for i, a in enumerate(proyeccion)]

        def row(label: str, key: str, modo: str = "money") -> list[str]:
            vals: list[str] = []
            for a in proyeccion:
                v = a.get(key, 0) or 0
                if modo == "pct":
                    vals.append(f"{_numero(v, 1)} %")
                elif modo == "num":
                    vals.append(_numero(v))
                else:
                    vals.append(_moneda_fmt(float(v), moneda))
            return [label, *vals]

        rows = [
            row("Clientes al cierre", "clientes_fin", "num"),
            row("Ingresos", "ingresos"),
            row("Costo de ventas", "costo_ventas"),
            row("Utilidad bruta", "utilidad_bruta"),
            row("Gastos fijos", "gastos_fijos"),
            row("EBIT", "ebit"),
            row("Impuestos", "impuestos"),
            row("Utilidad neta", "utilidad_neta"),
            row("Margen bruto", "margen_bruto_pct", "pct"),
            row("Margen EBIT", "margen_ebit_pct", "pct"),
        ]
        widths = [4.4] + [12.2 / len(proyeccion)] * len(proyeccion)
        _table_base(doc, headers, rows, widths, font_size=8)

    # --- Unit economics ----------------------------------------------------
    _add_h2(doc, "Unit Economics y Punto de Equilibrio")
    ue_rows = [
        ["LTV (valor de vida del cliente)", fmt.get("ltv", "N/D")],
        ["CAC (costo de adquisición)", fmt.get("cac", "N/D")],
        ["Relación LTV / CAC", fmt.get("ltv_cac", "N/D")],
        ["Margen de contribución unitario", fmt.get("margen_contribucion", "N/D")],
        ["Churn mensual", fmt.get("churn_mensual", "N/D")],
        ["Vida esperada del cliente", fmt.get("vida_cliente_meses", "N/D")],
        ["Clientes para punto de equilibrio", fmt.get("punto_equilibrio_clientes", "N/D")],
        ["Ingresos mensuales de equilibrio", fmt.get("punto_equilibrio_ingresos", "N/D")],
        ["Mes en que se alcanza el equilibrio", fmt.get("punto_equilibrio_mes", "N/D")],
        ["Valor terminal (perpetuidad g = 2 %)", fmt.get("valor_terminal", "N/D")],
    ]
    _table_base(doc, ["Métrica", "Valor"], ue_rows, [9.0, 7.6], numeric_from=1, font_size=9)

    # --- Uso de fondos -----------------------------------------------------
    uso = fin.get("uso_fondos") or []
    if uso:
        _add_h2(doc, f"Uso de Fondos — {fmt.get('capital_solicitado', 'N/D')}")
        uso_rows = [
            [str(u.get("categoria", "")), f"{(u.get('porcentaje', 0) or 0):.0f} %", _moneda_fmt(float(u.get("monto", 0) or 0), moneda)]
            for u in uso
        ]
        uso_rows.append(["Total", "100 %", _moneda_fmt(ind.get("capital_solicitado", 0) or 0, moneda)])
        _table_base(doc, ["Categoría", "Porcentaje", "Monto"], uso_rows, [8.0, 3.6, 5.0], numeric_from=1, font_size=9)

    # --- Advertencias ------------------------------------------------------
    advertencias = fin.get("advertencias") or []
    if advertencias:
        _add_h2(doc, "Advertencias del modelo financiero")
        for adv in advertencias:
            _callout(doc, str(adv), fill=HEX_AMBER_BG, color=RGB_WARN, bold_prefix="Atención:")

    notas = fin.get("notas_metodologicas") or []
    if notas:
        _add_h3(doc, "Notas metodológicas")
        for nota in notas:
            _add_bullet(doc, str(nota), size=8.5, color=RGB_SLATE)


def _numero(v: float | int | None, decimales: int = 0) -> str:
    if v is None:
        return "0"
    try:
        texto = f"{float(v):,.{decimales}f}"
    except (TypeError, ValueError):
        return str(v)
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def _moneda_fmt(v: float, moneda: str) -> str:
    prefijo = "US$" if moneda == "USD" else "$"
    signo = "-" if v < 0 else ""
    return f"{signo}{prefijo}{_numero(abs(v))}"


def _seccion_capitulos(doc: Document, editorial: dict[str, Any]) -> None:
    capitulos = sorted(editorial.get("capitulos") or [], key=lambda c: c.get("orden", 0))
    for i, cap in enumerate(capitulos, start=1):
        _heading(doc, f"{i:02d}", str(cap.get("titulo", "")), page_break=True)
        _add_markdown(doc, str(cap.get("contenido", "")))


def _seccion_fuentes_y_auditoria(doc: Document, res: dict[str, Any], editorial: dict[str, Any]) -> None:
    mercado = res.get("mercado") or {}
    fuentes = mercado.get("fuentes") or []
    auditoria = editorial.get("auditoria") or {}

    if fuentes or mercado.get("advertencia"):
        _heading(doc, None, "Fuentes y Notas de Investigación", page_break=True)
        if mercado.get("resumen_ejecutivo"):
            _add_paragraph(doc, str(mercado["resumen_ejecutivo"]), size=10)
        if fuentes:
            _add_h2(doc, "Fuentes consultadas")
            for i, f in enumerate(fuentes, start=1):
                titulo = str(f.get("titulo") or f.get("url") or "Fuente")
                url = str(f.get("url") or "")
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(4)
                p.paragraph_format.left_indent = Cm(0.5)
                p.paragraph_format.first_line_indent = Cm(-0.5)
                r = p.add_run(f"[{i}] {titulo}. ")
                r.font.size = Pt(9)
                r.font.name = FUENTE_CUERPO
                r.font.color.rgb = RGB_DARK
                if url:
                    r2 = p.add_run(url)
                    r2.font.size = Pt(9)
                    r2.font.name = FUENTE_CUERPO
                    r2.font.color.rgb = RGB_ACCENT
                    r2.underline = True
        else:
            _callout(
                doc,
                "Esta sección se generó sin búsqueda web en tiempo real. No contiene fuentes verificadas; "
                "debe completarse con investigación primaria antes de presentar el plan a inversionistas.",
                fill=HEX_AMBER_BG,
                color=RGB_WARN,
                bold_prefix="Modo demostración:",
            )
        supuestos = mercado.get("supuestos") or []
        if supuestos:
            _add_h2(doc, "Supuestos y vacíos de información")
            for s in supuestos:
                _add_bullet(doc, str(s), size=9.5, color=RGB_SLATE)

    # --- Auditoría editorial ----------------------------------------------
    if auditoria:
        _heading(doc, None, "Auditoría de Coherencia Financiera", page_break=not bool(fuentes))
        consistente = bool(auditoria.get("consistente", True))
        if consistente:
            _callout(doc, str(auditoria.get("resumen", "")), fill=HEX_MINT, color=RGB_BRAND_DARK, bold_prefix="Resultado:")
        else:
            _callout(doc, str(auditoria.get("resumen", "")), fill=HEX_RED_BG, color=RGB_ERR, bold_prefix="Revisar:")
        discrepancias = auditoria.get("discrepancias") or []
        if discrepancias:
            _add_h2(doc, "Posibles discrepancias detectadas")
            for d in discrepancias:
                _add_bullet(doc, str(d), size=9.5, color=RGB_ERR)
        notas = auditoria.get("notas") or []
        if notas:
            _add_h2(doc, "Notas de auditoría")
            for n in notas:
                _add_bullet(doc, str(n), size=9.5, color=RGB_SLATE)


def _seccion_pitch(doc: Document, editorial: dict[str, Any]) -> None:
    slides = sorted(editorial.get("pitch_deck") or [], key=lambda s: s.get("numero", 0))
    if not slides:
        return
    _heading(doc, None, "Guion del Pitch Deck", page_break=True)
    _add_paragraph(
        doc,
        "Guion estructurado para la presentación ante inversionistas. Cada diapositiva incluye los puntos clave "
        "a proyectar y una nota para el expositor.",
        size=10,
        color=RGB_SLATE,
    )
    for slide in slides:
        num = slide.get("numero", 0)
        p_titulo = doc.add_paragraph()
        p_titulo.paragraph_format.space_before = Pt(12)
        p_titulo.paragraph_format.space_after = Pt(3)
        _keep_with_next(p_titulo)
        r_num = p_titulo.add_run(f"Diapositiva {num}  ·  ")
        r_num.font.name = FUENTE_TITULO
        r_num.font.size = Pt(8.5)
        r_num.bold = True
        r_num.font.color.rgb = RGB_BRAND
        r_tit = p_titulo.add_run(str(slide.get("titulo", "")))
        r_tit.font.name = FUENTE_TITULO
        r_tit.font.size = Pt(13)
        r_tit.bold = True
        r_tit.font.color.rgb = RGB_DARK
        for punto in slide.get("puntos") or []:
            _add_bullet(doc, str(punto), size=10)
        notas = str(slide.get("notas") or "").strip()
        if notas:
            p_nota = doc.add_paragraph()
            p_nota.paragraph_format.left_indent = Cm(0.5)
            p_nota.paragraph_format.space_before = Pt(2)
            p_nota.paragraph_format.space_after = Pt(6)
            r_n = p_nota.add_run("Nota del expositor: ")
            r_n.font.size = Pt(9)
            r_n.bold = True
            r_n.font.color.rgb = RGB_SLATE
            _add_text_runs(p_nota, notas, size=9, color=RGB_SLATE)


def _seccion_anexo_inputs(doc: Document, inp: dict[str, Any]) -> None:
    _heading(doc, None, "Anexo — Datos del Emprendedor y Supuestos", page_break=True)

    _add_h2(doc, "Proyecto")
    filas = [
        ["Nombre del proyecto", str(inp.get("nombre_proyecto", ""))],
        ["Sector", str(inp.get("sector", ""))],
        ["Ubicación", ", ".join(x for x in [str(inp.get("ciudad", "")).strip(), str(inp.get("pais", "")).strip()] if x)],
        ["Etapa", ETAPAS.get(str(inp.get("etapa", "")), str(inp.get("etapa", "")))],
        ["Modelo de negocio", MODELOS_NEGOCIO.get(str(inp.get("modelo_negocio", "")), str(inp.get("modelo_negocio", "")))],
        ["Clientes actuales", str(inp.get("clientes_actuales", 0))],
        ["Ingresos mensuales actuales", _moneda_fmt(float(inp.get("ingresos_mensuales_actuales") or 0), str(inp.get("moneda", "COP")))],
    ]
    _table_base(doc, ["Campo", "Valor"], filas, [8.0, 8.6], numeric_from=2, font_size=9)

    _add_h2(doc, "Fundadores")
    fundadores = inp.get("fundadores") or []
    if fundadores:
        filas_f = [
            [str(f.get("nombre", "")), str(f.get("rol", "")), str(f.get("experiencia", ""))]
            for f in fundadores
        ]
        _table_base(doc, ["Nombre", "Rol", "Experiencia"], filas_f, [5.0, 4.2, 7.4], numeric_from=3, font_size=8.5)
    else:
        _add_paragraph(doc, "No se registraron fundadores en el formulario.", size=9.5, color=RGB_SLATE)

    _add_h2(doc, "Supuestos financieros")
    moneda = str(inp.get("moneda", "COP"))
    supuestos = [
        ["Precio promedio", _moneda_fmt(float(inp.get("precio_promedio") or 0), moneda)],
        ["Costo unitario", _moneda_fmt(float(inp.get("costo_unitario") or 0), moneda)],
        ["Clientes iniciales", _numero(inp.get("clientes_iniciales", 0))],
        ["Crecimiento mensual", f"{_numero(inp.get('crecimiento_mensual', 0), 1)} %"],
        ["Churn mensual", f"{_numero(inp.get('churn_mensual', 0), 1)} %"],
        ["Gastos fijos mensuales", _moneda_fmt(float(inp.get("gastos_fijos_mensuales") or 0), moneda)],
        ["Inversión inicial", _moneda_fmt(float(inp.get("inversion_inicial") or 0), moneda)],
        ["Capital solicitado", _moneda_fmt(float(inp.get("capital_solicitado") or 0), moneda)],
        ["CAC", _moneda_fmt(float(inp.get("cac") or 0), moneda)],
        ["Tasa de descuento", f"{_numero(inp.get('tasa_descuento', 0), 1)} %"],
    ]
    _table_base(doc, ["Variable", "Valor"], supuestos, [8.0, 8.6], numeric_from=1, font_size=9)


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------
def build_docx(state: dict[str, Any]) -> tuple[Path, str]:
    """Genera el plan de negocio ejecutivo en `.docx` y devuelve (ruta, nombre)."""
    inp, res = datos_proyecto(state)
    editorial = res.get("editorial") or {}
    if not editorial.get("capitulos"):
        raise ValueError("El proyecto aún no tiene capítulos redactados (paso 4). Ejecuta la generación antes de exportar.")

    doc = Document()
    _configurar_pagina(doc)
    _configurar_estilos(doc)

    nombre_proyecto = str(inp.get("nombre_proyecto", "Proyecto"))
    _pie_de_pagina(doc, nombre_proyecto)

    _portada(doc, inp, res)
    _seccion_resumen_financiero(doc, inp, res, bool(editorial.get("modo_demo")))
    chart_paths = build_chart_images(res["finanzas"])
    try:
        for chart_path in chart_paths:
            doc.add_picture(str(chart_path), width=Cm(15))
    finally:
        cleanup_chart_images(chart_paths)
    _seccion_capitulos(doc, editorial)
    _seccion_fuentes_y_auditoria(doc, res, editorial)
    _seccion_pitch(doc, editorial)
    _seccion_anexo_inputs(doc, inp)

    # Propiedades del documento
    props = doc.core_properties
    props.title = str(editorial.get("titulo_plan") or f"Plan de Negocio — {nombre_proyecto}")
    props.subject = "Plan de Negocio y levantamiento de capital"
    props.author = "Progresio Engine"
    props.keywords = "plan de negocio, VAN, TIR, inversion, Progresio"
    props.comments = "Generado por Progresio Engine con motor financiero determinista en Python."

    ruta, nombre = output_path(state, "docx")
    doc.save(str(ruta))
    return ruta, nombre
