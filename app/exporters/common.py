"""Utilidades compartidas por los exportadores."""
from __future__ import annotations

import re
import tempfile
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXPORT_DIR = Path(tempfile.gettempdir()) / "progresio_exports"


def slugify(texto: str, max_len: int = 48) -> str:
    """Convierte un título en un nombre de archivo seguro (sin acentos ni espacios)."""
    normalizado = unicodedata.normalize("NFKD", texto or "proyecto")
    ascii_texto = normalizado.encode("ascii", "ignore").decode("ascii")
    limpio = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_texto).strip("-").lower()
    return (limpio or "proyecto")[:max_len].strip("-")


def output_path(state: dict[str, Any], extension: str) -> tuple[Path, str]:
    """Reserva una ruta única en el directorio temporal (``/tmp`` en Vercel)."""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    inp = state.get("input_valido") or state.get("input") or {}
    nombre = slugify(str(inp.get("nombre_proyecto") or "plan-de-negocio"))
    download_name = f"Progresio_{nombre}.{extension}"
    ruta = EXPORT_DIR / f"{nombre}-{uuid.uuid4().hex[:10]}.{extension}"
    return ruta, download_name


def fecha_larga() -> str:
    meses = [
        "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
    ]
    hoy = datetime.now(timezone.utc)
    return f"{hoy.day} de {meses[hoy.month - 1]} de {hoy.year}"


def datos_proyecto(state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Devuelve (input, resultados) listos para usar; lanza ValueError si falta lo esencial."""
    inp = state.get("input_valido") or state.get("input") or {}
    resultados = state.get("resultados") or {}
    if not inp.get("nombre_proyecto"):
        raise ValueError("El proyecto no tiene datos de entrada guardados.")
    if not resultados.get("finanzas"):
        raise ValueError("El proyecto aún no tiene cálculo financiero (paso 3). Ejecuta el pipeline antes de exportar.")
    return inp, resultados


# ---------------------------------------------------------------------------
# Parser mínimo de markdown para capítulos (párrafos, ##, ###, viñetas, numeradas)
# ---------------------------------------------------------------------------
_BULLET_RE = re.compile(r"^[-*•]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^\d+[.)]\s+(.*)$")


def parse_markdown(texto: str) -> list[tuple[str, str]]:
    """Convierte markdown simple en bloques ``(tipo, contenido)``.

    Tipos: ``h2`` (##), ``h3`` (###), ``bullet``, ``numbered``, ``paragraph``.
    El texto puede contener ``**negritas**`` y ``*cursivas*``.
    """
    bloques: list[tuple[str, str]] = []
    parrafo: list[str] = []

    def flush() -> None:
        if parrafo:
            bloques.append(("paragraph", " ".join(parrafo).strip()))
            parrafo.clear()

    for linea_cruda in (texto or "").splitlines():
        linea = linea_cruda.strip()
        if not linea:
            flush()
            continue
        if linea.startswith("### "):
            flush()
            bloques.append(("h3", linea[4:].strip()))
            continue
        if linea.startswith("## "):
            flush()
            bloques.append(("h2", linea[3:].strip()))
            continue
        if linea.startswith("# "):
            flush()
            bloques.append(("h2", linea[2:].strip()))
            continue
        m_bullet = _BULLET_RE.match(linea)
        if m_bullet:
            flush()
            bloques.append(("bullet", m_bullet.group(1).strip()))
            continue
        m_num = _NUMBERED_RE.match(linea)
        if m_num:
            flush()
            bloques.append(("numbered", m_num.group(1).strip()))
            continue
        parrafo.append(linea)
    flush()
    return bloques


_INLINE_RE = re.compile(r"(\*\*.+?\*\*|__.+?__|\*[^*\n]+?\*)")


def inline_tokens(texto: str) -> list[tuple[str, bool, bool]]:
    """Divide texto en tokens ``(texto, negrita, cursiva)`` a partir de markdown inline."""
    tokens: list[tuple[str, bool, bool]] = []
    for parte in _INLINE_RE.split(texto):
        if not parte:
            continue
        if (parte.startswith("**") and parte.endswith("**") and len(parte) > 4) or (
            parte.startswith("__") and parte.endswith("__") and len(parte) > 4
        ):
            tokens.append((parte[2:-2], True, False))
        elif parte.startswith("*") and parte.endswith("*") and len(parte) > 2:
            tokens.append((parte[1:-1], False, True))
        else:
            tokens.append((parte, False, False))
    return tokens


def texto_plano(texto: str) -> str:
    """Elimina marcas de markdown inline (para PDF/Excel)."""
    return "".join(t for t, _, _ in inline_tokens(texto))
