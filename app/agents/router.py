"""Wrapper de LiteLLM con enrutamiento por fase y fallbacks entre proveedores.

Cada fase del pipeline tiene un modelo principal y modelos de respaldo
(ver `app.config.PIPELINE_MODELS`). El router:
1. Descarta candidatos sin API key configurada.
2. Respeta un presupuesto de tiempo (`deadline`) para no exceder el límite
   de las funciones serverless de Vercel.
3. Reintenta una vez sin `response_format` si el proveedor lo rechaza.
4. Devuelve `None` si ningún candidato respondió; el agente usa entonces su
   plantilla local determinista (modo demo / respaldo).
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import litellm

from app.config import get_settings

logger = logging.getLogger("progresio.router")

# Silenciar telemetría y logs ruidosos de LiteLLM; ignorar parámetros no soportados.
litellm.drop_params = True
litellm.suppress_debug_info = True
litellm.telemetry = False
try:
    litellm.set_verbose = False  # type: ignore[attr-defined]
except Exception:  # pragma: no cover
    pass


@dataclass
class LLMResult:
    text: str
    model: str
    role: str
    used_fallback: bool = False
    annotations: list[dict[str, str]] = field(default_factory=list)
    attempts: list[str] = field(default_factory=list)

    @property
    def provider(self) -> str:
        return self.model.split("/", 1)[0]


def _extract_annotations(message: Any) -> list[dict[str, str]]:
    """Extrae citas web (url_citation) que LiteLLM normaliza desde Gemini Grounding."""
    candidates = getattr(message, "annotations", None)
    if candidates is None:
        extra = getattr(message, "model_extra", None) or {}
        candidates = extra.get("annotations")
    salida: list[dict[str, str]] = []
    vistos: set[str] = set()
    for ann in candidates or []:
        data: dict[str, Any] | None = None
        if isinstance(ann, dict):
            data = ann.get("url_citation") or (ann if "url" in ann else None)
        else:
            uc = getattr(ann, "url_citation", None)
            if uc is not None:
                data = {
                    "url": getattr(uc, "url", None),
                    "title": getattr(uc, "title", None),
                }
            elif "url" in ann:
                data = ann
        if not isinstance(data, dict):
            continue
        url = str(data.get("url") or "").strip()
        if not url or url in vistos:
            continue
        vistos.add(url)
        salida.append({"url": url, "title": str(data.get("title") or url).strip()})
    return salida


def _looks_like_response_format_error(exc: Exception) -> bool:
    texto = str(exc).lower()
    return "response_format" in texto or "response format" in texto or "json_object" in texto


def call_llm(
    role: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 2000,
    json_mode: bool = True,
    extra_kwargs: dict[str, Any] | None = None,
    extra_kwargs_by_prefix: dict[str, dict[str, Any]] | None = None,
    deadline: float | None = None,
) -> LLMResult | None:
    """Llama al modelo principal de la fase con fallbacks ordenados.

    `deadline` es un timestamp `time.monotonic()` que acota el tiempo total.
    Devuelve `None` si no hay proveedores disponibles o todos fallan.
    """
    settings = get_settings()
    candidates = settings.candidates_for(role)
    attempts: list[str] = []

    extra_tokens = 0
    for index, model in enumerate(candidates):
        extra = dict(extra_kwargs or {})
        for prefix, kwargs in (extra_kwargs_by_prefix or {}).items():
            if model.startswith(prefix):
                extra.update(kwargs)
        api_key = settings.key_for_model(model)
        if not api_key:
            attempts.append(f"{model}: sin API key")
            continue

        # Los modelos de NVIDIA Build disponibles son de razonamiento: parte del
        # presupuesto de `max_tokens` se consume en `reasoning_content` antes de
        # emitir la respuesta. Añadimos margen para no recibir contenido vacío
        # o truncado.
        token_budget = max_tokens + extra_tokens
        if model.startswith("nvidia_nim/"):
            token_budget += settings.reasoning_token_headroom

        remaining = None
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining < 4.0:
                attempts.append(f"{model}: sin presupuesto de tiempo")
                break

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": token_budget,
            "timeout": settings.llm_timeout_seconds,
            "api_key": api_key,
            "num_retries": 0,
            **extra,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        reintento_formato = json_mode
        reintento_tokens = True
        for intento in range(3):
            if deadline is not None:
                restante = deadline - time.monotonic()
                if restante < 4.0:
                    attempts.append(f"{model}: sin presupuesto de tiempo")
                    break
                kwargs["timeout"] = max(4.0, min(settings.llm_timeout_seconds, restante))
            truncado = False
            try:
                respuesta = litellm.completion(**kwargs)
                choice = respuesta.choices[0]
                message = choice.message
                razon = getattr(choice, "finish_reason", None)
                text = (getattr(message, "content", None) or "").strip()
                if razon == "length":
                    truncado = True
                    raise ValueError("respuesta truncada: límite de tokens agotado antes de completar el JSON")
                if not text:
                    raise ValueError("respuesta vacía del modelo")
                annotations = _extract_annotations(message)
                return LLMResult(
                    text=text,
                    model=model,
                    role=role,
                    used_fallback=index > 0,
                    annotations=annotations,
                    attempts=attempts,
                )
            except Exception as exc:  # noqa: BLE001 - se registra y se pasa al fallback
                detalle = f"{type(exc).__name__}: {str(exc)[:180]}"
                attempts.append(f"{model}: {detalle}")
                logger.warning("Fallo LLM [%s] %s (intento %s): %s", role, model, intento + 1, detalle)
                if reintento_formato and _looks_like_response_format_error(exc):
                    reintento_formato = False
                    kwargs.pop("response_format", None)
                    continue
                if truncado and reintento_tokens:
                    reintento_tokens = False
                    # Los modelos de razonamiento pueden consumir más presupuesto
                    # en una segunda pasada; ampliamos el margen y reintentamos.
                    extra_tokens += 2200
                    kwargs["max_tokens"] = min(11000, int(max_tokens) + extra_tokens +
                                               (settings.reasoning_token_headroom if model.startswith("nvidia_nim/") else 0))
                    continue
                break

    logger.warning("Sin respuesta LLM para [%s]. Intentos: %s", role, " | ".join(attempts))
    return None

    logger.warning("Sin respuesta LLM para [%s]. Intentos: %s", role, " | ".join(attempts))
    return None


# ---------------------------------------------------------------------------
# Parseo de JSON devuelto por el modelo
# ---------------------------------------------------------------------------
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


def parse_json_response(text: str) -> dict[str, Any]:
    """Extrae el objeto JSON de la respuesta del modelo (tolera cercas de código)."""
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("La respuesta del modelo no contiene un objeto JSON.") from None
        data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Se esperaba un objeto JSON como respuesta del modelo.")
    return data


def resumen_intentos(resultado: LLMResult | None, role: str) -> str:
    """Texto corto sobre el motor usado, para guardar en las salidas."""
    if resultado is None:
        return "plantilla local"
    return resultado.model
