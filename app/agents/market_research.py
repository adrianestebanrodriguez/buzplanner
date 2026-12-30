"""Agente 2 — Investigación de mercado (Google Gemini + Search Grounding).

Usa `web_search_options={}` con LiteLLM, que para Gemini se traduce en la
herramienta `googleSearch` (búsqueda web en tiempo real). Las citas que
devuelve el proveedor (`annotations` con `url_citation`) se incorporan a
`fuentes` junto con las que el modelo reporte en el JSON.

Sin GEMINI_API_KEY (modo demo) devuelve una plantilla honesta que indica
explícitamente que no hubo búsqueda web y qué se debe validar.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from app.agents.router import LLMResult, call_llm, parse_json_response
from app.config import get_settings
from app.schemas.input_schema import ETAPAS, MODELOS_NEGOCIO, ProjectInput
from app.schemas.output_schema import (
    Competidor,
    ExtractionResult,
    Fuente,
    MarketResearchResult,
    TamSamSom,
)

_SCHEMA_AYUDA = """{
  "resumen_ejecutivo": "síntesis del mercado y la oportunidad (máx. 120 palabras)",
  "tam": {"valor": "ej. USD 2.400 M", "descripcion": "qué mide", "metodo": "cómo se estimó (top-down/bottom-up) con fuente"},
  "sam": {"valor": "...", "descripcion": "...", "metodo": "..."},
  "som": {"valor": "...", "descripcion": "...", "metodo": "..."},
  "tendencias": ["3 a 5 tendencias relevantes con sustento"],
  "competidores": [{"nombre": "...", "descripcion": "qué hace y para quién", "diferenciador": "diferenciación frente al proyecto"}],
  "marco_regulatorio": ["normas, entidades o requisitos aplicables en el país"],
  "fuentes": [{"titulo": "...", "url": "https://...", "tipo": "web|informe|estadistica|regulacion"}],
  "nivel_confianza": "alto|medio|bajo",
  "supuestos": ["vacíos de información o supuestos usados"]
}"""


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, str):
        return valor.strip()
    return str(valor)


def _lista_textos(valor: Any, max_items: int = 8) -> list[str]:
    if isinstance(valor, str):
        return [valor.strip()] if valor.strip() else []
    if isinstance(valor, list):
        salida = [_texto(v) for v in valor if _texto(v)]
        return salida[:max_items]
    return []


def _lista_dicts(valor: Any) -> list[dict[str, Any]]:
    if isinstance(valor, dict):
        return [valor]
    if isinstance(valor, list):
        return [v for v in valor if isinstance(v, dict)]
    return []


def _normalizar_tms(valor: Any) -> dict[str, str]:
    if isinstance(valor, str):
        return {"valor": valor.strip(), "descripcion": "", "metodo": ""}
    if isinstance(valor, dict):
        return {
            "valor": _texto(valor.get("valor")) or "Por estimar",
            "descripcion": _texto(valor.get("descripcion")),
            "metodo": _texto(valor.get("metodo")),
        }
    return {"valor": "Por estimar", "descripcion": "", "metodo": ""}


def _normalizar_crudo(crudo: dict[str, Any]) -> dict[str, Any]:
    """Tolera variaciones menores del LLM antes de validar con Pydantic."""
    fuentes: list[dict[str, str]] = []
    for item in _lista_dicts(crudo.get("fuentes")):
        url = _texto(item.get("url"))
        if url and not url.lower().startswith(("http://", "https://")):
            continue
        titulo = _texto(item.get("titulo")) or url
        if not titulo:
            continue
        fuentes.append({"titulo": titulo, "url": url, "tipo": _texto(item.get("tipo")) or "web"})

    competidores: list[dict[str, str]] = []
    for item in _lista_dicts(crudo.get("competidores"))[:8]:
        nombre = _texto(item.get("nombre")) or _texto(item.get("name"))
        if not nombre:
            continue
        competidores.append(
            {
                "nombre": nombre,
                "descripcion": _texto(item.get("descripcion")),
                "diferenciador": _texto(item.get("diferenciador")),
            }
        )

    confianza = _texto(crudo.get("nivel_confianza")).lower()
    if confianza not in ("alto", "medio", "bajo"):
        confianza = "medio"

    return {
        "resumen_ejecutivo": _texto(crudo.get("resumen_ejecutivo")),
        "tam": _normalizar_tms(crudo.get("tam")),
        "sam": _normalizar_tms(crudo.get("sam")),
        "som": _normalizar_tms(crudo.get("som")),
        "tendencias": _lista_textos(crudo.get("tendencias"), 5),
        "competidores": competidores,
        "marco_regulatorio": _lista_textos(crudo.get("marco_regulatorio"), 6),
        "fuentes": fuentes[:12],
        "nivel_confianza": confianza,
        "supuestos": _lista_textos(crudo.get("supuestos"), 6),
    }


def _investigacion_plantilla(data: ProjectInput, motivo: str) -> MarketResearchResult:
    sector = data.sector
    pais = data.pais
    ubicacion = f"{data.ciudad}, {pais}" if data.ciudad else pais
    modelo = MODELOS_NEGOCIO.get(data.modelo_negocio, data.modelo_negocio).lower()
    etapa = ETAPAS.get(data.etapa, data.etapa).lower()

    return MarketResearchResult(
        resumen_ejecutivo=(
            f"No se ejecutó búsqueda web en tiempo real para el sector {sector} en {ubicacion}. "
            "Este apartado debe completarse con investigación primaria y secundaria antes de presentar el plan "
            "a inversionistas: tamaño de mercado (TAM/SAM/SOM), competidores locales, tendencias y normativa vigente. "
            f"El proyecto se encuentra en etapa {etapa} y opera con un modelo {modelo}."
        ),
        tam=TamSamSom(
            valor="Por estimar con fuentes primarias",
            descripcion=(
                f"Gasto anual total del segmento objetivo en {pais} relacionado con la propuesta de valor: "
                f"{data.propuesta_valor[:220]}"
            ),
            metodo="Pendiente: construir estimación top-down (informes sectoriales) y bottom-up (número de clientes potenciales × ticket anual).",
        ),
        sam=TamSamSom(
            valor="Por estimar con fuentes primarias",
            descripcion=(
                f"Porción atendible del mercado para un modelo {modelo} en {ubicacion}, considerando cobertura "
                "geográfica, canal de venta y capacidad operativa de la empresa."
            ),
            metodo="Pendiente: filtrar el TAM por geografía, segmento y canal; documentar cada supuesto.",
        ),
        som=TamSamSom(
            valor="Por estimar con fuentes primarias",
            descripcion=(
                "Participación alcanzable en el horizonte de 5 años según la proyección de clientes y ticket promedio "
                "del plan financiero."
            ),
            metodo="Pendiente: derivar del plan de crecimiento de clientes y contrastar con la capacidad de ejecución.",
        ),
        tendencias=[
            "Digitalización y formalización de pymes y emprendimientos en América Latina.",
            "Compradores e inversionistas exigen cada vez más métricas verificables y trazabilidad.",
            "Adopción creciente de herramientas en la nube con modelos de suscripción en la región.",
        ],
        competidores=[
            Competidor(
                nombre="Análisis competitivo pendiente",
                descripcion="No se consultaron competidores en fuentes públicas en este modo de ejecución.",
                diferenciador=f"Documentar al menos 3 competidores directos e indirectos en {pais} y contrastar con la propuesta.",
            )
        ],
        marco_regulatorio=[
            f"Verificar requisitos de constitución y funcionamiento para el sector {sector} en {pais}.",
            "Revisar obligaciones de protección de datos personales aplicables a clientes y usuarios.",
            "Validar obligaciones tributarias, laborales y sectoriales según el modelo de negocio.",
        ],
        fuentes=[],
        nivel_confianza="bajo",
        supuestos=[
            "Resultado generado sin búsqueda web (Search Grounding); requiere validación con fuentes oficiales.",
            "Las cifras de mercado no están incluidas en esta versión y no deben citarse como datos verificados.",
        ],
        motor="plantilla local",
        modo_demo=True,
        advertencia=motivo,
    )


def _prompt_mensajes(data: ProjectInput, extraccion: ExtractionResult | None) -> list[dict[str, str]]:
    system = (
        "Eres un analista senior de investigación de mercados para Colombia y América Latina. "
        "Tienes habilitada la búsqueda web de Google: úsala para fundamentar tus respuestas con datos reales, "
        "recientes y verificables. Responde EXCLUSIVAMENTE con un objeto JSON válido, sin texto adicional ni "
        "bloques de código, que siga esta estructura exacta:\n"
        f"{_SCHEMA_AYUDA}\n\n"
        "Reglas obligatorias:\n"
        "- No inventes cifras, entidades ni URLs. Si un dato no es verificable, decláralo en `supuestos` y "
        "usa valores conservadores con `nivel_confianza` 'bajo'.\n"
        "- Cada cifra relevante de TAM/SAM/SOM debe indicar método y fuente; incluye en `fuentes` los enlaces reales "
        "consultados (preferible informes sectoriales, DANE, ministerios, bancos de desarrollo, prensa económica).\n"
        "- Escribe en español, con tono ejecutivo y conciso; enfoca el análisis en el país y ciudad del proyecto con "
        "contexto de Latinoamérica.\n"
        "- Incluye competidores reales o categorías de competidores identificables; no devuelvas nombres genéricos si "
        "la búsqueda encuentra jugadores del sector.\n"
        "- `tam.valor`, `sam.valor` y `som.valor` deben ser montos legibles con moneda (ej. 'USD 1.200 M' o 'COP 3,5 billones')."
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
                "traccion": data.traccion,
                "precio_promedio": data.precio_promedio,
                "moneda": data.moneda,
            },
            "diagnostico_extractor": extraccion.model_dump() if extraccion else None,
        },
        ensure_ascii=False,
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _fusionar_fuentes(resultado: MarketResearchResult, llm: LLMResult) -> None:
    existentes = {f.url.rstrip("/") for f in resultado.fuentes if f.url}
    for cita in llm.annotations:
        url = cita.get("url", "").strip()
        if not url or not url.lower().startswith(("http://", "https://")):
            continue
        if url.rstrip("/") in existentes:
            continue
        existentes.add(url.rstrip("/"))
        resultado.fuentes.append(Fuente(titulo=cita.get("title", "").strip() or url, url=url, tipo="grounding"))
        if len(resultado.fuentes) >= 16:
            break


def investigar_mercado(
    data: ProjectInput,
    extraccion: ExtractionResult | None = None,
    deadline: float | None = None,
) -> MarketResearchResult:
    """Investiga mercado, competencia y regulación con fuentes verificables."""
    settings = get_settings()
    if not settings.available_candidates_for("market_research"):
        return _investigacion_plantilla(
            data,
            motivo="Modo demostración: GEMINI_API_KEY no configurada. No hubo búsqueda web en tiempo real.",
        )

    llm = call_llm(
        "market_research",
        _prompt_mensajes(data, extraccion),
        temperature=0.2,
        max_tokens=3200,
        json_mode=True,
        extra_kwargs_by_prefix={"gemini/": {"web_search_options": {}}},
        deadline=deadline,
    )
    if llm is None:
        return _investigacion_plantilla(
            data,
            motivo="No se pudo completar la investigación con Gemini (error o tiempo agotado); se muestra contenido plantilla.",
        )

    try:
        crudo = parse_json_response(llm.text)
        resultado = MarketResearchResult.model_validate({**_normalizar_crudo(crudo), "motor": llm.model})
    except (ValueError, ValidationError) as exc:
        plantilla = _investigacion_plantilla(
            data,
            motivo=f"La respuesta de Gemini no tuvo el formato esperado ({type(exc).__name__}); se muestra contenido plantilla.",
        )
        plantilla.motor = f"{llm.model} (respuesta inválida)"
        return plantilla

    resultado.modo_demo = llm.provider == "nvidia_nim"
    resultado.motor = llm.model
    resultado.advertencia = ""
    _fusionar_fuentes(resultado, llm)

    if not resultado.resumen_ejecutivo:
        resultado.resumen_ejecutivo = (
            f"Mercado de {data.sector} en {data.pais}: ver análisis de TAM/SAM/SOM, competidores y marco regulatorio."
        )
    if llm.provider == "nvidia_nim":
        resultado.advertencia = (
            "NVIDIA no tiene Search Grounding. Este análisis de mercado no contiene fuentes web verificadas "
            "y debe validarse con fuentes primarias antes de usarlo con inversionistas."
        )
        resultado.nivel_confianza = "bajo"
    elif not resultado.fuentes:
        resultado.advertencia = (
            "El modelo no devolvió fuentes con URL verificable; valida las cifras antes de usar el plan con inversionistas."
        )
        resultado.nivel_confianza = "bajo"
    elif llm.used_fallback:
        resultado.advertencia = f"Se usó el modelo de respaldo {llm.model}."

    return resultado
