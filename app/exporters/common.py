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


def build_chart_images(fin: dict[str, Any]) -> list[Path]:
    """Genera PNGs temporales: flujo de caja, ingresos/EBIT y uso de fondos."""
    from PIL import Image, ImageDraw, ImageFont

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    proyeccion = fin.get("proyeccion") or []
    if proyeccion:
        etiquetas = [str(a.get("etiqueta") or f"Año {a.get('anio', i)}") for i, a in enumerate(proyeccion)]
        ingresos = [float(a.get("ingresos") or 0) for a in proyeccion]
        ebit = [float(a.get("ebit") or 0) for a in proyeccion]
        flujo = [float(a.get("flujo_caja_libre") or 0) for a in proyeccion]

        p = EXPORT_DIR / f"flujo-{uuid.uuid4().hex[:10]}.png"
        img = Image.new("RGB", (900, 360), "white")
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        max_abs = max([abs(v) for v in flujo] or [1])
        zero_y = 180
        bar_w = 80
        for i, value in enumerate(flujo):
            x = 70 + i * 125
            h = int(abs(value) / max_abs * 135)
            y = zero_y - h if value >= 0 else zero_y
            draw.rectangle((x, y, x + bar_w, y + h), fill="#0F766E")
            draw.text((x + 8, zero_y + 8), etiquetas[i], fill="#475569", font=font)
        draw.line((45, zero_y, 860, zero_y), fill="#CBD5E1", width=2)
        draw.text((50, 20), "Flujo de caja libre anual", fill="#0F172A", font=font)
        img.save(p)
        paths.append(p)

        p = EXPORT_DIR / f"ingresos-{uuid.uuid4().hex[:10]}.png"
        img = Image.new("RGB", (900, 360), "white")
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        max_val = max([*ingresos, *ebit] or [1])
        pts_ing = []
        pts_ebit = []
        for i in range(len(proyeccion)):
            x = 70 + i * 125
            pts_ing.append((x, 300 - int(ingresos[i] / max_val * 240)))
            pts_ebit.append((x, 300 - int(ebit[i] / max_val * 240)))
            draw.text((x - 10, 315), etiquetas[i], fill="#475569", font=font)
        draw.line(pts_ing, fill="#2563EB", width=4)
        draw.line(pts_ebit, fill="#0F766E", width=4)
        for point in pts_ing:
            draw.ellipse((point[0]-5, point[1]-5, point[0]+5, point[1]+5), fill="#2563EB")
        for point in pts_ebit:
            draw.ellipse((point[0]-5, point[1]-5, point[0]+5, point[1]+5), fill="#0F766E")
        draw.text((50, 20), "Ingresos (azul) y EBIT (verde)", fill="#0F172A", font=font)
        img.save(p)
        paths.append(p)

    uso = fin.get("uso_fondos") or []
    if uso:
        p = EXPORT_DIR / f"uso-{uuid.uuid4().hex[:10]}.png"
        etiquetas = [str(i.get("categoria") or i.get("clave") or "Categoría") for i in uso]
        porcentajes = [float(i.get("porcentaje") or 0) for i in uso]
        img = Image.new("RGB", (900, 360), "white")
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        max_pct = max(porcentajes or [1])
        for i, (label, pct) in enumerate(zip(etiquetas, porcentajes)):
            y = 55 + i * 42
            draw.text((20, y + 5), label[:28], fill="#475569", font=font)
            draw.rectangle((230, y, 230 + int(pct / max_pct * 560), y + 24), fill="#14B8A6")
            draw.text((805, y + 5), f"{pct:.1f}%", fill="#0F172A", font=font)
        draw.text((20, 20), "Uso de fondos", fill="#0F172A", font=font)
        img.save(p)
        paths.append(p)
    return paths


def cleanup_chart_images(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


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
