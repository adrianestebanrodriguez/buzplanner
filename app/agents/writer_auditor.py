"""Agente 5 — Ensamblaje editorial y auditoría (Mistral principal, Qwen fallback).

Diseño anti-alucinación numérica:
1. Los capítulos y el pitch deck se redactan usando MARCADORES canónicos
   (``{{VAN}}``, ``{{TIR}}``, ``{{INGRESOS_ANIO_5}}``…) en lugar de cifras.
2. Python sustituye cada marcador por el valor formateado del JSON del motor
   financiero (`FinanceResult.formato`). El texto final nunca depende de que
   el LLM "escriba bien" un número.
3. La auditoría determinista verifica que no queden marcadores sin resolver,
   que toda cifra monetaria escrita a mano coincida con el motor y que las
   menciones de TIR y payback coincidan con los indicadores calculados.

Si no hay Mistral disponible (modo demo) se generan capítulos con plantillas
locales ricas en contenido, también sujetas a la misma auditoría.
"""
from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.agents.router import LLMResult, call_llm, parse_json_response
from app.config import get_settings
from app.finance.calculator import (
    formato_moneda,
    formato_numero,
    formato_porcentaje,
    placeholders_financieros,
)
from app.schemas.input_schema import (
    ETAPAS,
    MODELOS_NEGOCIO,
    ProjectInput,
    USO_FONDOS_CATEGORIAS,
)
from app.schemas.output_schema import (
    AuditoriaResult,
    Capitulo,
    EditorialResult,
    FinanceResult,
    MarketResearchResult,
    SlidePitch,
    StrategyResult,
)

# ---------------------------------------------------------------------------
# Estructura canónica del plan
# ---------------------------------------------------------------------------
CAPITULOS_PLAN: list[tuple[str, str]] = [
    ("resumen_ejecutivo", "Resumen Ejecutivo"),
    ("problema_y_oportunidad", "Problema y Oportunidad"),
    ("solucion_y_producto", "Solución y Producto"),
    ("mercado_y_competencia", "Mercado y Competencia"),
    ("modelo_de_negocio", "Modelo de Negocio"),
    ("estrategia_y_ventaja_competitiva", "Estrategia y Ventaja Competitiva"),
    ("equipo", "Equipo Fundador"),
    ("plan_financiero", "Plan Financiero"),
    ("riesgos_y_mitigacion", "Riesgos y Mitigación"),
    ("uso_de_fondos", "Uso de Fondos"),
    ("hitos_y_hoja_de_ruta", "Hitos y Hoja de Ruta"),
    ("conclusion", "Conclusión y Siguientes Pasos"),
]

PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")
CURRENCY_RE = re.compile(r"(?:US\$|\$)\s?\d[\d.,]*(?:\s*M)?(?:\s*(?:COP|USD))?")
TIR_RE = re.compile(r"TIR[^.%\n]{0,45}?(-?\d+(?:[.,]\d+)?)\s*%")
PAYBACK_RE = re.compile(r"[Pp]ayback(?!\s+descontado)[^.\n]{0,40}?(\d+(?:[.,]\d+)?)\s*años")


def tok(nombre: str) -> str:
    return "{{" + nombre + "}}"


# ---------------------------------------------------------------------------
# Placeholders y auditoría
# ---------------------------------------------------------------------------
def construir_placeholders(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
) -> dict[str, str]:
    """Mapa ``{{MARCADOR}}`` -> valor canónico (finanzas + proyecto + mercado)."""
    base: dict[str, str] = dict(placeholders_financieros(finanzas))
    base.update(
        {
            "NOMBRE_PROYECTO": data.nombre_proyecto,
            "SECTOR": data.sector,
            "PAIS": data.pais,
            "CIUDAD": data.ciudad or data.pais,
            "ETAPA": ETAPAS.get(data.etapa, data.etapa),
            "MODELO_NEGOCIO": MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio),
            "INGRESOS_MENSUALES_ACTUALES": formato_moneda(data.ingresos_mensuales_actuales, data.moneda),
            "TAM": mercado.tam.valor or "Por estimar",
            "SAM": mercado.sam.valor or "Por estimar",
            "SOM": mercado.som.valor or "Por estimar",
        }
    )
    return {tok(k): v for k, v in base.items()}


def _norm(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.strip()).replace("US$", "$")


def valores_monetarios_canonicos(
    finanzas: FinanceResult, placeholders: dict[str, str]
) -> set[str]:
    """Conjunto de cifras monetarias válidas (compactas y completas) del motor."""
    permitidos: set[str] = {_norm(v) for v in placeholders.values() if "$" in v}
    moneda = finanzas.moneda

    numeros: list[float] = [
        finanzas.indicadores.van,
        finanzas.indicadores.valor_terminal,
        finanzas.indicadores.inversion_inicial,
        finanzas.indicadores.capital_solicitado,
        finanzas.unit_economics.ltv,
        finanzas.unit_economics.cac,
        float(finanzas.supuestos.get("precio_promedio", 0) or 0),
        float(finanzas.supuestos.get("costo_unitario", 0) or 0),
        float(finanzas.supuestos.get("gastos_fijos_mensuales", 0) or 0),
    ]
    if finanzas.punto_equilibrio.ingresos_mes is not None:
        numeros.append(finanzas.punto_equilibrio.ingresos_mes)
    if finanzas.proyeccion:
        for anio in (finanzas.proyeccion[0], finanzas.proyeccion[-1]):
            numeros.extend(
                [anio.ingresos, anio.ebit, anio.utilidad_neta, anio.flujo_caja_libre, anio.utilidad_bruta]
            )
    numeros.extend(u.monto for u in finanzas.uso_fondos)

    for valor in numeros:
        permitidos.add(_norm(formato_moneda(valor, moneda, compacto=True)))
        permitidos.add(_norm(formato_moneda(valor, moneda, compacto=False)))
    permitidos.discard("")
    return permitidos


def _textos_de_capitulos(capitulos: list[Capitulo], pitch: list[SlidePitch]) -> list[tuple[str, str]]:
    textos: list[tuple[str, str]] = []
    for cap in capitulos:
        textos.append((cap.titulo, cap.contenido))
    for slide in pitch:
        textos.append((f"Pitch · {slide.titulo}", "\n".join([slide.titulo, *slide.puntos, slide.notas])))
    return textos


def _auditar_textos(
    capitulos: list[Capitulo],
    pitch: list[SlidePitch],
    finanzas: FinanceResult,
    placeholders: dict[str, str],
    *,
    cifras_verificadas: int,
    placeholders_sin_resolver: list[str],
    notas_extra: list[str] | None = None,
) -> AuditoriaResult:
    permitidos = valores_monetarios_canonicos(finanzas, placeholders)
    discrepancias: list[str] = []

    for titulo, texto in _textos_de_capitulos(capitulos, pitch):
        for match in CURRENCY_RE.finditer(texto):
            cifra = _norm(match.group(0))
            if cifra not in permitidos:
                discrepancias.append(
                    f"«{cifra}» en «{titulo}» no coincide con ninguna cifra canónica del motor financiero."
                )

        tir_canonica = finanzas.formato.get("tir", "N/D")
        if tir_canonica != "N/D":
            esperado_tir = tir_canonica.replace("%", "").strip()
            for match in TIR_RE.finditer(texto):
                if match.group(1).strip() != esperado_tir:
                    discrepancias.append(
                        f"«{titulo}» menciona una TIR de {match.group(1)} % y el motor calculó {tir_canonica}."
                    )

        payback_canonico = finanzas.formato.get("payback", "> 5 años")
        if any(ch.isdigit() for ch in payback_canonico):
            esperado_pb = payback_canonico.replace("años", "").replace(",", ".").strip()
            for match in PAYBACK_RE.finditer(texto):
                if match.group(1).replace(",", ".").strip() != esperado_pb:
                    discrepancias.append(
                        f"«{titulo}» menciona un payback de {match.group(1)} años y el motor calculó {payback_canonico}."
                    )

    # Deduplicar preservando orden y limitar el volumen de alertas
    discrepancias = list(dict.fromkeys(discrepancias))[:12]

    notas: list[str] = [
        "Las cifras financieras provienen del motor determinista de Python y fueron insertadas por sustitución de marcadores; ningún modelo de lenguaje las calculó.",
    ]
    notas.extend(notas_extra or [])

    consistente = not discrepancias and not placeholders_sin_resolver
    if consistente:
        resumen = (
            f"Auditoría superada: {cifras_verificadas} cifras canónicas insertadas desde el motor financiero "
            "y todas las cifras monetarias detectadas coinciden con el JSON de Python."
        )
    else:
        resumen = (
            f"Se detectaron {len(discrepancias)} posible(s) discrepancia(s) y "
            f"{len(placeholders_sin_resolver)} marcador(es) sin resolver. Revisa los textos señalados antes de exportar."
        )

    return AuditoriaResult(
        consistente=consistente,
        cifras_verificadas=cifras_verificadas,
        placeholders_sin_resolver=placeholders_sin_resolver,
        discrepancias=discrepancias,
        notas=notas,
        resumen=resumen,
    )


def reauditar_editorial(
    capitulos: list[Capitulo],
    pitch_deck: list[SlidePitch],
    finanzas: FinanceResult,
    placeholders: dict[str, str],
    *,
    cifras_previas: int = 0,
) -> AuditoriaResult:
    """Recalcula la auditoría tras una edición humana de capítulos/pitch."""
    return _auditar_textos(
        capitulos,
        pitch_deck,
        finanzas,
        placeholders,
        cifras_verificadas=cifras_previas,
        placeholders_sin_resolver=[],
        notas_extra=["Auditoría recalculada tras edición humana: las cifras se contrastan contra el JSON del motor financiero."],
    )


def _sustituir(texto: str, placeholders: dict[str, str]) -> tuple[str, int, set[str]]:
    contador = 0

    def _reemplazo(match: re.Match[str]) -> str:
        nonlocal contador
        token = match.group(0)
        if token in placeholders:
            contador += 1
            return placeholders[token]
        return token

    resultado = PLACEHOLDER_RE.sub(_reemplazo, texto)
    sin_resolver = set(PLACEHOLDER_RE.findall(resultado))
    if sin_resolver:
        for token in sin_resolver:
            resultado = resultado.replace(token, "N/D")
    return resultado, contador, sin_resolver


# ---------------------------------------------------------------------------
# Plantilla local (modo demo / respaldo)
# ---------------------------------------------------------------------------
def _lineas_fundadores(data: ProjectInput) -> str:
    if not data.fundadores:
        return "- Equipo fundador por documentar: agrega nombres, roles y experiencia relevante."
    lineas = []
    for f in data.fundadores:
        rol = f.rol.strip() or "Rol por definir"
        experiencia = f". {f.experiencia.strip()}" if f.experiencia.strip() else ""
        lineas.append(f"- **{f.nombre.strip()}** — {rol}{experiencia}")
    return "\n".join(lineas)


def _plantilla_capitulos(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
    estrategia: StrategyResult,
) -> list[Capitulo]:
    nombre = data.nombre_proyecto
    ubicacion = f"{data.ciudad}, {data.pais}" if data.ciudad else data.pais
    etapa = ETAPAS.get(data.etapa, data.etapa).lower()
    modelo = MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio).lower()
    top_uso = sorted(finanzas.uso_fondos, key=lambda u: u.porcentaje, reverse=True)[:2]
    top_uso_txt = " y ".join(f"{u.categoria.lower()} ({u.porcentaje:.0f} %)" for u in top_uso if u.porcentaje > 0) or "las prioridades operativas"

    tendencias = "\n".join(f"- {t}" for t in mercado.tendencias) or "- Tendencia por documentar con la investigación de mercado."
    regulacion = "\n".join(f"- {r}" for r in mercado.marco_regulatorio) or "- Marco regulatorio por documentar."
    competidores = "\n".join(
        f"- **{c.nombre}**: {c.descripcion}" + (f" *Diferenciador:* {c.diferenciador}" if c.diferenciador else "")
        for c in mercado.competidores
    ) or "- Competencia por documentar."
    riesgos = "\n".join(
        f"- **{r.riesgo}** (impacto {r.impacto}): {r.mitigacion}" for r in estrategia.analisis_riesgos
    ) or "- Riesgos por documentar."
    hitos = "\n".join(f"- {h}" for h in estrategia.hitos) or "- Hitos por definir."
    foda = estrategia.foda or {}
    foda_md = "\n\n".join(
        f"### {titulo}\n" + ("\n".join(f"- {item}" for item in foda.get(clave, [])) or "- Por definir")
        for clave, titulo in (
            ("fortalezas", "Fortalezas"),
            ("debilidades", "Debilidades"),
            ("oportunidades", "Oportunidades"),
            ("amenazas", "Amenazas"),
        )
    )
    uso_fondos = "\n".join(
        f"- {u.categoria}: {u.porcentaje:.0f} % — {formato_moneda(u.monto, finanzas.moneda)}"
        for u in finanzas.uso_fondos
    )
    advertencias = (
        "\n".join(f"- {a}" for a in finanzas.advertencias)
        if finanzas.advertencias
        else "- Sin advertencias relevantes en el modelo financiero."
    )
    traccion = data.traccion.strip() or "Aún no se registra evidencia de tracción; el plan contempla las primeras validaciones comerciales."
    descripcion_producto = data.descripcion_producto.strip() or data.propuesta_valor.strip()
    descripcion_modelo = data.descripcion_modelo.strip() or (
        f"El proyecto monetiza mediante un modelo {modelo} con un ticket promedio de {tok('PRECIO_PROMEDIO')}."
    )

    contenidos: dict[str, str] = {
        "resumen_ejecutivo": (
            f"{nombre} es un proyecto del sector {data.sector} ubicado en {ubicacion}, en etapa {etapa}. "
            f"{data.problema.strip()}\n\n"
            f"La propuesta de valor consiste en: {data.propuesta_valor.strip()}\n\n"
            "## Oportunidad de inversión\n"
            f"La compañía solicita {tok('CAPITAL_SOLICITADO')} para financiar su plan de crecimiento. "
            f"El uso de fondos prioriza {top_uso_txt}.\n\n"
            "## Resumen financiero\n"
            f"- Ingresos proyectados año 5: {tok('INGRESOS_ANIO_5')}\n"
            f"- VAN con tasa de descuento de {tok('TASA_DESCUENTO')}: {tok('VAN')}\n"
            f"- TIR: {tok('TIR')}\n"
            f"- Payback: {tok('PAYBACK')}\n"
            f"- Punto de equilibrio: {tok('PUNTO_EQUILIBRIO_CLIENTES')} ({tok('PUNTO_EQUILIBRIO_MES')})"
        ),
        "problema_y_oportunidad": (
            f"## El problema\n{data.problema.strip()}\n\n"
            f"## Contexto de mercado\n{mercado.resumen_ejecutivo}\n\n"
            "## Por qué ahora\n"
            f"{tendencias}\n\n"
            f"La oportunidad para {nombre} consiste en resolver este problema con una propuesta enfocada en el "
            f"sector {data.sector} y en un modelo {modelo}."
        ),
        "solucion_y_producto": (
            f"## La solución\n{data.propuesta_valor.strip()}\n\n"
            f"## Producto y estado actual\n{descripcion_producto}\n\n"
            f"## Tracción\n{traccion}"
        ),
        "mercado_y_competencia": (
            f"## Tamaño de mercado\n"
            f"- **TAM:** {tok('TAM')}. {mercado.tam.descripcion} {mercado.tam.metodo}\n"
            f"- **SAM:** {tok('SAM')}. {mercado.sam.descripcion} {mercado.sam.metodo}\n"
            f"- **SOM:** {tok('SOM')}. {mercado.som.descripcion} {mercado.som.metodo}\n\n"
            f"## Tendencias del sector\n{tendencias}\n\n"
            f"## Competencia\n{competidores}\n\n"
            f"## Marco regulatorio\n{regulacion}"
        ),
        "modelo_de_negocio": (
            f"## Cómo gana dinero\n{descripcion_modelo}\n\n"
            f"El modelo es {modelo}. El ticket promedio es {tok('PRECIO_PROMEDIO')} y el costo variable es "
            f"{tok('COSTO_UNITARIO')}, lo que arroja un margen de contribución de {tok('MARGEN_CONTRIBUCION')}.\n\n"
            "## Métricas clave\n"
            f"- Clientes actuales: {data.clientes_actuales}\n"
            f"- Ingresos mensuales actuales: {tok('INGRESOS_MENSUALES_ACTUALES')}\n"
            f"- LTV: {tok('LTV')}; CAC: {tok('CAC')}; relación LTV/CAC: {tok('LTV_CAC')}"
        ),
        "estrategia_y_ventaja_competitiva": (
            f"## Tesis de inversión\n{estrategia.tesis_inversion}\n\n"
            f"## Ventaja competitiva\n{estrategia.ventaja_competitiva}\n\n"
            f"## Análisis FODA\n{foda_md}"
        ),
        "equipo": (
            f"## Equipo fundador\n{_lineas_fundadores(data)}\n\n"
            "## Capacidades para ejecutar el plan\n"
            f"El plan asigna {tok('CAPITAL_SOLICITADO')} para financiar al equipo y las capacidades necesarias "
            f"durante la etapa {etapa}. Se recomienda documentar brechas de talento y contrataciones críticas "
            "en función de los hitos del plan."
        ),
        "plan_financiero": (
            "## Supuestos clave\n"
            f"- Clientes iniciales: {data.clientes_iniciales}; crecimiento mensual: {formato_porcentaje(data.crecimiento_mensual)}; churn mensual: {tok('CHURN_MENSUAL')}\n"
            f"- Precio promedio: {tok('PRECIO_PROMEDIO')}; costo unitario: {tok('COSTO_UNITARIO')}; margen de contribución: {tok('MARGEN_CONTRIBUCION')}\n"
            f"- Gastos fijos mensuales: {tok('GASTOS_FIJOS_MENSUALES')}; inversión inicial: {tok('INVERSION_INICIAL')}; tasa de descuento: {tok('TASA_DESCUENTO')}\n\n"
            "## Proyección\n"
            f"- Ingresos año 1: {tok('INGRESOS_ANIO_1')}; ingresos año 5: {tok('INGRESOS_ANIO_5')}\n"
            f"- Utilidad neta año 5: {tok('UTILIDAD_NETA_ANIO_5')}\n"
            f"- Flujo de caja libre año 5: {tok('FLUJO_CAJA_ANIO_5')}\n"
            f"- Clientes al cierre del año 5: {tok('CLIENTES_ANIO_5')}\n\n"
            "## Indicadores de viabilidad\n"
            f"- VAN: {tok('VAN')}\n"
            f"- TIR: {tok('TIR')}\n"
            f"- Payback: {tok('PAYBACK')}; payback descontado: {tok('PAYBACK_DESCONTADO')}\n"
            f"- Punto de equilibrio: {tok('PUNTO_EQUILIBRIO_CLIENTES')} ({tok('PUNTO_EQUILIBRIO_INGRESOS')} mensuales), {tok('PUNTO_EQUILIBRIO_MES')}\n"
            f"- Valor terminal: {tok('VALOR_TERMINAL')}\n\n"
            f"## Advertencias del modelo\n{advertencias}"
        ),
        "riesgos_y_mitigacion": (
            f"## Principales riesgos y mitigación\n{riesgos}\n\n"
            "La gestión de riesgos debe revisarse en cada comité de seguimiento con indicadores tempranos "
            "y responsables asignados por hito."
        ),
        "uso_de_fondos": (
            f"## Destino del capital solicitado ({tok('CAPITAL_SOLICITADO')})\n{uso_fondos}\n\n"
            f"## Justificación\n{estrategia.justificacion_uso_fondos}"
        ),
        "hitos_y_hoja_de_ruta": (
            f"## Hoja de ruta\n{hitos}\n\n"
            "Cada hito debe traducirse en entregables verificables y métricas de seguimiento para los inversionistas."
        ),
        "conclusion": (
            f"{nombre} presenta una oportunidad de inversión en el sector {data.sector} con una propuesta clara: "
            f"{data.propuesta_valor.strip()}\n\n"
            f"El plan financiero proyecta un VAN de {tok('VAN')}, una TIR de {tok('TIR')} y un payback de "
            f"{tok('PAYBACK')}, con una solicitud de capital de {tok('CAPITAL_SOLICITADO')}. "
            "Los siguientes pasos son validar los supuestos de mercado con fuentes primarias, cerrar la ronda "
            "en los términos aquí planteados y ejecutar la hoja de ruta con disciplina financiera."
        ),
    }

    return [
        Capitulo(id=cid, titulo=titulo, contenido=contenidos[cid], orden=i, editable=True)
        for i, (cid, titulo) in enumerate(CAPITULOS_PLAN)
    ]


def _plantilla_pitch(data: ProjectInput, finanzas: FinanceResult, estrategia: StrategyResult) -> list[SlidePitch]:
    top_uso = sorted(finanzas.uso_fondos, key=lambda u: u.porcentaje, reverse=True)
    uso_puntos = [f"{u.categoria}: {u.porcentaje:.0f} %" for u in top_uso if u.porcentaje > 0][:4]
    slides = [
        SlidePitch(numero=1, titulo=data.nombre_proyecto, puntos=[data.propuesta_valor.strip()[:180], f"{data.sector} · {data.pais}"], notas="Portada: presenta el proyecto en una frase y el propósito de la ronda."),
        SlidePitch(numero=2, titulo="Problema", puntos=[data.problema.strip()[:220]], notas="Explica el dolor del cliente con evidencia cualitativa o cuantitativa."),
        SlidePitch(numero=3, titulo="Solución", puntos=[data.propuesta_valor.strip()[:220], (data.descripcion_producto.strip() or "Producto en evolución")[:200]], notas="Muestra la solución en acción y el estado del producto."),
        SlidePitch(numero=4, titulo="Mercado", puntos=[f"TAM: {tok('TAM')}", f"SAM: {tok('SAM')}", f"SOM: {tok('SOM')}"], notas="Explica el método de estimación y cita las fuentes de investigación."),
        SlidePitch(numero=5, titulo="Modelo de negocio", puntos=[f"Modelo: {MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio)}", f"Ticket promedio: {tok('PRECIO_PROMEDIO')}", f"LTV/CAC: {tok('LTV_CAC')}"], notas="Detalla cómo se cobra y por qué el modelo escala."),
        SlidePitch(numero=6, titulo="Tracción", puntos=[(data.traccion.strip() or "Primeras validaciones en curso")[:220], f"Clientes actuales: {data.clientes_actuales}"], notas="Presenta evidencia de avance: clientes, ingresos, alianzas o pilotos."),
        SlidePitch(numero=7, titulo="Competencia y ventaja", puntos=[estrategia.ventaja_competitiva[:220]], notas="Mapea competidores y explica el diferenciador defendible."),
        SlidePitch(numero=8, titulo="Estrategia y hoja de ruta", puntos=[h[:160] for h in estrategia.hitos[:4]], notas="Conecta los hitos con el uso de fondos."),
        SlidePitch(numero=9, titulo="Equipo", puntos=[f"{f.nombre} — {f.rol or 'Fundador'}" for f in data.fundadores[:4]] or ["Equipo fundador por presentar"], notas="Destaca experiencia relevante y por qué este equipo puede ejecutar."),
        SlidePitch(numero=10, titulo="Finanzas", puntos=[f"Ingresos año 5: {tok('INGRESOS_ANIO_5')}", f"VAN: {tok('VAN')}", f"TIR: {tok('TIR')}", f"Payback: {tok('PAYBACK')}"], notas="Resume las métricas clave del modelo determinista y aclara los supuestos."),
        SlidePitch(numero=11, titulo="El Ask", puntos=[f"Capital solicitado: {tok('CAPITAL_SOLICITADO')}", *uso_puntos], notas="Indica el monto, el destino de los fondos y los hitos que desbloquea."),
        SlidePitch(numero=12, titulo="Cierre", puntos=["Gracias", "Preguntas y siguientes pasos"], notas="Invita a la siguiente conversación y comparte el contacto."),
    ]
    return slides


# ---------------------------------------------------------------------------
# Ensamblaje + auditoría
# ---------------------------------------------------------------------------
def ensamblar_y_auditar(
    capitulos: list[Capitulo],
    pitch_deck: list[SlidePitch],
    placeholders: dict[str, str],
    finanzas: FinanceResult,
    *,
    titulo_plan: str,
    motor: str,
    modo_demo: bool,
    advertencia: str = "",
    notas_extra: list[str] | None = None,
) -> EditorialResult:
    """Sustituye marcadores por cifras canónicas, audita y devuelve el editorial."""
    total = 0
    sin_resolver: set[str] = set()

    caps_finales: list[Capitulo] = []
    for i, cap in enumerate(sorted(capitulos, key=lambda c: c.orden)):
        contenido, n, pendientes = _sustituir(cap.contenido, placeholders)
        titulo, n_t, pend_t = _sustituir(cap.titulo, placeholders)
        total += n + n_t
        sin_resolver |= pendientes | pend_t
        caps_finales.append(
            Capitulo(id=cap.id, titulo=titulo, contenido=contenido, orden=i, editable=cap.editable)
        )

    pitch_final: list[SlidePitch] = []
    for i, slide in enumerate(sorted(pitch_deck, key=lambda s: s.numero), start=1):
        titulo, n_t, pend_t = _sustituir(slide.titulo, placeholders)
        total += n_t
        sin_resolver |= pend_t
        puntos: list[str] = []
        for punto in slide.puntos:
            p, n_p, pend_p = _sustituir(punto, placeholders)
            total += n_p
            sin_resolver |= pend_p
            puntos.append(p)
        notas, n_n, pend_n = _sustituir(slide.notas, placeholders)
        total += n_n
        sin_resolver |= pend_n
        pitch_final.append(SlidePitch(numero=i, titulo=titulo, puntos=puntos, notas=notas))

    auditoria = _auditar_textos(
        caps_finales,
        pitch_final,
        finanzas,
        placeholders,
        cifras_verificadas=total,
        placeholders_sin_resolver=sorted(sin_resolver),
        notas_extra=notas_extra,
    )

    return EditorialResult(
        titulo_plan=titulo_plan,
        capitulos=caps_finales,
        pitch_deck=pitch_final,
        auditoria=auditoria,
        motor=motor,
        modo_demo=modo_demo,
        advertencia=advertencia,
        editado_por_humano=False,
    )


# ---------------------------------------------------------------------------
# LLM (Mistral)
# ---------------------------------------------------------------------------
class _CapituloLLM(BaseModel):
    id: str = ""
    titulo: str = ""
    contenido: str = ""


class _SlideLLM(BaseModel):
    numero: int | None = None
    titulo: str = ""
    puntos: list[str] = Field(default_factory=list)
    notas: str = ""


class _EditorialLLMOut(BaseModel):
    titulo_plan: str = ""
    capitulos: list[_CapituloLLM] = Field(default_factory=list)
    pitch_deck: list[_SlideLLM] = Field(default_factory=list)


def _prompt_mensajes(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
    estrategia: StrategyResult,
    placeholders: dict[str, str],
) -> list[dict[str, str]]:
    ids = "\n".join(f'- "{cid}" → {titulo}' for cid, titulo in CAPITULOS_PLAN)
    marcadores = json.dumps(placeholders, ensure_ascii=False)

    system = (
        "Eres el editor principal de una consultora financiera en Latinoamérica. Ensamblas el Plan de Negocio "
        "ejecutivo de un emprendedor que levanta capital, con tono profesional, claro y orientado a inversionistas. "
        "Responde EXCLUSIVAMENTE con un objeto JSON válido, sin texto adicional ni bloques de código, con esta forma:\n"
        '{"titulo_plan": "Plan de Negocio — <nombre>", '
        '"capitulos": [{"id": "...", "titulo": "...", "contenido": "markdown simple"}], '
        '"pitch_deck": [{"numero": 1, "titulo": "...", "puntos": ["..."], "notas": "..."}]}\n\n'
        "Capítulos obligatorios (usa exactamente estos id, en este orden):\n"
        f"{ids}\n\n"
        "REGLAS DE ORO (obligatorias):\n"
        "1. Para TODA cifra financiera usa los marcadores de la lista `marcadores_disponibles` tal cual "
        "(por ejemplo: «El VAN del proyecto es {{VAN}} y la TIR es {{TIR}}»). PROHIBIDO escribir montos, tasas o "
        "porcentajes financieros con dígitos propios (nada de '$1.200 millones', '32 %', '2,5 años').\n"
        "2. Para tamaño de mercado usa {{TAM}}, {{SAM}} y {{SOM}}. Solo puedes citar cifras de mercado que "
        "aparezcan textualmente en la investigación de mercado.\n"
        "3. `contenido`: 80 a 150 palabras por capítulo (resumen ejecutivo hasta 180). Markdown simple: párrafos "
        "separados por línea en blanco, subtítulos con '## ' y viñetas con '- '. Sin tablas markdown.\n"
        "4. `pitch_deck`: entre 10 y 12 slides (portada, problema, solución, mercado, producto, modelo de negocio, "
        "tracción, competencia/ventaja, estrategia, equipo, finanzas, el ask/cierre). Cada slide con 2 a 5 puntos "
        "cortos y una nota para el expositor.\n"
        "5. Español neutro de negocios, sin relleno, sin promesas no sustentadas. No inventes clientes, fuentes "
        "ni resultados. Si un dato no existe, redáctalo cualitativamente sin cifras.\n"
        "6. Si la investigación de mercado o la estrategia provienen de plantilla local (modo demo), no las "
        "presentes como hechos verificados: indica que requieren validación."
    )
    user = json.dumps(
        {
            "proyecto": {
                "nombre": data.nombre_proyecto,
                "sector": data.sector,
                "pais": data.pais,
                "ciudad": data.ciudad,
                "etapa": ETAPAS.get(data.etapa, data.etapa),
                "propuesta_valor": data.propuesta_valor,
                "problema": data.problema,
                "descripcion_producto": data.descripcion_producto,
                "modelo_negocio": MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio),
                "descripcion_modelo": data.descripcion_modelo,
                "clientes_actuales": data.clientes_actuales,
                "ingresos_mensuales_actuales": data.ingresos_mensuales_actuales,
                "traccion": data.traccion,
                "moneda": data.moneda,
                "fundadores": [f.model_dump() for f in data.fundadores],
            },
            "investigacion_mercado": mercado.model_dump(exclude={"motor", "advertencia"}),
            "estrategia": estrategia.model_dump(exclude={"motor", "advertencia"}),
            "cifras_financieras_canonicas": finanzas.formato,
            "advertencias_financieras": finanzas.advertencias,
            "uso_fondos": [u.model_dump() for u in finanzas.uso_fondos],
            "marcadores_disponibles": placeholders,
        },
        ensure_ascii=False,
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _normalizar_capitulos_llm(
    salida: _EditorialLLMOut,
    plantilla: list[Capitulo],
) -> list[Capitulo]:
    """Ordena y completa los capítulos del LLM con la plantilla canónica."""
    por_id: dict[str, _CapituloLLM] = {}
    for cap in salida.capitulos:
        cid = (cap.id or "").strip()
        if cid and cap.contenido.strip():
            por_id[cid] = cap

    resultado: list[Capitulo] = []
    for i, (cid, titulo) in enumerate(CAPITULOS_PLAN):
        candidato = por_id.get(cid)
        if candidato is not None and len(candidato.contenido.strip()) >= 60:
            contenido = candidato.contenido.strip()
        else:
            contenido = next(c.contenido for c in plantilla if c.id == cid)
        resultado.append(Capitulo(id=cid, titulo=titulo, contenido=contenido, orden=i))
    return resultado


def _normalizar_pitch_llm(
    salida: _EditorialLLMOut, plantilla: list[SlidePitch]
) -> list[SlidePitch]:
    slides: list[SlidePitch] = []
    for i, s in enumerate(salida.pitch_deck, start=1):
        titulo = s.titulo.strip()
        puntos = [p.strip() for p in s.puntos if p and p.strip()][:6]
        if not titulo or not puntos:
            continue
        slides.append(SlidePitch(numero=i, titulo=titulo, puntos=puntos, notas=s.notas.strip()))
    if len(slides) < 6:
        return plantilla
    return slides[:14]


def generar_editorial(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
    estrategia: StrategyResult,
    deadline: float | None = None,
) -> EditorialResult:
    """Redacta capítulos y pitch deck, sustituye cifras canónicas y audita."""
    settings = get_settings()
    placeholders = construir_placeholders(data, finanzas, mercado)
    plantilla = _plantilla_capitulos(data, finanzas, mercado, estrategia)
    pitch_plantilla = _plantilla_pitch(data, finanzas, estrategia)
    titulo_plan = f"Plan de Negocio — {data.nombre_proyecto}"

    notas_extra: list[str] = []
    if mercado.fuentes:
        notas_extra.append(
            "Las cifras de mercado provienen de la investigación con fuentes externas; verifica los enlaces antes de publicar."
        )
    if mercado.modo_demo:
        notas_extra.append(
            "La investigación de mercado se generó sin búsqueda web (modo demo); no contiene datos de mercado verificados."
        )

    if not settings.available_candidates_for("writer_auditor"):
        return ensamblar_y_auditar(
            plantilla,
            pitch_plantilla,
            placeholders,
            finanzas,
            titulo_plan=titulo_plan,
            motor="plantilla local",
            modo_demo=True,
            advertencia="Modo demostración: MISTRAL_API_KEY no configurada; capítulos redactados con plantilla local y cifras del motor Python.",
            notas_extra=notas_extra,
        )

    llm: LLMResult | None = call_llm(
        "writer_auditor",
        _prompt_mensajes(data, finanzas, mercado, estrategia, placeholders),
        temperature=0.35,
        max_tokens=4200,
        json_mode=True,
        deadline=deadline,
    )
    if llm is None:
        editorial = ensamblar_y_auditar(
            plantilla,
            pitch_plantilla,
            placeholders,
            finanzas,
            titulo_plan=titulo_plan,
            motor="plantilla local (respaldo)",
            modo_demo=True,
            advertencia="No se pudo completar la redacción con Mistral; se usó la plantilla local de respaldo.",
            notas_extra=notas_extra,
        )
        return editorial

    try:
        crudo = parse_json_response(llm.text)
        salida = _EditorialLLMOut.model_validate(crudo)
        capitulos = _normalizar_capitulos_llm(salida, plantilla)
        pitch = _normalizar_pitch_llm(salida, pitch_plantilla)
        if not salida.capitulos:
            raise ValueError("La respuesta no incluyó capítulos.")
    except (ValueError, ValidationError) as exc:
        return ensamblar_y_auditar(
            plantilla,
            pitch_plantilla,
            placeholders,
            finanzas,
            titulo_plan=titulo_plan,
            motor=f"{llm.model} (respuesta inválida)",
            modo_demo=True,
            advertencia=f"La respuesta del redactor no tuvo el formato esperado ({type(exc).__name__}); se usó la plantilla local.",
            notas_extra=notas_extra,
        )

    if llm.used_fallback:
        notas_extra.append(f"Se usó el modelo de respaldo {llm.model} para la redacción.")

    return ensamblar_y_auditar(
        capitulos,
        pitch,
        placeholders,
        finanzas,
        titulo_plan=(salida.titulo_plan.strip() or titulo_plan) if "{{" not in salida.titulo_plan else titulo_plan,
        motor=llm.model,
        modo_demo=False,
        advertencia="",
        notas_extra=notas_extra,
    )
