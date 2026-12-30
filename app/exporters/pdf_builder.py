"""Exportador del Plan de Negocio ejecutivo en PDF (reportlab platypus).

Replica la estructura del `.docx` (portada, resumen financiero, capítulos,
fuentes, auditoría, pitch deck y anexo) sin dependencias nativas pesadas.
Usa las fuentes Bitstream Vera incluidas en reportlab para soportar acentos
y signos tipográficos del español.
"""
from __future__ import annotations

import io
from functools import partial
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    HRFlowable,
    KeepTogether,
    PageTemplate,
    PageBreak,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
)

from app.exporters.common import (
    build_chart_images,
    cleanup_chart_images,
    datos_proyecto,
    fecha_larga,
    inline_tokens,
    output_path,
    parse_markdown,
)
from app.schemas.input_schema import ETAPAS, MODELOS_NEGOCIO

# ---------------------------------------------------------------------------
# Paleta
# ---------------------------------------------------------------------------
C_BRAND = colors.HexColor("#0F766E")
C_BRAND_DARK = colors.HexColor("#115E59")
C_ACCENT = colors.HexColor("#2563EB")
C_DARK = colors.HexColor("#0F172A")
C_SLATE = colors.HexColor("#475569")
C_SUBTLE = colors.HexColor("#E2E8F0")
C_ICE = colors.HexColor("#F8FAFC")
C_ROW = colors.HexColor("#F1F5F9")
C_MINT = colors.HexColor("#D1FAE5")
C_TEAL_BG = colors.HexColor("#F0FDFA")
C_AMBER_BG = colors.HexColor("#FEF3C7")
C_AMBER_TX = colors.HexColor("#92400E")
C_RED_BG = colors.HexColor("#FEE2E2")
C_RED_TX = colors.HexColor("#991B1B")
C_WHITE = colors.white

# ---------------------------------------------------------------------------
# Fuentes (Bitstream Vera, incluidas en reportlab)
# ---------------------------------------------------------------------------
FONT = "Vera"
FONT_B = "Vera-Bold"
FONT_I = "Vera-Italic"
FONT_BI = "Vera-BoldItalic"


def _registrar_fuentes() -> None:
    import reportlab

    fuentes_dir = Path(reportlab.__file__).resolve().parent / "fonts"
    pares = {
        FONT: "Vera.ttf",
        FONT_B: "VeraBd.ttf",
        FONT_I: "VeraIt.ttf",
        FONT_BI: "VeraBI.ttf",
    }
    for nombre, archivo in pares.items():
        if nombre in pdfmetrics.getRegisteredFontNames():
            continue
        ruta = fuentes_dir / archivo
        if ruta.exists():
            pdfmetrics.registerFont(TTFont(nombre, str(ruta)))


_registrar_fuentes()

# Mapa de caracteres que las fuentes podrían no incluir
_REEMPLAZOS = {
    "\u2212": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2018": "'",
    "\u2019": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2026": "...",
    "\u2022": "-",
    "\u2265": ">=",
    "\u2264": "<=",
    "\u2192": "->",
    "\u00d7": "x",
    "\u00b7": "·",
    "\u00a0": " ",
}

_GLIFOS_DISPONIBLES: set[str] | None = None


def _glifos_soportados() -> set[str]:
    global _GLIFOS_DISPONIBLES
    if _GLIFOS_DISPONIBLES is not None:
        return _GLIFOS_DISPONIBLES
    try:
        face = pdfmetrics.getFont(FONT).face
        cmap = getattr(face, "charToGlyph", {}) or {}
        _GLIFOS_DISPONIBLES = {chr(k) for k in cmap.keys()}
    except Exception:  # pragma: no cover
        _GLIFOS_DISPONIBLES = set()
    return _GLIFOS_DISPONIBLES


def safe(texto: Any) -> str:
    """Sanitiza texto para las fuentes del PDF y escapa XML de platypus."""
    cadena = str(texto if texto is not None else "")
    soportados = _glifos_soportados()
    salida: list[str] = []
    for ch in cadena:
        if ch in "\n\t":
            salida.append(ch)
        elif ch in _REEMPLAZOS and (not soportados or ch not in soportados):
            salida.append(_REEMPLAZOS[ch])
        elif soportados and ord(ch) > 127 and ch not in soportados:
            salida.append("?")
        else:
            salida.append(ch)
    return escape("".join(salida))


def inline(texto: str) -> str:
    """Convierte markdown inline (**negrita**, *cursiva*) a marcado de platypus."""
    partes: list[str] = []
    for fragmento, negrita, cursiva in inline_tokens(str(texto or "")):
        t = safe(fragmento)
        if negrita:
            t = f"<b>{t}</b>"
        elif cursiva:
            t = f"<i>{t}</i>"
        partes.append(t)
    return "".join(partes)


# ---------------------------------------------------------------------------
# Estilos
# ---------------------------------------------------------------------------
def _estilos() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "body": ParagraphStyle(
            "BodyVera", parent=base["BodyText"], fontName=FONT, fontSize=9.6, leading=14.2,
            textColor=C_DARK, alignment=TA_JUSTIFY, spaceAfter=6,
        ),
        "body_small": ParagraphStyle(
            "BodySmallVera", fontName=FONT, fontSize=8.4, leading=12.4, textColor=C_SLATE,
            alignment=TA_JUSTIFY, spaceAfter=4,
        ),
        "lead": ParagraphStyle(
            "LeadVera", fontName=FONT, fontSize=10, leading=15, textColor=C_SLATE, spaceAfter=10,
        ),
        "h1": ParagraphStyle(
            "H1Vera", fontName=FONT_B, fontSize=19, leading=24, textColor=C_DARK, spaceAfter=4, spaceBefore=2,
        ),
        "h1_num": ParagraphStyle(
            "H1NumVera", fontName=FONT_B, fontSize=19, leading=24, textColor=C_BRAND, spaceAfter=4,
        ),
        "h2": ParagraphStyle(
            "H2Vera", fontName=FONT_B, fontSize=12.5, leading=17, textColor=C_BRAND_DARK,
            spaceBefore=10, spaceAfter=4,
        ),
        "h3": ParagraphStyle(
            "H3Vera", fontName=FONT_B, fontSize=10.3, leading=14, textColor=C_DARK,
            spaceBefore=7, spaceAfter=2,
        ),
        "bullet": ParagraphStyle(
            "BulletVera", fontName=FONT, fontSize=9.4, leading=13.6, textColor=C_DARK,
            leftIndent=12, bulletIndent=2, spaceAfter=2.5,
        ),
        "cell": ParagraphStyle(
            "CellVera", fontName=FONT, fontSize=7.8, leading=10.4, textColor=C_DARK,
        ),
        "cell_right": ParagraphStyle(
            "CellRightVera", fontName=FONT, fontSize=7.8, leading=10.4, textColor=C_DARK, alignment=TA_RIGHT,
        ),
        "cell_head": ParagraphStyle(
            "CellHeadVera", fontName=FONT_B, fontSize=7.8, leading=10.4, textColor=C_WHITE, alignment=TA_LEFT,
        ),
        "cell_head_right": ParagraphStyle(
            "CellHeadRightVera", fontName=FONT_B, fontSize=7.8, leading=10.4, textColor=C_WHITE, alignment=TA_RIGHT,
        ),
        "kpi_label": ParagraphStyle(
            "KpiLabel", fontName=FONT_B, fontSize=6.6, leading=8.6, textColor=C_SLATE,
        ),
        "kpi_value": ParagraphStyle(
            "KpiValue", fontName=FONT_B, fontSize=11.5, leading=15, textColor=C_BRAND_DARK, spaceBefore=2,
        ),
        "kpi_note": ParagraphStyle(
            "KpiNote", fontName=FONT, fontSize=6.5, leading=8.6, textColor=C_SLATE, spaceBefore=2,
        ),
        "callout": ParagraphStyle(
            "CalloutVera", fontName=FONT, fontSize=8.6, leading=12.6, textColor=C_DARK,
        ),
        "cover_title": ParagraphStyle(
            "CoverTitle", fontName=FONT_B, fontSize=34, leading=40, textColor=C_DARK, spaceAfter=6,
        ),
        "cover_project": ParagraphStyle(
            "CoverProject", fontName=FONT_B, fontSize=21, leading=27, textColor=C_BRAND_DARK, spaceAfter=10,
        ),
        "cover_claim": ParagraphStyle(
            "CoverClaim", fontName=FONT_I, fontSize=11, leading=16, textColor=C_SLATE, spaceAfter=14,
        ),
        "slide_title": ParagraphStyle(
            "SlideTitle", fontName=FONT_B, fontSize=12, leading=16, textColor=C_DARK, spaceAfter=2,
        ),
    }


# ---------------------------------------------------------------------------
# Canvas con pie de página "Página X de Y"
# ---------------------------------------------------------------------------
class NumberedCanvas(pdfcanvas.Canvas):
    def __init__(self, *args: Any, footer_left: str = "", **kwargs: Any) -> None:
        self._footer_left = footer_left
        self._saved_page_states: list[dict[str, Any]] = []
        super().__init__(*args, **kwargs)

    def showPage(self) -> None:  # noqa: N802
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int) -> None:
        if self._pageNumber <= 1:
            return
        ancho, _ = A4
        y = 1.15 * cm
        self.saveState()
        self.setStrokeColor(C_SUBTLE)
        self.setLineWidth(0.6)
        self.line(2.0 * cm, y + 0.32 * cm, ancho - 2.0 * cm, y + 0.32 * cm)
        self.setFont(FONT, 7.2)
        self.setFillColor(C_SLATE)
        self.drawString(2.0 * cm, y, self._footer_left[:110])
        self.drawRightString(ancho - 2.0 * cm, y, f"Página {self._pageNumber} de {total}")
        self.restoreState()


# ---------------------------------------------------------------------------
# Helpers de tablas y bloques
# ---------------------------------------------------------------------------
def _tabla_datos(
    headers: list[str],
    rows: list[list[str]],
    col_widths: list[float],
    estilos: dict[str, ParagraphStyle],
    *,
    numeric_from: int = 1,
    font_size: float | None = None,
    align_first: int = TA_LEFT,
) -> Table:
    head_style = estilos["cell_head"]
    head_right = estilos["cell_head_right"]
    cell_style = estilos["cell"]
    cell_right = estilos["cell_right"]
    if font_size:
        head_style = ParagraphStyle("h_tmp", parent=head_style, fontSize=font_size, leading=font_size + 2.4)
        head_right = ParagraphStyle("hr_tmp", parent=head_right, fontSize=font_size, leading=font_size + 2.4)
        cell_style = ParagraphStyle("c_tmp", parent=cell_style, fontSize=font_size, leading=font_size + 2.6)
        cell_right = ParagraphStyle("cr_tmp", parent=cell_right, fontSize=font_size, leading=font_size + 2.6)

    data: list[list[Any]] = []
    data.append([
        Paragraph(safe(h), head_style if i < numeric_from else head_right) for i, h in enumerate(headers)
    ])
    for row in rows:
        data.append([
            Paragraph(inline(str(v)), cell_style if i < numeric_from else cell_right) for i, v in enumerate(row)
        ])

    table = Table(data, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), C_BRAND),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 5.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5.5),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, C_SUBTLE),
        ("LINEAFTER", (0, 0), (-2, -1), 0.4, C_SUBTLE),
    ]
    for r in range(1, len(data)):
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), C_ICE))
    table.setStyle(TableStyle(style))
    return table


def _callout(texto: str, estilos: dict[str, ParagraphStyle], *, bg: Any = C_MINT, fg: Any = C_BRAND_DARK, prefijo: str = "") -> Table:
    contenido = ""
    if prefijo:
        contenido += f"<b>{safe(prefijo)}</b> "
    contenido += inline(texto)
    p = Paragraph(contenido, ParagraphStyle("callout_tmp", parent=estilos["callout"], textColor=fg))
    t = Table([[p]], colWidths=[17.0 * cm])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), bg),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 6.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
                ("LINEBEFORE", (0, 0), (0, -1), 2.5, fg),
            ]
        )
    )
    return t


def _heading_seccion(numero: str | None, titulo: str, estilos: dict[str, ParagraphStyle]) -> list[Any]:
    if numero:
        p = Paragraph(f'<font color="#0F766E">{safe(numero)}</font>&nbsp;&nbsp;{safe(titulo)}', estilos["h1"])
    else:
        p = Paragraph(safe(titulo), estilos["h1"])
    return [p, HRFlowable(width="100%", thickness=1.4, color=C_BRAND, spaceBefore=2, spaceAfter=10)]


def _moneda_fmt(v: float, moneda: str) -> str:
    def num(x: float) -> str:
        t = f"{abs(x):,.0f}"
        return t.replace(",", "X").replace(".", ",").replace("X", ".")

    prefijo = "US$" if moneda == "USD" else "$"
    signo = "-" if v < 0 else ""
    return f"{signo}{prefijo}{num(v)}"


def _numero(v: float | int | None, decimales: int = 0) -> str:
    try:
        t = f"{float(v or 0):,.{decimales}f}"
    except (TypeError, ValueError):
        return str(v)
    return t.replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------------------
# Secciones
# ---------------------------------------------------------------------------
def _portada(inp: dict[str, Any], res: dict[str, Any], estilos: dict[str, ParagraphStyle]) -> list[Any]:
    fin = res.get("finanzas") or {}
    fmt = fin.get("formato") or {}
    historia: list[Any] = [Spacer(1, 3.2 * cm)]

    marca = Paragraph(
        f'<font name="{FONT_B}" size="9.5" color="#0F766E">P R O G R E S I O &nbsp; E N G I N E</font>',
        estilos["body"],
    )
    historia.append(marca)
    historia.append(Spacer(1, 10))
    historia.append(Paragraph("Plan de Negocio", estilos["cover_title"]))
    historia.append(Paragraph(safe(inp.get("nombre_proyecto", "")), estilos["cover_project"]))
    claim = str(inp.get("propuesta_valor", "")).strip()
    if claim:
        historia.append(Paragraph(safe(claim[:260]), estilos["cover_claim"]))
    historia.append(HRFlowable(width="100%", thickness=2, color=C_BRAND, spaceBefore=0, spaceAfter=16))

    ubicacion = ", ".join(x for x in [str(inp.get("ciudad", "")).strip(), str(inp.get("pais", "")).strip()] if x)
    meta = [
        ("Sector", str(inp.get("sector", ""))),
        ("Ubicación", ubicacion),
        ("Etapa", ETAPAS.get(str(inp.get("etapa", "")), str(inp.get("etapa", "")))),
        ("Modelo de negocio", MODELOS_NEGOCIO.get(str(inp.get("modelo_negocio", "")), str(inp.get("modelo_negocio", "")))),
        ("Capital solicitado", str(fmt.get("capital_solicitado", "N/D"))),
        ("Fecha", fecha_larga()),
    ]
    filas_meta = [
        [Paragraph(safe(k.upper()), estilos["kpi_label"]), Paragraph(safe(v), estilos["body"])] for k, v in meta
    ]
    t_meta = Table(filas_meta, colWidths=[4.2 * cm, 12.8 * cm])
    t_meta.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (0, -1), 0),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, C_SUBTLE),
            ]
        )
    )
    historia.append(t_meta)
    historia.append(Spacer(1, 1.4 * cm))

    kpis = [
        ("VAN", fmt.get("van", "N/D")),
        ("TIR", fmt.get("tir", "N/D")),
        ("PAYBACK", fmt.get("payback", "N/D")),
        ("PUNTO DE EQUILIBRIO", fmt.get("punto_equilibrio_clientes", "N/D")),
    ]
    celdas = [
        [
            [
                Paragraph(safe(label), estilos["kpi_label"]),
                Paragraph(safe(valor), ParagraphStyle("kv_cover", parent=estilos["kpi_value"], textColor=C_DARK)),
            ]
            for label, valor in kpis
        ]
    ]
    t_kpi = Table(celdas, colWidths=[17.0 * cm / 4] * 4)
    t_kpi.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), C_TEAL_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#99F6E4")),
                ("INNERGRID", (0, 0), (-1, -1), 0.6, C_WHITE),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    historia.append(t_kpi)
    historia.append(Spacer(1, 16))
    historia.append(
        Paragraph(
            "Documento generado por Progresio Engine. Cifras financieras calculadas de forma determinista en Python "
            "a partir de los supuestos del emprendedor. Las proyecciones son estimaciones y no garantizan resultados futuros.",
            estilos["body_small"],
        )
    )
    historia.append(PageBreak())
    return historia


def _resumen_financiero(inp: dict[str, Any], res: dict[str, Any], estilos: dict[str, ParagraphStyle]) -> list[Any]:
    fin = res["finanzas"]
    fmt = fin.get("formato") or {}
    ind = fin.get("indicadores") or {}
    proyeccion = fin.get("proyeccion") or []
    moneda = fin.get("moneda", "COP")
    h: list[Any] = []
    h.extend(_heading_seccion(None, "Resumen Financiero", estilos))
    h.append(
        Paragraph(
            f"Indicadores calculados por el motor determinista de Progresio con tasa de descuento de "
            f"{safe(fmt.get('tasa_descuento', 'N/D'))}, impuesto de renta del 35 % y horizonte de 5 años. Moneda: {safe(moneda)}.",
            estilos["lead"],
        )
    )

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
        celdas = [
            [
                [
                    Paragraph(safe(label.upper()), estilos["kpi_label"]),
                    Paragraph(safe(valor), estilos["kpi_value"]),
                    Paragraph(safe(pie), estilos["kpi_note"]),
                ]
                for label, valor, pie in grupo
            ]
        ]
        t = Table(celdas, colWidths=[17.0 * cm / 4] * 4)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), C_WHITE),
                    ("BOX", (0, 0), (-1, -1), 0.5, C_SUBTLE),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, C_SUBTLE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        h.append(t)
        h.append(Spacer(1, 5))

    # --- P&G -------------------------------------------------------------
    if proyeccion:
        h.append(Spacer(1, 6))
        h.append(Paragraph("Estado de Resultados Proyectado (P&amp;G)", estilos["h2"]))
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
        n = len(proyeccion)
        widths = [4.6 * cm] + [(17.0 - 4.6) * cm / n] * n
        h.append(_tabla_datos(headers, rows, widths, estilos, font_size=7.4))

    # --- Unit economics -----------------------------------------------------
    h.append(Spacer(1, 8))
    h.append(Paragraph("Unit Economics y Punto de Equilibrio", estilos["h2"]))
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
    h.append(_tabla_datos(["Métrica", "Valor"], ue_rows, [9.4 * cm, 7.6 * cm], estilos, numeric_from=1))

    # --- Uso de fondos --------------------------------------------------------
    uso = fin.get("uso_fondos") or []
    if uso:
        h.append(Spacer(1, 8))
        h.append(Paragraph(f"Uso de Fondos — {safe(fmt.get('capital_solicitado', 'N/D'))}", estilos["h2"]))
        uso_rows = [
            [str(u.get("categoria", "")), f"{float(u.get('porcentaje', 0) or 0):.0f} %", _moneda_fmt(float(u.get("monto", 0) or 0), moneda)]
            for u in uso
        ]
        uso_rows.append(["Total", "100 %", _moneda_fmt(float(ind.get("capital_solicitado", 0) or 0), moneda)])
        h.append(_tabla_datos(["Categoría", "Porcentaje", "Monto"], uso_rows, [8.6 * cm, 3.4 * cm, 5.0 * cm], estilos, numeric_from=1))

    # --- Advertencias ---------------------------------------------------------
    advertencias = fin.get("advertencias") or []
    if advertencias:
        h.append(Spacer(1, 8))
        h.append(Paragraph("Advertencias del modelo financiero", estilos["h2"]))
        for adv in advertencias:
            h.append(_callout(str(adv), estilos, bg=C_AMBER_BG, fg=C_AMBER_TX, prefijo="Atención:"))
            h.append(Spacer(1, 4))

    notas = fin.get("notas_metodologicas") or []
    if notas:
        h.append(Spacer(1, 4))
        h.append(Paragraph("Notas metodológicas", estilos["h3"]))
        for nota in notas:
            h.append(Paragraph(inline(str(nota)), estilos["bullet"], bulletText="•"))
    h.append(PageBreak())
    return h


def _markdown_flow(texto: str, estilos: dict[str, ParagraphStyle]) -> list[Any]:
    flujo: list[Any] = []
    for tipo, contenido in parse_markdown(texto):
        if tipo == "h2":
            flujo.append(Paragraph(inline(contenido), estilos["h2"]))
        elif tipo == "h3":
            flujo.append(Paragraph(inline(contenido), estilos["h3"]))
        elif tipo == "bullet":
            flujo.append(Paragraph(inline(contenido), estilos["bullet"], bulletText="•"))
        elif tipo == "numbered":
            flujo.append(Paragraph(inline(contenido), estilos["bullet"], bulletText="–"))
        else:
            flujo.append(Paragraph(inline(contenido), estilos["body"]))
    return flujo


def _capitulos(editorial: dict[str, Any], estilos: dict[str, ParagraphStyle]) -> list[Any]:
    h: list[Any] = []
    capitulos = sorted(editorial.get("capitulos") or [], key=lambda c: c.get("orden", 0))
    for i, cap in enumerate(capitulos, start=1):
        if i > 1:
            h.append(PageBreak())
        h.extend(_heading_seccion(f"{i:02d}", str(cap.get("titulo", "")), estilos))
        h.extend(_markdown_flow(str(cap.get("contenido", "")), estilos))
    return h


def _fuentes_y_auditoria(res: dict[str, Any], editorial: dict[str, Any], estilos: dict[str, ParagraphStyle]) -> list[Any]:
    mercado = res.get("mercado") or {}
    fuentes = mercado.get("fuentes") or []
    auditoria = editorial.get("auditoria") or {}
    h: list[Any] = []

    if fuentes or mercado.get("advertencia"):
        h.append(PageBreak())
        h.extend(_heading_seccion(None, "Fuentes y Notas de Investigación", estilos))
        if mercado.get("resumen_ejecutivo"):
            h.append(Paragraph(inline(str(mercado["resumen_ejecutivo"])), estilos["body"]))
        if fuentes:
            h.append(Paragraph("Fuentes consultadas", estilos["h2"]))
            for i, f in enumerate(fuentes, start=1):
                titulo = str(f.get("titulo") or f.get("url") or "Fuente")
                url = str(f.get("url") or "")
                extra = f' <link href="{safe(url)}" color="#2563EB"><u>{safe(url)}</u></link>' if url else ""
                p = Paragraph(
                    f"[{i}] {inline(titulo)}.{extra}",
                    ParagraphStyle("fuente", parent=estilos["bullet"], leftIndent=18, firstLineIndent=-14, spaceAfter=3.5),
                )
                h.append(p)
        else:
            h.append(Spacer(1, 2))
            h.append(
                _callout(
                    "Esta sección se generó sin búsqueda web en tiempo real. No contiene fuentes verificadas; "
                    "debe completarse con investigación primaria antes de presentar el plan a inversionistas.",
                    estilos,
                    bg=C_AMBER_BG,
                    fg=C_AMBER_TX,
                    prefijo="Modo demostración:",
                )
            )
        supuestos = mercado.get("supuestos") or []
        if supuestos:
            h.append(Spacer(1, 6))
            h.append(Paragraph("Supuestos y vacíos de información", estilos["h2"]))
            for s in supuestos:
                h.append(Paragraph(inline(str(s)), estilos["bullet"], bulletText="•"))

    if auditoria:
        if fuentes or mercado.get("advertencia"):
            h.append(Spacer(1, 12))
        else:
            h.append(PageBreak())
        h.extend(_heading_seccion(None, "Auditoría de Coherencia Financiera", estilos))
        consistente = bool(auditoria.get("consistente", True))
        if consistente:
            h.append(_callout(str(auditoria.get("resumen", "")), estilos, bg=C_MINT, fg=C_BRAND_DARK, prefijo="Resultado:"))
        else:
            h.append(_callout(str(auditoria.get("resumen", "")), estilos, bg=C_RED_BG, fg=C_RED_TX, prefijo="Revisar:"))
        discrepancias = auditoria.get("discrepancias") or []
        if discrepancias:
            h.append(Paragraph("Posibles discrepancias detectadas", estilos["h2"]))
            for d in discrepancias:
                h.append(Paragraph(inline(str(d)), ParagraphStyle("disc", parent=estilos["bullet"], textColor=C_RED_TX), bulletText="•"))
        notas = auditoria.get("notas") or []
        if notas:
            h.append(Paragraph("Notas de auditoría", estilos["h2"]))
            for n in notas:
                h.append(Paragraph(inline(str(n)), estilos["bullet"], bulletText="•"))
    return h


def _pitch_deck(editorial: dict[str, Any], estilos: dict[str, ParagraphStyle]) -> list[Any]:
    slides = sorted(editorial.get("pitch_deck") or [], key=lambda s: s.get("numero", 0))
    if not slides:
        return []
    h: list[Any] = [PageBreak()]
    h.extend(_heading_seccion(None, "Guion del Pitch Deck", estilos))
    h.append(
        Paragraph(
            "Guion estructurado para la presentación ante inversionistas. Cada diapositiva incluye los puntos clave "
            "a proyectar y una nota para el expositor.",
            estilos["lead"],
        )
    )
    for slide in slides:
        bloque: list[Any] = []
        num = slide.get("numero", 0)
        bloque.append(
            Paragraph(
                f'<font name="{FONT_B}" size="8" color="#0F766E">DIAPOSITIVA {safe(num)}</font>&nbsp;&nbsp;'
                f'{safe(slide.get("titulo", ""))}',
                estilos["slide_title"],
            )
        )
        for punto in slide.get("puntos") or []:
            bloque.append(Paragraph(inline(str(punto)), estilos["bullet"], bulletText="•"))
        notas = str(slide.get("notas") or "").strip()
        if notas:
            bloque.append(Spacer(1, 2))
            bloque.append(
                Paragraph(
                    f"<b>Nota del expositor:</b> {inline(notas)}",
                    ParagraphStyle("slide_nota", parent=estilos["body_small"], textColor=C_SLATE, leftIndent=12),
                )
            )
        bloque.append(Spacer(1, 9))
        h.append(KeepTogether(bloque))
    return h


def _anexo(inp: dict[str, Any], estilos: dict[str, ParagraphStyle]) -> list[Any]:
    h: list[Any] = [PageBreak()]
    h.extend(_heading_seccion(None, "Anexo — Datos del Emprendedor y Supuestos", estilos))
    h.append(Paragraph("Proyecto", estilos["h2"]))
    filas = [
        ["Nombre del proyecto", str(inp.get("nombre_proyecto", ""))],
        ["Sector", str(inp.get("sector", ""))],
        ["Ubicación", ", ".join(x for x in [str(inp.get("ciudad", "")).strip(), str(inp.get("pais", "")).strip()] if x)],
        ["Etapa", ETAPAS.get(str(inp.get("etapa", "")), str(inp.get("etapa", "")))],
        ["Modelo de negocio", MODELOS_NEGOCIO.get(str(inp.get("modelo_negocio", "")), str(inp.get("modelo_negocio", "")))],
        ["Clientes actuales", str(inp.get("clientes_actuales", 0))],
        ["Ingresos mensuales actuales", _moneda_fmt(float(inp.get("ingresos_mensuales_actuales") or 0), str(inp.get("moneda", "COP")))],
    ]
    h.append(_tabla_datos(["Campo", "Valor"], filas, [8.6 * cm, 8.4 * cm], estilos, numeric_from=2, font_size=8.2))

    h.append(Paragraph("Fundadores", estilos["h2"]))
    fundadores = inp.get("fundadores") or []
    if fundadores:
        filas_f = [[str(f.get("nombre", "")), str(f.get("rol", "")), str(f.get("experiencia", ""))] for f in fundadores]
        h.append(_tabla_datos(["Nombre", "Rol", "Experiencia"], filas_f, [4.6 * cm, 4.2 * cm, 8.2 * cm], estilos, numeric_from=3, font_size=7.8))
    else:
        h.append(Paragraph("No se registraron fundadores en el formulario.", estilos["body_small"]))

    h.append(Paragraph("Supuestos financieros", estilos["h2"]))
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
    h.append(_tabla_datos(["Variable", "Valor"], supuestos, [8.6 * cm, 8.4 * cm], estilos, numeric_from=1, font_size=8.2))
    return h


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------
def build_pdf(state: dict[str, Any]) -> tuple[Path, str]:
    """Genera el plan de negocio ejecutivo en `.pdf` y devuelve (ruta, nombre)."""
    inp, res = datos_proyecto(state)
    editorial = res.get("editorial") or {}
    if not editorial.get("capitulos"):
        raise ValueError("El proyecto aún no tiene capítulos redactados (paso 4). Ejecuta la generación antes de exportar.")

    estilos = _estilos()
    nombre_proyecto = str(inp.get("nombre_proyecto", "Proyecto"))
    footer_left = f"Progresio Engine  ·  Plan de Negocio — {nombre_proyecto}  ·  Confidencial"

    ruta, nombre = output_path(state, "pdf")

    marco = Frame(2.0 * cm, 1.9 * cm, A4[0] - 4.0 * cm, A4[1] - 3.8 * cm, id="normal", showBoundary=0)
    doc = BaseDocTemplate(
        str(ruta),
        pagesize=A4,
        leftMargin=2.0 * cm,
        rightMargin=2.0 * cm,
        topMargin=1.9 * cm,
        bottomMargin=1.9 * cm,
        title=str(editorial.get("titulo_plan") or f"Plan de Negocio — {nombre_proyecto}"),
        author="Progresio Engine",
        subject="Plan de Negocio y levantamiento de capital",
        creator="Progresio Engine",
        keywords="plan de negocio, VAN, TIR, inversión, Progresio",
    )
    doc.addPageTemplates([PageTemplate(id="principal", frames=[marco])])

    historia: list[Any] = []
    historia.extend(_portada(inp, res, estilos))
    historia.extend(_resumen_financiero(inp, res, estilos))
    chart_paths = build_chart_images(res["finanzas"])
    for chart_path in chart_paths:
        historia.append(Image(str(chart_path), width=16 * cm, height=6 * cm))
        historia.append(Spacer(1, 8))
    historia.extend(_capitulos(editorial, estilos))
    historia.extend(_fuentes_y_auditoria(res, editorial, estilos))
    historia.extend(_pitch_deck(editorial, estilos))
    historia.extend(_anexo(inp, estilos))

    maker = partial(NumberedCanvas, footer_left=footer_left)
    try:
        doc.build(historia, canvasmaker=maker)
    finally:
        cleanup_chart_images(chart_paths)
    return ruta, nombre
