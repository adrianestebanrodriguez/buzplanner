"""Agente 4 — Razonamiento estratégico (NVIDIA Build: Llama 3.3 70B / DeepSeek-R1).

Redacta tesis de inversión, ventaja competitiva (moat), análisis de riesgos,
justificación del uso de fondos, hitos y FODA a partir del formulario, la
investigación de mercado y las cifras canónicas de Python.

Todas las cifras que aparecen en la salida provienen del JSON del motor
financiero (`FinanceResult.formato`); el modelo tiene prohibido calcular.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.agents.router import LLMResult, call_llm, parse_json_response
from app.config import get_settings
from app.schemas.input_schema import ETAPAS, MODELOS_NEGOCIO, ProjectInput
from app.schemas.output_schema import (
    FinanceResult,
    MarketResearchResult,
    Riesgo,
    StrategyResult,
)

_FODA_KEYS = ("fortalezas", "debilidades", "oportunidades", "amenazas")


def _fmt(finanzas: FinanceResult) -> dict[str, str]:
    """Cifras canónicas con claves en MAYÚSCULAS (mismo formato que los marcadores)."""
    return {k.upper(): v for k, v in finanzas.formato.items()}


def _estrategia_plantilla(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
    motivo: str = "",
) -> StrategyResult:
    f = _fmt(finanzas)
    nombre = data.nombre_proyecto
    etapa = ETAPAS.get(data.etapa, data.etapa).lower()
    modelo = MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio).lower()
    uso = sorted(finanzas.uso_fondos, key=lambda u: u.porcentaje, reverse=True)
    uso_txt = "; ".join(f"{u.porcentaje:.0f} % en {u.categoria.lower()}" for u in uso if u.porcentaje > 0)
    principales = [u.categoria.lower() for u in uso if u.porcentaje > 0][:3]

    tesis = (
        f"{nombre} atiende un problema concreto del sector {data.sector} en {data.pais}: {data.problema.strip()} "
        f"Su propuesta —{data.propuesta_valor.strip()}— se monetiza con un modelo {modelo} en etapa {etapa}. "
        f"El plan financiero proyecta ingresos por {f['INGRESOS_ANIO_5']} en el año 5, un VAN de {f['VAN']} "
        f"con tasa de descuento de {f['TASA_DESCUENTO']}, TIR de {f['TIR']} y payback de {f['PAYBACK']}. "
        f"Para ejecutarlo, la compañía solicita {f['CAPITAL_SOLICITADO']}."
    )

    moat = (
        f"La hipótesis de ventaja competitiva de {nombre} se apoya en tres fuentes a validar: "
        f"(1) especialización sectorial y datos propietarios derivados de la operación ({data.sector}); "
        "(2) costos de cambio para el cliente al integrar la solución en su operación diaria; y "
        "(3) eficiencia de adquisición medida por la relación LTV/CAC de "
        f"{f.get('LTV_CAC', 'N/D')}. El diferenciador declarado frente al mercado es: "
        f"{data.propuesta_valor.strip()}"
    )

    riesgos = [
        Riesgo(
            riesgo="Adopción comercial más lenta que la proyectada",
            impacto="alto",
            mitigacion=(
                "Validar disposición a pagar con pilotos pagos, concentrar el esfuerzo comercial en el segmento "
                f"inicial y usar {f['GASTOS_FIJOS_MENSUALES']} mensuales de gastos fijos como base de control presupuestal."
            ),
        ),
        Riesgo(
            riesgo="Insuficiencia de capital para ejecutar el plan",
            impacto="alto",
            mitigacion=(
                f"El capital solicitado asciende a {f['CAPITAL_SOLICITADO']} frente a una inversión inicial de "
                f"{f['INVERSION_INICIAL']}. Priorizar el uso de fondos en {', '.join(principales[:2])} y definir "
                "hitos de desembolso o tramos de ronda."
            ),
        ),
        Riesgo(
            riesgo=f"Cambios regulatorios o tributarios en {data.pais}",
            impacto="medio",
            mitigacion="Asesoría legal permanente, monitoreo normativo y cláusulas de ajuste de precios en contratos.",
        ),
        Riesgo(
            riesgo="Competencia de actores consolidados o sustitutos informales",
            impacto="medio",
            mitigacion=(
                "Profundizar el nicho inicial, documentar resultados de clientes y proteger los datos y procesos "
                "propios como activo diferenciador."
            ),
        ),
    ]

    justificacion = (
        f"El uso de fondos prioriza {', '.join(principales)}: {uso_txt}. Esta asignación es coherente con la etapa "
        f"{etapa} del proyecto y con la necesidad de sostener la operación mientras se alcanza el punto de equilibrio "
        f"({f['PUNTO_EQUILIBRIO_CLIENTES']}, estimado para {f['PUNTO_EQUILIBRIO_MES']})."
    )

    hitos = [
        f"Cerrar la ronda por {f['CAPITAL_SOLICITADO']} con los hitos y el uso de fondos definidos en este plan.",
        "Consolidar el producto y la operación con el presupuesto asignado a producto, tecnología y equipo.",
        f"Alcanzar el punto de equilibrio operativo ({f['PUNTO_EQUILIBRIO_CLIENTES']}) según la proyección ({f['PUNTO_EQUILIBRIO_MES']}).",
        f"Llegar a {f['CLIENTES_ANIO_5']} al cierre del año 5 con ingresos de {f['INGRESOS_ANIO_5']}.",
        "Preparar la siguiente ronda o alternativa de financiamiento con métricas auditadas y equipo consolidado.",
    ]

    foda = {
        "fortalezas": [
            f"Propuesta de valor enfocada en un problema específico del sector {data.sector}.",
            f"Modelo de negocio {modelo} con margen de contribución de {f['MARGEN_CONTRIBUCION']}.",
            f"Equipo fundador con {len(data.fundadores) or 'perfil por documentar en'} rol(es) definido(s) en el plan.",
        ],
        "debilidades": [
            f"Etapa {etapa} con evidencia de tracción por fortalecer: {data.traccion.strip() or 'sin tracción registrada'}.",
            "Dependencia de ejecución comercial y de la capacidad de contratación con el capital levantado.",
            "Historial financiero limitado para acceder a financiamiento bancario tradicional.",
        ],
        "oportunidades": [
            f"Digitalización de empresas del segmento objetivo en {data.pais} y la región.",
            f"Interés de inversionistas y convocatorias en soluciones de {data.sector}.",
            "Posibilidad de expandir el modelo a otros segmentos o países de Latinoamérica tras validar el mercado inicial.",
        ],
        "amenazas": [
            "Entrada de competidores con mayor capital o canales de distribución establecidos.",
            "Desaceleración económica que retrase decisiones de compra de los clientes.",
            "Endurecimiento regulatorio o cambios tributarios que afecten precios o costos.",
        ],
    }

    return StrategyResult(
        tesis_inversion=tesis,
        ventaja_competitiva=moat,
        analisis_riesgos=riesgos,
        justificacion_uso_fondos=justificacion,
        hitos=hitos,
        foda=foda,
        motor="plantilla local",
        modo_demo=True,
        advertencia=motivo,
    )


def _normalizar_foda(foda: Any) -> dict[str, list[str]]:
    salida: dict[str, list[str]] = {k: [] for k in _FODA_KEYS}
    if not isinstance(foda, dict):
        return salida
    alias = {
        "f": "fortalezas",
        "d": "debilidades",
        "o": "oportunidades",
        "a": "amenazas",
        "strengths": "fortalezas",
        "weaknesses": "debilidades",
        "opportunities": "oportunidades",
        "threats": "amenazas",
    }
    for clave, valor in foda.items():
        destino = alias.get(str(clave).strip().lower(), str(clave).strip().lower())
        if destino not in salida:
            continue
        if isinstance(valor, str):
            valor = [valor]
        if isinstance(valor, list):
            salida[destino] = [str(v).strip() for v in valor if str(v).strip()][:6]
    return salida


def _normalizar_crudo(crudo: dict[str, Any]) -> dict[str, Any]:
    riesgos: list[dict[str, str]] = []
    for item in crudo.get("analisis_riesgos") or []:
        if isinstance(item, str):
            riesgos.append({"riesgo": item, "impacto": "medio", "mitigacion": ""})
        elif isinstance(item, dict):
            impacto = str(item.get("impacto", "medio")).strip().lower()
            if impacto not in ("alto", "medio", "bajo"):
                impacto = "medio"
            riesgos.append(
                {
                    "riesgo": str(item.get("riesgo", "")).strip(),
                    "impacto": impacto,
                    "mitigacion": str(item.get("mitigacion", "")).strip(),
                }
            )
    hitos_raw = crudo.get("hitos")
    hitos = [str(h).strip() for h in hitos_raw] if isinstance(hitos_raw, list) else ([str(hitos_raw)] if hitos_raw else [])
    return {
        "tesis_inversion": str(crudo.get("tesis_inversion", "")).strip(),
        "ventaja_competitiva": str(crudo.get("ventaja_competitiva", "")).strip(),
        "analisis_riesgos": [r for r in riesgos if r["riesgo"]][:8],
        "justificacion_uso_fondos": str(crudo.get("justificacion_uso_fondos", "")).strip(),
        "hitos": [h for h in hitos if h][:8],
        "foda": _normalizar_foda(crudo.get("foda")),
    }


def _prompt_mensajes(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
) -> list[dict[str, str]]:
    system = (
        "Eres un socio de un fondo de venture capital en Colombia y Latinoamérica. Redactas el razonamiento "
        "estratégico de un plan de negocio para levantar capital. Responde EXCLUSIVAMENTE con un objeto JSON válido, "
        "sin texto adicional ni bloques de código, con esta estructura exacta:\n"
        "{\n"
        '  "tesis_inversion": "2 a 4 frases: por qué esta oportunidad merece inversión",\n'
        '  "ventaja_competitiva": "2 a 4 frases sobre el moat o ventaja defendible (hipótesis a validar)",\n'
        '  "analisis_riesgos": [{"riesgo": "...", "impacto": "alto|medio|bajo", "mitigacion": "..."}],\n'
        '  "justificacion_uso_fondos": "2 a 3 frases que conecten el uso de fondos con la etapa y los hitos",\n'
        '  "hitos": ["5 a 6 hitos verificables a 5 años"],\n'
        '  "foda": {"fortalezas": ["..."], "debilidades": ["..."], "oportunidades": ["..."], "amenazas": ["..."]}\n'
        "}\n\n"
        "Reglas obligatorias:\n"
        "- Escribe en español con tono ejecutivo, directo y sin adjetivos vacíos.\n"
        "- NO calcules ni inventes cifras financieras. Usa EXCLUSIVAMENTE las cifras de `cifras_canonicas` "
        "(VAN, TIR, payback, márgenes, ingresos, capital solicitado, uso de fondos, etc.) y cítalas tal cual.\n"
        "- Las cifras de mercado solo pueden mencionarse si aparecen en `investigacion_mercado`; si son 'Por estimar', "
        "no las presentes como hechos.\n"
        "- Cada riesgo debe tener una mitigación concreta y accionable. Máximo 6 riesgos.\n"
        "- Incluye exactamente las cuatro claves de FODA con 3 ítems cada una."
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
                "modelo_descripcion": data.descripcion_modelo,
                "traccion": data.traccion,
                "clientes_actuales": data.clientes_actuales,
                "fundadores": [f.model_dump() for f in data.fundadores],
                "uso_fondos": [u.model_dump() for u in finanzas.uso_fondos],
            },
            "cifras_canonicas": finanzas.formato,
            "advertencias_financieras": finanzas.advertencias,
            "investigacion_mercado": {
                "resumen": mercado.resumen_ejecutivo,
                "tam": mercado.tam.model_dump(),
                "sam": mercado.sam.model_dump(),
                "som": mercado.som.model_dump(),
                "tendencias": mercado.tendencias,
                "competidores": [c.model_dump() for c in mercado.competidores],
                "marco_regulatorio": mercado.marco_regulatorio,
                "nivel_confianza": mercado.nivel_confianza,
                "modo_demo": mercado.modo_demo,
            },
        },
        ensure_ascii=False,
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def analizar_estrategia(
    data: ProjectInput,
    finanzas: FinanceResult,
    mercado: MarketResearchResult,
    deadline: float | None = None,
) -> StrategyResult:
    """Genera tesis de inversión, moat, riesgos, hitos y FODA."""
    settings = get_settings()
    if not settings.available_candidates_for("strategist"):
        return _estrategia_plantilla(
            data,
            finanzas,
            mercado,
            motivo="Modo demostración: NVIDIA_NIM_API_KEY no configurada; estrategia redactada con plantilla local.",
        )

    llm: LLMResult | None = call_llm(
        "strategist",
        _prompt_mensajes(data, finanzas, mercado),
        temperature=0.3,
        max_tokens=1800,
        json_mode=True,
        deadline=deadline,
    )
    if llm is None:
        return _estrategia_plantilla(
            data,
            finanzas,
            mercado,
            motivo="No se pudo completar la estrategia con NVIDIA Build; se usó la plantilla local de respaldo.",
        )

    try:
        crudo = parse_json_response(llm.text)
        datos = _normalizar_crudo(crudo)
        resultado = StrategyResult.model_validate({**datos, "motor": llm.model, "modo_demo": False})
        if not resultado.tesis_inversion or not resultado.ventaja_competitiva:
            raise ValueError("La estrategia no incluyó tesis o ventaja competitiva.")
    except (ValueError, ValidationError) as exc:
        plantilla = _estrategia_plantilla(
            data,
            finanzas,
            mercado,
            motivo=f"La respuesta del estratega no tuvo el formato esperado ({type(exc).__name__}); se usó la plantilla local.",
        )
        plantilla.motor = f"{llm.model} (respuesta inválida)"
        return plantilla

    # Completar secciones vacías con la plantilla para no dejar huecos en el plan
    plantilla = _estrategia_plantilla(data, finanzas, mercado)
    if not resultado.analisis_riesgos:
        resultado.analisis_riesgos = plantilla.analisis_riesgos
    if not resultado.justificacion_uso_fondos:
        resultado.justificacion_uso_fondos = plantilla.justificacion_uso_fondos
    if not resultado.hitos:
        resultado.hitos = plantilla.hitos
    if not any(resultado.foda.values()):
        resultado.foda = plantilla.foda
    if llm.used_fallback:
        resultado.advertencia = f"Se usó el modelo de respaldo {llm.model}."
    return resultado
