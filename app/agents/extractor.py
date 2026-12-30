"""Agente 1 — Ingesta y validación (Mistral principal, Qwen como fallback).

Valida el formulario del emprendedor contra `ProjectInput`, detecta vacíos
críticos y genera un diagnóstico estructurado. Si no hay proveedor LLM
disponible (modo demo) o la llamada falla, usa reglas deterministas.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.agents.router import LLMResult, call_llm, parse_json_response
from app.config import get_settings
from app.finance.calculator import formato_moneda, formato_porcentaje
from app.schemas.input_schema import ETAPAS, MODELOS_NEGOCIO, ProjectInput, USO_FONDOS_CATEGORIAS
from app.schemas.output_schema import DatoFaltante, ExtractionResult

SECTORES_SUGERIDOS = [
    "AgTech",
    "Fintech",
    "EdTech",
    "HealthTech",
    "Retail / E-commerce",
    "SaaS B2B",
    "Servicios profesionales",
    "Alimentos y bebidas",
    "Logística",
    "Turismo",
    "Energía",
    "Manufactura",
]


class _ExtractorLLMOut(BaseModel):
    resumen: str = ""
    sector_detectado: str = ""
    alertas_adicionales: list[str] = Field(default_factory=list)
    datos_faltantes: list[DatoFaltante] = Field(default_factory=list)


def _evaluar_reglas(data: ProjectInput) -> ExtractionResult:
    faltantes: list[DatoFaltante] = []
    alertas: list[str] = []

    precio = float(data.precio_promedio)
    costo = float(data.costo_unitario)
    contribucion = precio - costo
    margen_pct = (contribucion / precio * 100.0) if precio > 0 else 0.0

    # --- Completitud cualitativa ---------------------------------------
    if len(data.descripcion_producto.strip()) < 30:
        faltantes.append(
            DatoFaltante(
                campo="descripcion_producto",
                descripcion="Describe el producto o servicio con más detalle (mínimo 30 caracteres).",
                severidad="advertencia",
            )
        )
    if len(data.descripcion_modelo.strip()) < 20:
        faltantes.append(
            DatoFaltante(
                campo="descripcion_modelo",
                descripcion="Explica cómo ganas dinero: fuentes de ingreso, precios y recurrencia.",
                severidad="advertencia",
            )
        )
    if not data.traccion.strip():
        faltantes.append(
            DatoFaltante(
                campo="traccion",
                descripcion="Aún no registras evidencia de tracción (clientes, pilotos, alianzas o carta de intención).",
                severidad="advertencia",
            )
        )
    if not data.fundadores:
        faltantes.append(
            DatoFaltante(
                campo="fundadores",
                descripcion="Agrega al menos un fundador con su rol y experiencia relevante.",
                severidad="advertencia",
            )
        )
    elif all(not f.rol.strip() for f in data.fundadores):
        faltantes.append(
            DatoFaltante(
                campo="fundadores.rol",
                descripcion="Indica el rol de cada fundador dentro del equipo.",
                severidad="advertencia",
            )
        )
    if data.clientes_actuales == 0:
        faltantes.append(
            DatoFaltante(
                campo="clientes_actuales",
                descripcion="No registras clientes actuales; si el proyecto es pre-revenue, descríbelo en la tracción.",
                severidad="advertencia",
            )
        )

    # --- Coherencia financiera -----------------------------------------
    if contribucion <= 0:
        faltantes.append(
            DatoFaltante(
                campo="costo_unitario",
                descripcion=(
                    f"El costo unitario ({formato_moneda(costo, data.moneda)}) es mayor o igual al precio promedio "
                    f"({formato_moneda(precio, data.moneda)}): el margen de contribución es {formato_porcentaje(margen_pct)}."
                ),
                severidad="critico",
            )
        )
    if data.capital_solicitado < data.inversion_inicial:
        faltantes.append(
            DatoFaltante(
                campo="capital_solicitado",
                descripcion=(
                    f"El capital solicitado ({formato_moneda(data.capital_solicitado, data.moneda)}) no cubre la "
                    f"inversión inicial ({formato_moneda(data.inversion_inicial, data.moneda)})."
                ),
                severidad="critico",
            )
        )
    if data.churn_mensual > 0 and data.churn_mensual >= data.crecimiento_mensual:
        alertas.append(
            "El churn mensual iguala o supera el crecimiento mensual: la base de clientes no crecerá."
        )
    if data.cac > 0 and contribucion > 0:
        vida = 1.0 / (data.churn_mensual / 100.0) if data.churn_mensual > 0 else 60.0
        ltv = contribucion * vida
        if data.cac > ltv:
            alertas.append(
                f"El CAC ({formato_moneda(data.cac, data.moneda)}) supera el LTV estimado "
                f"({formato_moneda(ltv, data.moneda)}): revisa la economía unitaria."
            )
    if data.capital_solicitado > data.inversion_inicial * 1.05 and data.inversion_inicial > 0:
        alertas.append(
            "El capital solicitado supera la inversión inicial; el excedente debe explicarse como capital de trabajo "
            "en el uso de fondos."
        )
    if data.tasa_descuento <= 5:
        alertas.append("La tasa de descuento es muy baja para un emprendimiento en etapa temprana (se sugiere 20–35 %).")

    criticos = sum(1 for f in faltantes if f.severidad == "critico")
    advertencias = sum(1 for f in faltantes if f.severidad == "advertencia") + len(alertas)
    calidad = max(10, 100 - criticos * 15 - advertencias * 5)
    valido = criticos == 0

    categoria_principal = max(USO_FONDOS_CATEGORIAS, key=lambda k: getattr(data.uso_fondos, k))
    ubicacion = ", ".join(p for p in [data.ciudad.strip(), data.pais.strip()] if p)
    resumen = (
        f"{data.nombre_proyecto} es un proyecto del sector {data.sector} en etapa "
        f"{ETAPAS.get(data.etapa, data.etapa).lower()} con sede en {ubicacion}. "
        f"Opera con un modelo de {MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio).lower()}, "
        f"ticket promedio de {formato_moneda(precio, data.moneda)} y margen de contribución de "
        f"{formato_porcentaje(margen_pct)}. Solicita {formato_moneda(data.capital_solicitado, data.moneda)} "
        f"y destina la mayor parte ({getattr(data.uso_fondos, categoria_principal):.0f} %) "
        f"a {USO_FONDOS_CATEGORIAS[categoria_principal].lower()}."
    )

    return ExtractionResult(
        valido=valido,
        calidad_datos=int(calidad),
        resumen=resumen,
        sector_detectado=data.sector,
        datos_faltantes=faltantes,
        alertas=alertas,
        motor="reglas deterministas",
        modo_demo=True,
    )


def _prompt_mensajes(data: ProjectInput, base: ExtractionResult) -> list[dict[str, str]]:
    system = (
        "Eres un analista de inversión senior en Colombia y Latinoamérica. Tu tarea es diagnosticar la calidad "
        "de la información de un emprendedor que busca levantar capital. NO inventes cifras financieras ni "
        "modifiques los datos del emprendedor: solo resume, clasifica el sector y detecta vacíos o incoherencias. "
        "Responde EXCLUSIVAMENTE con un objeto JSON válido, sin texto adicional, con esta forma exacta:\n"
        '{"resumen": "hasta 90 palabras en español", '
        '"sector_detectado": "sector normalizado (ej. AgTech, Fintech, SaaS B2B)", '
        '"alertas_adicionales": ["máximo 4 alertas breves"], '
        '"datos_faltantes": [{"campo": "nombre_campo", "descripcion": "qué falta y cómo completarlo", '
        '"severidad": "critico|advertencia"}]}\n'
        f"Sectores de referencia: {', '.join(SECTORES_SUGERIDOS)}."
    )
    user = json.dumps(
        {
            "datos_del_proyecto": data.model_dump(),
            "evaluacion_preliminar_reglas": {
                "resumen": base.resumen,
                "alertas": base.alertas,
                "datos_faltantes": [f.model_dump() for f in base.datos_faltantes],
            },
        },
        ensure_ascii=False,
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def extraer_datos(data: ProjectInput, deadline: float | None = None) -> ExtractionResult:
    """Valida, estructura y diagnostica la información del emprendedor."""
    settings = get_settings()
    base = _evaluar_reglas(data)

    if not settings.available_candidates_for("extractor"):
        return base

    resultado: LLMResult | None = call_llm(
        "extractor",
        _prompt_mensajes(data, base),
        temperature=0.1,
        max_tokens=1600,
        json_mode=True,
        deadline=deadline,
    )
    if resultado is None:
        base.motor = "reglas deterministas (LLM no disponible)"
        return base

    try:
        crudo: dict[str, Any] = parse_json_response(resultado.text)
        salida = _ExtractorLLMOut.model_validate(crudo)
    except (ValueError, ValidationError) as exc:
        base.motor = f"reglas deterministas (respuesta LLM inválida: {type(exc).__name__})"
        base.alertas.append("La respuesta del modelo extractor no tuvo el formato esperado; se usó la validación por reglas.")
        return base

    alertas = list(dict.fromkeys([*base.alertas, *[a.strip() for a in salida.alertas_adicionales if a.strip()]]))
    faltantes = list(base.datos_faltantes)
    campos_existentes = {f.campo for f in faltantes}
    for faltante in salida.datos_faltantes[:6]:
        if faltante.campo not in campos_existentes and faltante.descripcion.strip():
            faltantes.append(faltante)

    return ExtractionResult(
        valido=base.valido,
        calidad_datos=base.calidad_datos,
        resumen=salida.resumen.strip() or base.resumen,
        sector_detectado=salida.sector_detectado.strip() or data.sector,
        datos_faltantes=faltantes,
        alertas=alertas,
        motor=resultado.model,
        modo_demo=False,
    )
