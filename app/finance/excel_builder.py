"""Exportador del libro financiero `.xlsx` (openpyxl) al directorio temporal."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, LineChart, PieChart, Reference

from app.exporters.common import datos_proyecto, fecha_larga, output_path

# Paleta de marca
BRAND = "0F766E"
BRAND_DARK = "115E59"
ACCENT = "2563EB"
DARK = "0F172A"
SLATE = "475569"
ICE = "F8FAFC"
SOFT = "E2E8F0"
SUCCESS_BG = "DCFCE7"
WARN_BG = "FEF3C7"
ERROR_BG = "FEE2E2"

_THIN = Side(style="thin", color="CBD5E1")
BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
TITLE_FONT = Font(name="Calibri", size=16, bold=True, color=DARK)
SUBTITLE_FONT = Font(name="Calibri", size=11, color=SLATE)
SECTION_FONT = Font(name="Calibri", size=12, bold=True, color=BRAND)
HEADER_FONT = Font(name="Calibri", size=10.5, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor=BRAND)
LABEL_FONT = Font(name="Calibri", size=10.5, color=DARK)
BOLD_FONT = Font(name="Calibri", size=10.5, bold=True, color=DARK)
TOTAL_FILL = PatternFill("solid", fgColor="D1FAE5")
ZEBRA_FILL = PatternFill("solid", fgColor=ICE)


def _money_format(moneda: str) -> str:
    return '"US$"#,##0' if moneda == "USD" else '"$"#,##0'


def _pct_format() -> str:
    return "0.0%"


def _style_header_row(ws, fila: int, columnas: int, start_col: int = 1) -> None:
    for col in range(start_col, start_col + columnas):
        celda = ws.cell(row=fila, column=col)
        celda.font = HEADER_FONT
        celda.fill = HEADER_FILL
        celda.alignment = Alignment(horizontal="center" if col > start_col else "left", vertical="center")
        celda.border = BORDER
    ws.row_dimensions[fila].height = 22


def _titulo_hoja(ws, titulo: str, subtitulo: str, ancho_cols: int = 6) -> int:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ancho_cols)
    ws.cell(row=1, column=1, value=titulo).font = TITLE_FONT
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ancho_cols)
    ws.cell(row=2, column=1, value=subtitulo).font = SUBTITLE_FONT
    ws.row_dimensions[1].height = 24
    return 4


def _set_widths(ws, anchos: list[int]) -> None:
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho


def _ajustar_impresion(ws) -> None:
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0


# ---------------------------------------------------------------------------
# Hojas
# ---------------------------------------------------------------------------
def _hoja_portada(wb: Workbook, inp: dict[str, Any], res: dict[str, Any]) -> None:
    ws = wb.active
    ws.title = "Portada"
    ws.sheet_properties.tabColor = BRAND
    _set_widths(ws, [28, 26, 22, 22, 20, 16])
    _ajustar_impresion(ws)

    ws.merge_cells("A1:F2")
    ws["A1"] = "PROGRESIO ENGINE"
    ws["A1"].font = Font(name="Calibri", size=12, bold=True, color=BRAND)
    ws["A1"].alignment = Alignment(vertical="bottom")

    ws.merge_cells("A4:F5")
    ws["A4"] = "Plan de Negocio y Libro Financiero"
    ws["A4"].font = Font(name="Calibri", size=24, bold=True, color=DARK)
    ws["A4"].alignment = Alignment(vertical="center")

    ws.merge_cells("A6:F6")
    ws["A6"] = str(inp.get("nombre_proyecto", ""))
    ws["A6"].font = Font(name="Calibri", size=16, bold=True, color=BRAND_DARK)

    ws.merge_cells("A7:F7")
    ws["A7"] = " · ".join(
        p
        for p in [
            str(inp.get("sector", "")),
            ", ".join(x for x in [str(inp.get("ciudad", "")).strip(), str(inp.get("pais", "")).strip()] if x),
            f"Moneda: {inp.get('moneda', 'COP')}",
            fecha_larga(),
        ]
        if p
    )
    ws["A7"].font = SUBTITLE_FONT

    fin = res.get("finanzas") or {}
    fmt = fin.get("formato") or {}
    fila = 9
    ws.cell(row=fila, column=1, value="Indicadores clave").font = SECTION_FONT
    fila += 1
    kpis = [
        ("VAN", fmt.get("van", "N/D")),
        ("TIR", fmt.get("tir", "N/D")),
        ("Payback", fmt.get("payback", "N/D")),
        ("Punto de equilibrio", fmt.get("punto_equilibrio_clientes", "N/D")),
        ("Capital solicitado", fmt.get("capital_solicitado", "N/D")),
        ("LTV / CAC", fmt.get("ltv_cac", "N/D")),
    ]
    for etiqueta, valor in kpis:
        c1 = ws.cell(row=fila, column=1, value=etiqueta)
        c1.font = BOLD_FONT
        c1.fill = ZEBRA_FILL
        c1.border = BORDER
        ws.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=3)
        c2 = ws.cell(row=fila, column=2, value=valor)
        c2.font = LABEL_FONT
        c2.border = BORDER
        c2.alignment = Alignment(horizontal="left")
        fila += 1

    fila += 1
    ws.cell(row=fila, column=1, value="Contenido del libro").font = SECTION_FONT
    fila += 1
    hojas = [
        ("Supuestos", "Variables de entrada y parámetros del modelo."),
        ("P&G Proyectado", "Estado de resultados proyectado a 5 años."),
        ("Flujo de Caja", "Flujo de caja libre, valor terminal, VAN, TIR y payback."),
        ("Unit Economics", "LTV, CAC, punto de equilibrio y métricas unitarias."),
        ("Uso de Fondos", "Distribución del capital solicitado por categoría."),
    ]
    for nombre, desc in hojas:
        ws.cell(row=fila, column=1, value=nombre).font = BOLD_FONT
        ws.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=6)
        ws.cell(row=fila, column=2, value=desc).font = LABEL_FONT
        fila += 1

    fila += 2
    ws.merge_cells(start_row=fila, start_column=1, end_row=fila + 1, end_column=6)
    nota = ws.cell(
        row=fila,
        column=1,
        value=(
            "Cifras calculadas de forma determinista en Python (pandas / numpy-financial) a partir de los supuestos "
            "del emprendedor. Las proyecciones son estimaciones y no garantizan resultados futuros."
        ),
    )
    nota.font = Font(name="Calibri", size=9, italic=True, color=SLATE)
    nota.alignment = Alignment(wrap_text=True, vertical="top")


def _hoja_supuestos(wb: Workbook, inp: dict[str, Any], fin: dict[str, Any]) -> None:
    ws = wb.create_sheet("Supuestos")
    ws.sheet_properties.tabColor = "64748B"
    _set_widths(ws, [42, 22, 60])
    _ajustar_impresion(ws)
    moneda = fin.get("moneda", "COP")
    money = _money_format(moneda)
    sup = fin.get("supuestos") or {}

    fila = _titulo_hoja(ws, "Supuestos del modelo", "Parámetros de entrada validados que alimentan el motor financiero.", 3)

    ws.cell(row=fila, column=1, value="Variable")
    ws.cell(row=fila, column=2, value="Valor")
    ws.cell(row=fila, column=3, value="Nota")
    _style_header_row(ws, fila, 3)
    fila += 1

    def add(label: str, value: Any, num_format: str | None = None, nota: str = "", bold: bool = False, fill: PatternFill | None = None) -> None:
        nonlocal fila
        c1 = ws.cell(row=fila, column=1, value=label)
        c2 = ws.cell(row=fila, column=2, value=value)
        c3 = ws.cell(row=fila, column=3, value=nota)
        for c in (c1, c2, c3):
            c.border = BORDER
            c.font = BOLD_FONT if bold else LABEL_FONT
            if fill:
                c.fill = fill
        c1.alignment = Alignment(vertical="center")
        c2.alignment = Alignment(horizontal="right", vertical="center")
        c3.alignment = Alignment(wrap_text=True, vertical="center")
        c3.font = Font(name="Calibri", size=9.5, color=SLATE)
        if num_format:
            c2.number_format = num_format
        fila += 1

    add("Moneda", moneda, nota="Todas las cifras monetarias se expresan en esta moneda.")
    add("Precio promedio por cliente / mes", sup.get("precio_promedio", 0), money, "Ingreso promedio por cliente o transacción.")
    add("Costo variable unitario", sup.get("costo_unitario", 0), money, "Costo de servir a un cliente o realizar una venta.")
    add("Margen de contribución unitario", sup.get("margen_contribucion_unitario", 0), money, "Precio promedio − costo variable unitario.")
    add("Margen de contribución (%)", (sup.get("margen_contribucion_pct", 0) or 0) / 100.0, _pct_format(), "Margen de contribución unitario / precio promedio.")
    add("Clientes iniciales", sup.get("clientes_iniciales", 0), "#,##0", "Clientes activos en el mes 1 de la proyección.")
    add("Crecimiento mensual de clientes", (sup.get("crecimiento_mensual_pct", 0) or 0) / 100.0, _pct_format(), "Crecimiento bruto mensual.")
    add("Churn mensual", (sup.get("churn_mensual_pct", 0) or 0) / 100.0, _pct_format(), "Cancelación mensual de clientes.")
    add("Crecimiento neto mensual", (sup.get("crecimiento_neto_mensual_pct", 0) or 0) / 100.0, "0.00%", "Crecimiento mensual − churn mensual (compuesto).")
    add("Gastos fijos mensuales (año 1)", sup.get("gastos_fijos_mensuales", 0), money, "Nómina administrativa, renta, herramientas, etc.")
    add("Crecimiento anual de gastos fijos", (sup.get("crecimiento_gastos_anual_pct", 5) or 0) / 100.0, _pct_format(), "Supuesto del modelo.")
    add("Inversión inicial (año 0)", sup.get("inversion_inicial", 0), money, "CAPEX y puesta en marcha.")
    add("Capital solicitado", sup.get("capital_solicitado", 0), money, "Monto de la ronda o financiamiento.")
    add("CAC (costo de adquisición de cliente)", sup.get("cac", 0), money, "Inversión comercial por cliente nuevo.")
    add("Tasa de descuento anual", (sup.get("tasa_descuento_pct", 0) or 0) / 100.0, _pct_format(), "Rentabilidad mínima exigida para el VAN.")
    add("Impuesto de renta", (sup.get("impuesto_pct", 35) or 0) / 100.0, _pct_format(), "Con compensación de pérdidas fiscales.")
    add("Crecimiento terminal", (sup.get("crecimiento_terminal_pct", 2) or 0) / 100.0, _pct_format(), "Perpetuidad para el valor terminal.")
    add("Horizonte de proyección (años)", sup.get("horizonte_anios", 5), "0", "Años proyectados explícitamente.", bold=True, fill=ZEBRA_FILL)

    fila += 1
    ws.cell(row=fila, column=1, value="Proyecto").font = SECTION_FONT
    fila += 1
    proyecto = [
        ("Nombre", inp.get("nombre_proyecto", "")),
        ("Sector", inp.get("sector", "")),
        ("Ubicación", ", ".join(x for x in [str(inp.get("ciudad", "")).strip(), str(inp.get("pais", "")).strip()] if x)),
        ("Etapa", str(inp.get("etapa", "")).replace("_", " ").capitalize()),
        ("Modelo de negocio", str(inp.get("modelo_negocio", "")).replace("_", " ").capitalize()),
    ]
    for label, valor in proyecto:
        add(label, valor, nota="")


def _hoja_pyg(wb: Workbook, fin: dict[str, Any]) -> None:
    ws = wb.create_sheet("P&G Proyectado")
    ws.sheet_properties.tabColor = BRAND
    proyeccion = fin.get("proyeccion") or []
    moneda = fin.get("moneda", "COP")
    money = _money_format(moneda)
    n = len(proyeccion)
    _set_widths(ws, [40] + [18] * max(n, 1))
    _ajustar_impresion(ws)

    fila = _titulo_hoja(ws, "Estado de Resultados Proyectado (P&G)", "Cifras anuales consolidadas a partir de la simulación mensual de clientes.", n + 1)
    ws.cell(row=fila, column=1, value="Concepto")
    for j, anio in enumerate(proyeccion, start=2):
        ws.cell(row=fila, column=j, value=anio.get("etiqueta", f"Año {anio.get('anio', j - 1)}"))
    _style_header_row(ws, fila, n + 1)
    ws.freeze_panes = ws.cell(row=fila + 1, column=2)
    fila += 1

    def fila_dato(label: str, key: str, fmt: str | None, bold: bool = False, es_pct: bool = False, fill: PatternFill | None = None) -> None:
        nonlocal fila
        c = ws.cell(row=fila, column=1, value=label)
        c.font = BOLD_FONT if bold else LABEL_FONT
        c.border = BORDER
        if fill:
            c.fill = fill
        for j, anio in enumerate(proyeccion, start=2):
            valor = anio.get(key, 0) or 0
            if es_pct:
                valor = valor / 100.0
            celda = ws.cell(row=fila, column=j, value=valor)
            celda.font = BOLD_FONT if bold else LABEL_FONT
            celda.border = BORDER
            celda.alignment = Alignment(horizontal="right")
            if fill:
                celda.fill = fill
            if fmt:
                celda.number_format = fmt
        fila += 1

    fila_dato("Clientes promedio en el año", "clientes_promedio", "#,##0.0")
    fila_dato("Clientes al cierre del año", "clientes_fin", "#,##0")
    fila_dato("Ingresos", "ingresos", money, bold=True)
    fila_dato("Costo de ventas", "costo_ventas", money)
    fila_dato("Utilidad bruta", "utilidad_bruta", money, bold=True, fill=ZEBRA_FILL)
    fila_dato("Gastos fijos", "gastos_fijos", money)
    fila_dato("EBIT (utilidad operativa)", "ebit", money, bold=True, fill=ZEBRA_FILL)
    fila_dato("Impuestos", "impuestos", money)
    fila_dato("Utilidad neta", "utilidad_neta", money, bold=True, fill=TOTAL_FILL)
    fila_dato("Margen bruto", "margen_bruto_pct", _pct_format(), es_pct=True)
    fila_dato("Margen EBIT", "margen_ebit_pct", _pct_format(), es_pct=True)
    fila_dato("Margen neto", "margen_neto_pct", _pct_format(), es_pct=True)

    chart = LineChart()
    chart.title = "Ingresos y EBIT"
    chart.y_axis.title = moneda
    chart.x_axis.title = "Año"
    chart.add_data(Reference(ws, min_col=2, max_col=n + 1, min_row=8, max_row=8), from_rows=True)
    chart.add_data(Reference(ws, min_col=2, max_col=n + 1, min_row=12, max_row=12), from_rows=True)
    chart.set_categories(Reference(ws, min_col=2, max_col=n + 1, min_row=5, max_row=5))
    ws.add_chart(chart, "J2")


def _hoja_flujo(wb: Workbook, fin: dict[str, Any]) -> None:
    ws = wb.create_sheet("Flujo de Caja")
    ws.sheet_properties.tabColor = ACCENT
    proyeccion = fin.get("proyeccion") or []
    ind = fin.get("indicadores") or {}
    moneda = fin.get("moneda", "COP")
    money = _money_format(moneda)
    n = len(proyeccion)
    _set_widths(ws, [44] + [18] * (n + 1))
    _ajustar_impresion(ws)

    fila = _titulo_hoja(ws, "Flujo de Caja Libre y Valoración", "Flujo de caja libre = EBIT − impuestos; valor terminal por perpetuidad al final del año 5.", n + 2)
    ws.cell(row=fila, column=1, value="Concepto")
    ws.cell(row=fila, column=2, value="Año 0")
    for j, anio in enumerate(proyeccion, start=3):
        ws.cell(row=fila, column=j, value=anio.get("etiqueta", f"Año {anio.get('anio', j - 2)}"))
    _style_header_row(ws, fila, n + 2)
    ws.freeze_panes = ws.cell(row=fila + 1, column=2)
    fila += 1

    def c(label: str, valores: list[Any], fmt: str | None, bold: bool = False, fill: PatternFill | None = None) -> None:
        nonlocal fila
        celda = ws.cell(row=fila, column=1, value=label)
        celda.font = BOLD_FONT if bold else LABEL_FONT
        celda.border = BORDER
        if fill:
            celda.fill = fill
        for k, valor in enumerate(valores):
            col = 2 + k
            x = ws.cell(row=fila, column=col, value=valor)
            x.font = BOLD_FONT if bold else LABEL_FONT
            x.border = BORDER
            x.alignment = Alignment(horizontal="right")
            if fill:
                x.fill = fill
            if fmt and isinstance(valor, (int, float)):
                x.number_format = fmt
        fila += 1

    ebit_vals = [a.get("ebit", 0) for a in proyeccion]
    imp_vals = [a.get("impuestos", 0) for a in proyeccion]
    fcf_vals = [a.get("flujo_caja_libre", 0) for a in proyeccion]
    serie = fin.get("serie_flujo_caja") or []
    vts = [0] * (n - 1) + [ind.get("valor_terminal", 0)] if n else []
    fcf_vt = [fcf_vals[k] + (vts[k] if k < len(vts) else 0) for k in range(n)]
    tasa = (ind.get("tasa_descuento_pct", 0) or 0) / 100.0
    desc = [fcf_vt[k] / ((1 + tasa) ** (k + 1)) for k in range(n)]

    c("Inversión inicial", [-(ind.get("inversion_inicial", 0) or 0)] + [0] * n, money, bold=True)
    c("EBIT", [0] + ebit_vals, money)
    c("Impuestos", [0] + imp_vals, money)
    c("Flujo de caja libre (FCF)", [-(ind.get("inversion_inicial", 0) or 0)] + fcf_vals, money, bold=True, fill=ZEBRA_FILL)
    c("Valor terminal", [0] + vts, money)
    c("FCF + valor terminal", [-(ind.get("inversion_inicial", 0) or 0)] + fcf_vt, money, bold=True)
    c("Factor de descuento", [1.0] + [1 / ((1 + tasa) ** (k + 1)) for k in range(n)], "0.0000")
    c("Flujo descontado", [-(ind.get("inversion_inicial", 0) or 0)] + desc, money)
    acumulado: list[float] = []
    total_ac = -(ind.get("inversion_inicial", 0) or 0)
    for k in range(n):
        total_ac += desc[k] if serie and len(serie) > k + 1 else 0
        acumulado.append(total_ac)
    c("Flujo descontado acumulado", [-(ind.get("inversion_inicial", 0) or 0)] + acumulado, money)

    chart = BarChart()
    chart.title = "Flujo de caja libre"
    chart.add_data(Reference(ws, min_col=2, max_col=n + 2, min_row=9, max_row=9), from_rows=True)
    chart.set_categories(Reference(ws, min_col=2, max_col=n + 2, min_row=5, max_row=5))
    ws.add_chart(chart, "J2")

    fila += 1
    ws.cell(row=fila, column=1, value="Indicadores de viabilidad").font = SECTION_FONT
    fila += 1
    indicadores = [
        ("VAN", ind.get("van", 0), money),
        ("TIR", (ind.get("tir_pct") or 0) / 100.0 if ind.get("tir_pct") is not None else "N/D", _pct_format()),
        ("Payback (años)", ind.get("payback_anios") if ind.get("payback_anios") is not None else "> 5 años", "0.00" if ind.get("payback_anios") is not None else None),
        ("Payback descontado (años)", ind.get("payback_descontado_anios") if ind.get("payback_descontado_anios") is not None else "> 5 años", "0.00" if ind.get("payback_descontado_anios") is not None else None),
        ("Valor terminal", ind.get("valor_terminal", 0), money),
        ("Tasa de descuento", (ind.get("tasa_descuento_pct", 0) or 0) / 100.0, _pct_format()),
    ]
    for label, valor, fmt in indicadores:
        a = ws.cell(row=fila, column=1, value=label)
        a.font = BOLD_FONT
        a.border = BORDER
        a.fill = ZEBRA_FILL
        b = ws.cell(row=fila, column=2, value=valor)
        b.font = BOLD_FONT
        b.border = BORDER
        b.alignment = Alignment(horizontal="right")
        if fmt and isinstance(valor, (int, float)):
            b.number_format = fmt
        fila += 1


def _hoja_unit_economics(wb: Workbook, fin: dict[str, Any]) -> None:
    ws = wb.create_sheet("Unit Economics")
    ws.sheet_properties.tabColor = "7C3AED"
    moneda = fin.get("moneda", "COP")
    money = _money_format(moneda)
    ue = fin.get("unit_economics") or {}
    pe = fin.get("punto_equilibrio") or {}
    _set_widths(ws, [44, 24, 54])
    _ajustar_impresion(ws)

    fila = _titulo_hoja(ws, "Unit Economics y Punto de Equilibrio", "Métricas unitarias calculadas por el motor determinista.", 3)
    for col, valor in enumerate(["Métrica", "Valor", "Lectura"], start=1):
        ws.cell(row=fila, column=col, value=valor)
    _style_header_row(ws, fila, 3)
    fila += 1

    def add(label: str, valor: Any, fmt: str | None, nota: str = "") -> None:
        nonlocal fila
        a = ws.cell(row=fila, column=1, value=label)
        b = ws.cell(row=fila, column=2, value=valor)
        d = ws.cell(row=fila, column=3, value=nota)
        for celda in (a, b, d):
            celda.border = BORDER
            celda.font = LABEL_FONT
            celda.alignment = Alignment(vertical="center", wrap_text=True)
        b.alignment = Alignment(horizontal="right", vertical="center")
        d.font = Font(name="Calibri", size=9.5, color=SLATE)
        if fmt and isinstance(valor, (int, float)):
            b.number_format = fmt
        fila += 1

    add("LTV (valor de vida del cliente)", ue.get("ltv", 0), money, "Margen de contribución × vida esperada del cliente.")
    add("CAC (costo de adquisición)", ue.get("cac", 0), money, "Inversión comercial por cliente nuevo.")
    add("LTV / CAC", ue.get("ltv_cac") if ue.get("ltv_cac") is not None else "N/D", "0.00\"x\"", "Sano si es ≥ 3x.")
    add("Margen de contribución unitario", ue.get("margen_contribucion_unitario", 0), money, "Precio promedio − costo variable unitario.")
    add("Margen de contribución (%)", (ue.get("margen_contribucion_pct", 0) or 0) / 100.0, _pct_format(), "Sobre el precio promedio.")
    add("Churn mensual", (ue.get("churn_mensual_pct", 0) or 0) / 100.0, _pct_format(), "Cancelación mensual de clientes.")
    add("Vida estimada del cliente (meses)", ue.get("vida_cliente_meses") if ue.get("vida_cliente_meses") is not None else "N/D", "0.0", "1 / churn mensual (tope 60 meses si churn = 0).")
    add("Payback de CAC (meses)", ue.get("payback_cac_meses") if ue.get("payback_cac_meses") is not None else "N/D", "0.0", "CAC / margen de contribución mensual.")

    fila += 1
    ws.cell(row=fila, column=1, value="Punto de equilibrio operativo").font = SECTION_FONT
    fila += 1
    for col, valor in enumerate(["Concepto", "Valor", "Lectura"], start=1):
        ws.cell(row=fila, column=col, value=valor)
    _style_header_row(ws, fila, 3)
    fila += 1
    add("Clientes necesarios por mes", pe.get("clientes_mes") if pe.get("clientes_mes") is not None else "N/D", "#,##0.0", "Gastos fijos mensuales / margen de contribución unitario.")
    add("Ingresos mensuales de equilibrio", pe.get("ingresos_mes") if pe.get("ingresos_mes") is not None else "N/D", money, "Clientes de equilibrio × precio promedio.")
    add("Mes en que se alcanza", pe.get("mes_alcanzado") if pe.get("mes_alcanzado") else "No se alcanza en 5 años", "0", "Según la trayectoria de clientes proyectada.")
    add("Año en que se alcanza", pe.get("anio_alcanzado") if pe.get("anio_alcanzado") else "—", "0", "")


def _hoja_uso_fondos(wb: Workbook, fin: dict[str, Any]) -> None:
    ws = wb.create_sheet("Uso de Fondos")
    ws.sheet_properties.tabColor = "D97706"
    moneda = fin.get("moneda", "COP")
    money = _money_format(moneda)
    uso = fin.get("uso_fondos") or []
    _set_widths(ws, [38, 16, 22])
    _ajustar_impresion(ws)

    fila = _titulo_hoja(ws, "Uso de Fondos", f"Distribución del capital solicitado ({fin.get('formato', {}).get('capital_solicitado', 'N/D')}).", 3)
    for col, valor in enumerate(["Categoría", "Porcentaje", "Monto"], start=1):
        ws.cell(row=fila, column=col, value=valor)
    _style_header_row(ws, fila, 3)
    fila += 1

    total_pct = 0.0
    total_monto = 0.0
    for i, item in enumerate(uso):
        pct = (item.get("porcentaje", 0) or 0) / 100.0
        monto = item.get("monto", 0) or 0
        total_pct += pct
        total_monto += monto
        valores = [item.get("categoria", ""), pct, monto]
        formatos = [None, _pct_format(), money]
        for col, (valor, fmt) in enumerate(zip(valores, formatos), start=1):
            celda = ws.cell(row=fila, column=col, value=valor)
            celda.border = BORDER
            celda.font = LABEL_FONT
            if i % 2 == 1:
                celda.fill = ZEBRA_FILL
            if fmt:
                celda.number_format = fmt
                celda.alignment = Alignment(horizontal="right")
        fila += 1

    totales = ["Total", total_pct, total_monto]
    formatos = [None, _pct_format(), money]
    for col, (valor, fmt) in enumerate(zip(totales, formatos), start=1):
        celda = ws.cell(row=fila, column=col, value=valor)
        celda.font = BOLD_FONT
        celda.fill = TOTAL_FILL
        celda.border = BORDER
        if fmt:
            celda.number_format = fmt
            celda.alignment = Alignment(horizontal="right")

    chart = PieChart()
    chart.title = "Uso de fondos"
    chart.add_data(Reference(ws, min_col=2, min_row=6, max_row=fila - 2), titles_from_data=False)
    chart.set_categories(Reference(ws, min_col=1, min_row=6, max_row=fila - 2))
    ws.add_chart(chart, "E2")


def build_excel(state: dict[str, Any]) -> tuple[Path, str]:
    """Genera el libro financiero .xlsx y devuelve (ruta_temporal, nombre_descarga)."""
    inp, res = datos_proyecto(state)
    fin = res["finanzas"]
    wb = Workbook()
    _hoja_portada(wb, inp, res)
    _hoja_supuestos(wb, inp, fin)
    _hoja_pyg(wb, fin)
    _hoja_flujo(wb, fin)
    _hoja_unit_economics(wb, fin)
    _hoja_uso_fondos(wb, fin)
    ruta, nombre = output_path(state, "xlsx")
    wb.save(ruta)
    return ruta, nombre
