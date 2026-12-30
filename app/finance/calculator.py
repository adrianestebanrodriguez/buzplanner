"""Motor matemático determinista de Progresio Engine.

REGLA ESTRICTA: ningún modelo de lenguaje calcula cifras. Este módulo recibe
supuestos validados (`ProjectInput`) y devuelve proyecciones, VAN, TIR,
Payback, punto de equilibrio, unit economics y uso de fondos usando Python
puro (`numpy` + `numpy-financial`).

Metodología (documentada también en la salida `notas_metodologicas`):
- Proyección mensual de clientes a 60 meses: cada mes los clientes crecen a la
  tasa `crecimiento_mensual` y se pierden a la tasa `churn_mensual`:
  clientes[m] = clientes[m-1] * (1 + crecimiento - churn), con piso en 0.
- Los meses se agregan en 5 años calendario de 12 meses.
- Gastos fijos: valor mensual del año 1, creciendo 5 % anual.
- Impuestos: 35 % sobre la utilidad operativa (EBIT) con compensación de
  pérdidas fiscales acumuladas.
- Flujo de caja libre (FCL) del año t = EBIT - impuestos = utilidad neta.
  No se modelan depreciación, capex de reposición ni capital de trabajo; la
  inversión inicial se registra en el año 0.
- Valor terminal (año 5) = FCL5 * (1 + g) / (tasa - g), con g = 2 %.
- VAN = -inversión inicial + Σ FCL_t / (1+tasa)^t + VT / (1+tasa)^5.
- TIR = tasa que hace VAN = 0 para la serie [año 0..año 5] incluyendo el VT.
- Payback (simple y descontado) = año en que el flujo acumulado recupera la
  inversión inicial (interpolación lineal dentro del año).
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import numpy_financial as npf

from app.schemas.input_schema import ProjectInput, USO_FONDOS_CATEGORIAS
from app.schemas.output_schema import (
    AnioProyeccion,
    FinanceResult,
    IndicadoresFinancieros,
    PuntoEquilibrio,
    UnitEconomics,
    UsoFondoItem,
)

# ---------------------------------------------------------------------------
# Supuestos metodológicos fijos
# ---------------------------------------------------------------------------
HORIZONTE_ANIOS = 5
MESES_POR_ANIO = 12
MESES_PROYECCION = HORIZONTE_ANIOS * MESES_POR_ANIO
TASA_IMPUESTO = 0.35
CRECIMIENTO_GASTOS_ANUAL = 0.05
CRECIMIENTO_TERMINAL = 0.02

NOTAS_METODOLOGICAS: list[str] = [
    "Proyección mensual de clientes a 60 meses: clientes[m] = clientes[m-1] × (1 + crecimiento mensual − churn mensual), con piso en cero; luego se agrega por año calendario.",
    "Los gastos fijos mensuales del año 1 crecen 5 % cada año.",
    "Impuesto de renta del 35 % sobre la utilidad operativa (EBIT), con compensación de pérdidas fiscales acumuladas.",
    "Flujo de caja libre = EBIT − impuestos. No se modelan depreciación, capex de reposición ni variación de capital de trabajo; la inversión inicial se ubica en el año 0.",
    "Valor terminal al final del año 5 por perpetuidad con crecimiento del 2 %: VT = FCF5 × (1 + g) / (tasa − g).",
    "VAN = −inversión inicial + Σ FCF_t / (1 + tasa)^t + VT / (1 + tasa)^5. La TIR se calcula sobre la serie de flujos [año 0 … año 5] incluyendo el valor terminal.",
    "Payback: año (con interpolación lineal) en que el flujo acumulado recupera la inversión inicial. Cifras nominales en la moneda indicada.",
]


# ---------------------------------------------------------------------------
# Utilidades de formato (es-CO) — usadas en tarjetas, narrativa y exportables
# ---------------------------------------------------------------------------
def formato_numero(valor: float | None, decimales: int = 0) -> str:
    if valor is None or (isinstance(valor, float) and (math.isnan(valor) or math.isinf(valor))):
        return "N/D"
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def formato_moneda(valor: float | None, moneda: str = "COP", compacto: bool = True) -> str:
    """Formato es-CO: ``$1.234,5 M COP`` (millones) o ``$45.000 COP``."""
    if valor is None or (isinstance(valor, float) and (math.isnan(valor) or math.isinf(valor))):
        return "N/D"
    prefijo = "US$" if moneda == "USD" else "$"
    signo = "-" if valor < 0 else ""
    absoluto = abs(valor)
    if compacto and absoluto >= 1_000_000:
        return f"{signo}{prefijo}{formato_numero(absoluto / 1_000_000, 1)} M {moneda}"
    decimales = 0 if absoluto >= 100 or float(absoluto).is_integer() else 2
    return f"{signo}{prefijo}{formato_numero(absoluto, decimales)} {moneda}"


def formato_porcentaje(valor: float | None, decimales: int = 1) -> str:
    if valor is None or (isinstance(valor, float) and (math.isnan(valor) or math.isinf(valor))):
        return "N/D"
    return f"{formato_numero(valor, decimales)} %"


def formato_anios(valor: float | None) -> str:
    if valor is None:
        return "> 5 años"
    return f"{formato_numero(valor, 1)} años"


# ---------------------------------------------------------------------------
# Cálculo principal
# ---------------------------------------------------------------------------
def _calcular_payback(inversion: float, flujos: list[float]) -> float | None:
    """Año (interpolado) en que el flujo acumulado recupera la inversión."""
    if inversion <= 0:
        return 0.0
    acumulado = -inversion
    for i, flujo in enumerate(flujos, start=1):
        previo = acumulado
        acumulado += flujo
        if previo < 0 <= acumulado and flujo > 0:
            return round((i - 1) + (-previo / flujo), 2)
    return None


def _tir_segura(serie: list[float]) -> float | None:
    """TIR robusta: devuelve None si no hay cambio de signo o no converge."""
    if not any(v < 0 for v in serie) or not any(v > 0 for v in serie):
        return None
    try:
        with np.errstate(all="ignore"):
            tir = float(npf.irr(np.asarray(serie, dtype=float)))
    except Exception:
        return None
    if math.isnan(tir) or math.isinf(tir) or tir < -0.9999:
        return None
    return round(tir * 100.0, 2)


def calcular_finanzas(data: ProjectInput) -> FinanceResult:
    """Calcula todas las salidas financieras deterministas del proyecto."""
    moneda = data.moneda
    precio = float(data.precio_promedio)
    costo = float(data.costo_unitario)
    contribucion = precio - costo
    margen_contribucion_pct = (contribucion / precio * 100.0) if precio > 0 else 0.0

    g_mensual = float(data.crecimiento_mensual) / 100.0
    churn = float(data.churn_mensual) / 100.0
    factor_neto = max(1.0 + g_mensual - churn, 0.0)

    tasa_desc = float(data.tasa_descuento) / 100.0
    inversion = float(data.inversion_inicial)
    capital = float(data.capital_solicitado)
    fijos_mes_anio_1 = float(data.gastos_fijos_mensuales)
    cac = float(data.cac)

    # --- Simulación mensual de clientes e ingresos -----------------------
    clientes_mes: list[float] = []
    clientes_actual = float(data.clientes_iniciales)
    for _ in range(MESES_PROYECCION):
        clientes_mes.append(clientes_actual)
        clientes_actual *= factor_neto

    advertencias: list[str] = []

    if contribucion <= 0:
        advertencias.append(
            "El costo unitario es mayor o igual al precio: el margen de contribución es negativo o nulo "
            "y el negocio no alcanza punto de equilibrio operativo."
        )
    if capital < inversion:
        advertencias.append(
            "El capital solicitado no cubre la inversión inicial: el faltante deberá financiarse por otra vía."
        )
    if churn >= g_mensual and churn > 0:
        advertencias.append(
            "La tasa de cancelación (churn) iguala o supera el crecimiento mensual: la base de clientes no crece."
        )
    if tasa_desc <= CRECIMIENTO_TERMINAL:
        advertencias.append(
            "La tasa de descuento debe ser mayor que el crecimiento terminal (2 %) para calcular el valor terminal; "
            "se asumió valor terminal igual a cero."
        )
    if inversion <= 0:
        advertencias.append(
            "No se registró inversión inicial: los indicadores de viabilidad reflejan únicamente los flujos operativos."
        )

    # --- Proyección anual ------------------------------------------------
    proyeccion: list[AnioProyeccion] = []
    perdidas_por_compensar = 0.0

    for anio in range(1, HORIZONTE_ANIOS + 1):
        inicio = (anio - 1) * MESES_POR_ANIO
        fin = inicio + MESES_POR_ANIO
        clientes_anio = clientes_mes[inicio:fin]
        fijos_mes = fijos_mes_anio_1 * ((1.0 + CRECIMIENTO_GASTOS_ANUAL) ** (anio - 1))

        ingresos = sum(c * precio for c in clientes_anio)
        costo_ventas = sum(c * costo for c in clientes_anio)
        utilidad_bruta = ingresos - costo_ventas
        gastos_fijos = fijos_mes * MESES_POR_ANIO
        ebit = utilidad_bruta - gastos_fijos

        # Impuestos con compensación de pérdidas acumuladas
        base_gravable = ebit - perdidas_por_compensar
        if base_gravable > 0:
            impuestos = base_gravable * TASA_IMPUESTO
            perdidas_por_compensar = 0.0
        else:
            impuestos = 0.0
            perdidas_por_compensar = -base_gravable

        utilidad_neta = ebit - impuestos
        fcf = utilidad_neta  # sin D&A, capex ni variación de capital de trabajo

        promedio = float(np.mean(clientes_anio)) if clientes_anio else 0.0
        proyeccion.append(
            AnioProyeccion(
                anio=anio,
                etiqueta=f"Año {anio}",
                clientes_inicio=round(clientes_anio[0], 2),
                clientes_fin=round(clientes_anio[-1], 2),
                clientes_promedio=round(promedio, 2),
                ingresos=round(ingresos, 2),
                costo_ventas=round(costo_ventas, 2),
                utilidad_bruta=round(utilidad_bruta, 2),
                gastos_fijos=round(gastos_fijos, 2),
                ebit=round(ebit, 2),
                impuestos=round(impuestos, 2),
                utilidad_neta=round(utilidad_neta, 2),
                flujo_caja_libre=round(fcf, 2),
                margen_bruto_pct=round(utilidad_bruta / ingresos * 100.0, 2) if ingresos > 0 else 0.0,
                margen_ebit_pct=round(ebit / ingresos * 100.0, 2) if ingresos > 0 else 0.0,
                margen_neto_pct=round(utilidad_neta / ingresos * 100.0, 2) if ingresos > 0 else 0.0,
            )
        )

    flujos = [a.flujo_caja_libre for a in proyeccion]

    # --- Valor terminal, VAN, TIR, Payback --------------------------------
    if tasa_desc > CRECIMIENTO_TERMINAL:
        valor_terminal = flujos[-1] * (1.0 + CRECIMIENTO_TERMINAL) / (tasa_desc - CRECIMIENTO_TERMINAL)
    else:
        valor_terminal = 0.0

    serie_con_vt = list(flujos)
    serie_con_vt[-1] = serie_con_vt[-1] + valor_terminal
    serie_descontada = [f / ((1.0 + tasa_desc) ** t) for t, f in enumerate(serie_con_vt, start=1)]
    van = -inversion + sum(serie_descontada)

    tir_pct = _tir_segura([-inversion, *serie_con_vt])
    if tir_pct is None:
        advertencias.append(
            "La TIR no es calculable con estos supuestos (los flujos no cambian de signo o la inversión inicial es cero)."
        )

    payback = _calcular_payback(inversion, flujos)
    payback_descontado = _calcular_payback(inversion, serie_descontada)

    if van < 0:
        advertencias.append(
            "Con la tasa de descuento actual el VAN es negativo: los supuestos proyectados no justifican la inversión."
        )

    # --- Punto de equilibrio ----------------------------------------------
    if contribucion > 0:
        clientes_eq = fijos_mes_anio_1 / contribucion
        ingresos_eq = clientes_eq * precio
        mes_alcanzado = next((m + 1 for m, c in enumerate(clientes_mes) if c >= clientes_eq), None)
        punto_equilibrio = PuntoEquilibrio(
            alcanzable=mes_alcanzado is not None,
            clientes_mes=round(clientes_eq, 2),
            ingresos_mes=round(ingresos_eq, 2),
            mes_alcanzado=mes_alcanzado,
            anio_alcanzado=math.ceil(mes_alcanzado / 12) if mes_alcanzado else None,
        )
    else:
        punto_equilibrio = PuntoEquilibrio(
            alcanzable=False, clientes_mes=None, ingresos_mes=None, mes_alcanzado=None, anio_alcanzado=None
        )

    if punto_equilibrio.clientes_mes is not None and not punto_equilibrio.alcanzable:
        advertencias.append(
            "Con el crecimiento proyectado no se alcanza el punto de equilibrio dentro de los 5 años del horizonte."
        )

    # --- Unit economics -----------------------------------------------------
    if churn > 0:
        vida_meses: float | None = 1.0 / churn
    else:
        vida_meses = float(MESES_PROYECCION)
        advertencias.append(
            "Churn de 0 %: la vida del cliente se topó a 60 meses (horizonte de la proyección) para calcular el LTV."
        )
    ltv = contribucion * (vida_meses or 0.0)
    ltv_cac = (ltv / cac) if cac > 0 else None
    payback_cac = (cac / contribucion) if (cac > 0 and contribucion > 0) else None
    if cac > ltv and cac > 0:
        advertencias.append("El CAC supera el LTV: revisa la economía unitaria antes de escalar la adquisición.")

    unit_economics = UnitEconomics(
        ltv=round(ltv, 2),
        cac=round(cac, 2),
        ltv_cac=round(ltv_cac, 2) if ltv_cac is not None else None,
        margen_contribucion_unitario=round(contribucion, 2),
        margen_contribucion_pct=round(margen_contribucion_pct, 2),
        churn_mensual_pct=round(data.churn_mensual, 2),
        vida_cliente_meses=round(vida_meses, 1) if vida_meses is not None else None,
        payback_cac_meses=round(payback_cac, 1) if payback_cac is not None else None,
    )

    # --- Uso de fondos ------------------------------------------------------
    uso_dict = data.uso_fondos.as_dict()
    uso_fondos = [
        UsoFondoItem(
            clave=clave,
            categoria=categoria,
            porcentaje=round(uso_dict.get(clave, 0.0), 2),
            monto=round(capital * uso_dict.get(clave, 0.0) / 100.0, 2),
        )
        for clave, categoria in USO_FONDOS_CATEGORIAS.items()
    ]

    # --- Indicadores --------------------------------------------------------
    indicadores = IndicadoresFinancieros(
        van=round(van, 2),
        tir_pct=tir_pct,
        payback_anios=payback,
        payback_descontado_anios=payback_descontado,
        valor_terminal=round(valor_terminal, 2),
        tasa_descuento_pct=round(data.tasa_descuento, 2),
        impuesto_pct=round(TASA_IMPUESTO * 100.0, 2),
        inversion_inicial=round(inversion, 2),
        capital_solicitado=round(capital, 2),
        horizonte_anios=HORIZONTE_ANIOS,
    )

    anio_1 = proyeccion[0]
    anio_5 = proyeccion[-1]

    formato: dict[str, str] = {
        "van": formato_moneda(indicadores.van, moneda),
        "tir": formato_porcentaje(indicadores.tir_pct),
        "payback": formato_anios(indicadores.payback_anios),
        "payback_descontado": formato_anios(indicadores.payback_descontado_anios),
        "valor_terminal": formato_moneda(indicadores.valor_terminal, moneda),
        "punto_equilibrio_clientes": (
            f"{formato_numero(punto_equilibrio.clientes_mes, 1)} clientes/mes"
            if punto_equilibrio.clientes_mes is not None
            else "N/D"
        ),
        "punto_equilibrio_ingresos": formato_moneda(punto_equilibrio.ingresos_mes, moneda),
        "punto_equilibrio_mes": (
            f"Mes {punto_equilibrio.mes_alcanzado} (Año {punto_equilibrio.anio_alcanzado})"
            if punto_equilibrio.alcanzable
            else ("No se alcanza en 5 años" if punto_equilibrio.clientes_mes is not None else "N/D")
        ),
        "ltv": formato_moneda(unit_economics.ltv, moneda),
        "cac": formato_moneda(unit_economics.cac, moneda),
        "ltv_cac": (
            f"{formato_numero(unit_economics.ltv_cac, 1)}x" if unit_economics.ltv_cac is not None else "N/D"
        ),
        "margen_bruto": formato_porcentaje(anio_1.margen_bruto_pct),
        "margen_contribucion": formato_porcentaje(unit_economics.margen_contribucion_pct),
        "margen_ebit_anio_1": formato_porcentaje(anio_1.margen_ebit_pct),
        "margen_ebit_anio_5": formato_porcentaje(anio_5.margen_ebit_pct),
        "margen_neto_anio_5": formato_porcentaje(anio_5.margen_neto_pct),
        "ingresos_anio_1": formato_moneda(anio_1.ingresos, moneda),
        "ingresos_anio_5": formato_moneda(anio_5.ingresos, moneda),
        "ebit_anio_1": formato_moneda(anio_1.ebit, moneda),
        "ebit_anio_5": formato_moneda(anio_5.ebit, moneda),
        "utilidad_neta_anio_5": formato_moneda(anio_5.utilidad_neta, moneda),
        "flujo_caja_anio_5": formato_moneda(anio_5.flujo_caja_libre, moneda),
        "capital_solicitado": formato_moneda(capital, moneda),
        "inversion_inicial": formato_moneda(inversion, moneda),
        "clientes_anio_5": f"{formato_numero(anio_5.clientes_fin, 0)} clientes",
        "precio_promedio": formato_moneda(precio, moneda),
        "costo_unitario": formato_moneda(costo, moneda),
        "gastos_fijos_mensuales": formato_moneda(fijos_mes_anio_1, moneda),
        "tasa_descuento": formato_porcentaje(indicadores.tasa_descuento_pct),
        "horizonte_anios": str(HORIZONTE_ANIOS),
        "moneda": moneda,
        "churn_mensual": formato_porcentaje(unit_economics.churn_mensual_pct),
        "vida_cliente_meses": (
            f"{formato_numero(unit_economics.vida_cliente_meses, 1)} meses"
            if unit_economics.vida_cliente_meses is not None
            else "N/D"
        ),
    }

    supuestos = {
        "moneda": moneda,
        "precio_promedio": precio,
        "costo_unitario": costo,
        "margen_contribucion_unitario": round(contribucion, 2),
        "margen_contribucion_pct": round(margen_contribucion_pct, 2),
        "clientes_iniciales": int(data.clientes_iniciales),
        "crecimiento_mensual_pct": float(data.crecimiento_mensual),
        "churn_mensual_pct": float(data.churn_mensual),
        "crecimiento_neto_mensual_pct": round((factor_neto - 1.0) * 100.0, 3),
        "gastos_fijos_mensuales": fijos_mes_anio_1,
        "crecimiento_gastos_anual_pct": CRECIMIENTO_GASTOS_ANUAL * 100.0,
        "inversion_inicial": inversion,
        "capital_solicitado": capital,
        "cac": cac,
        "tasa_descuento_pct": float(data.tasa_descuento),
        "impuesto_pct": TASA_IMPUESTO * 100.0,
        "crecimiento_terminal_pct": CRECIMIENTO_TERMINAL * 100.0,
        "horizonte_anios": HORIZONTE_ANIOS,
    }

    return FinanceResult(
        moneda=moneda,
        formato=formato,
        supuestos=supuestos,
        proyeccion=proyeccion,
        serie_flujo_caja=[round(-inversion, 2), *[round(v, 2) for v in serie_con_vt]],
        indicadores=indicadores,
        unit_economics=unit_economics,
        punto_equilibrio=punto_equilibrio,
        uso_fondos=uso_fondos,
        advertencias=advertencias,
        notas_metodologicas=NOTAS_METODOLOGICAS,
    )


def placeholders_financieros(finanzas: FinanceResult | dict[str, Any]) -> dict[str, str]:
    """Mapa de placeholders canónicos (``{{VAN}}``, ``{{TIR}}``…) a partir del JSON de Python.

    Los agentes redactores SOLO pueden referirse a cifras financieras usando
    estos marcadores; el ensamblador los sustituye de forma determinista.
    """
    data = finanzas.model_dump() if isinstance(finanzas, FinanceResult) else finanzas
    formato: dict[str, str] = dict(data.get("formato", {}))

    mapa: dict[str, str] = {
        "VAN": formato.get("van", "N/D"),
        "TIR": formato.get("tir", "N/D"),
        "PAYBACK": formato.get("payback", "N/D"),
        "PAYBACK_DESCONTADO": formato.get("payback_descontado", "N/D"),
        "VALOR_TERMINAL": formato.get("valor_terminal", "N/D"),
        "PUNTO_EQUILIBRIO_CLIENTES": formato.get("punto_equilibrio_clientes", "N/D"),
        "PUNTO_EQUILIBRIO_INGRESOS": formato.get("punto_equilibrio_ingresos", "N/D"),
        "PUNTO_EQUILIBRIO_MES": formato.get("punto_equilibrio_mes", "N/D"),
        "LTV": formato.get("ltv", "N/D"),
        "CAC": formato.get("cac", "N/D"),
        "LTV_CAC": formato.get("ltv_cac", "N/D"),
        "MARGEN_BRUTO": formato.get("margen_bruto", "N/D"),
        "MARGEN_CONTRIBUCION": formato.get("margen_contribucion", "N/D"),
        "MARGEN_EBIT_ANIO_1": formato.get("margen_ebit_anio_1", "N/D"),
        "MARGEN_EBIT_ANIO_5": formato.get("margen_ebit_anio_5", "N/D"),
        "MARGEN_NETO_ANIO_5": formato.get("margen_neto_anio_5", "N/D"),
        "INGRESOS_ANIO_1": formato.get("ingresos_anio_1", "N/D"),
        "INGRESOS_ANIO_5": formato.get("ingresos_anio_5", "N/D"),
        "EBIT_ANIO_1": formato.get("ebit_anio_1", "N/D"),
        "EBIT_ANIO_5": formato.get("ebit_anio_5", "N/D"),
        "UTILIDAD_NETA_ANIO_5": formato.get("utilidad_neta_anio_5", "N/D"),
        "FLUJO_CAJA_ANIO_5": formato.get("flujo_caja_anio_5", "N/D"),
        "CAPITAL_SOLICITADO": formato.get("capital_solicitado", "N/D"),
        "INVERSION_INICIAL": formato.get("inversion_inicial", "N/D"),
        "CLIENTES_ANIO_5": formato.get("clientes_anio_5", "N/D"),
        "PRECIO_PROMEDIO": formato.get("precio_promedio", "N/D"),
        "COSTO_UNITARIO": formato.get("costo_unitario", "N/D"),
        "GASTOS_FIJOS_MENSUALES": formato.get("gastos_fijos_mensuales", "N/D"),
        "TASA_DESCUENTO": formato.get("tasa_descuento", "N/D"),
        "HORIZONTE_ANIOS": formato.get("horizonte_anios", "5"),
        "MONEDA": formato.get("moneda", "COP"),
        "CHURN_MENSUAL": formato.get("churn_mensual", "N/D"),
        "VIDA_CLIENTE": formato.get("vida_cliente_meses", "N/D"),
    }
    return mapa
