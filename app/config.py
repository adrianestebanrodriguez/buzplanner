"""Configuración central de Progresio Engine.

Lee variables de entorno (.env en local / panel de Vercel en producción) y
define la matriz de modelos IA por fase del pipeline, sus fallbacks y los
límites de tiempo pensados para funciones serverless (anti-timeout).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "public"


def _load_dotenv(path: Path) -> None:
    """Cargador mínimo de `.env` (no sobreescribe variables ya definidas)."""
    if not path.exists():
        return
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        pass


_load_dotenv(BASE_DIR / ".env")


# ---------------------------------------------------------------------------
# Matriz de modelos IA por fase (ver ESPECIFICACION_TECNICA.md §3)
# ---------------------------------------------------------------------------
PIPELINE_MODELS: dict[str, dict[str, Any]] = {
    "extractor": {
        "proveedor": "Mistral (Open Weights)",
        "principal": "mistral/mistral-small-latest",
        "fallbacks": [
            "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia_nim/qwen/qwen4-35b-a3b",
        ],
    },
    "market_research": {
        "proveedor": "Google Gemini (Search Grounding)",
        "principal": "gemini/gemini-3.5-flash-lite",
        "fallbacks": [
            "gemini/gemini-3.1-flash-lite",
            "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia_nim/qwen/qwen4-35b-a3b",
        ],
    },
    "strategist": {
        "proveedor": "NVIDIA Build (NIM API)",
        "principal": "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
        "fallbacks": [
            "nvidia_nim/qwen/qwen4-35b-a3b",
        ],
    },
    "writer_auditor": {
        "proveedor": "Mistral (Open Weights)",
        "principal": "mistral/open-mixtral-8x22b",
        "fallbacks": [
            "nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia_nim/qwen/qwen4-35b-a3b",
        ],
    },
}

# Prefijo del modelo LiteLLM -> variable de entorno con la API key
PROVIDER_ENV_KEYS: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "nvidia_nim": "NVIDIA_NIM_API_KEY",
}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    environment: str = "development"
    """production | development"""
    max_timeout_seconds: int = 55
    """Presupuesto total por invocación serverless (Vercel Hobby = 60 s)."""
    gemini_api_key: str | None = None
    nvidia_nim_api_key: str | None = None
    mistral_api_key: str | None = None
    session_secret: str = "development-only-change-me"
    admin_secret: str = ""
    bre_b_key: str = ""
    database_url: str = ""
    llm_timeout_seconds: float = 30.0
    cors_origins: tuple[str, ...] = ("*",)
    reasoning_token_headroom: int = 3600
    """Tokens extra para modelos de razonamiento (NVIDIA Build) que consumen presupuesto antes de responder."""

    # -- IA --------------------------------------------------------------
    def key_for_model(self, model: str) -> str | None:
        prefix = model.split("/", 1)[0].strip().lower()
        if prefix == "gemini":
            return self.gemini_api_key
        if prefix == "mistral":
            return self.mistral_api_key
        if prefix == "nvidia_nim":
            return self.nvidia_nim_api_key
        return None

    @property
    def ai_keys_present(self) -> dict[str, bool]:
        return {
            "gemini": bool(self.gemini_api_key),
            "nvidia_nim": bool(self.nvidia_nim_api_key),
            "mistral": bool(self.mistral_api_key),
        }

    @property
    def demo_mode(self) -> bool:
        """True cuando no hay ninguna API key de IA configurada."""
        return not any(self.ai_keys_present.values())

    def candidates_for(self, role: str) -> list[str]:
        cfg = PIPELINE_MODELS[role]
        return [cfg["principal"], *cfg["fallbacks"]]

    def available_candidates_for(self, role: str) -> list[str]:
        """Candidatos que tienen API key configurada, en orden de preferencia."""
        return [m for m in self.candidates_for(role) if self.key_for_model(m)]

    @property
    def pipeline_budget_seconds(self) -> float:
        """Presupuesto interno de IA, con margen para overhead de red/DB."""
        return float(max(10, self.max_timeout_seconds - 8))

    @property
    def db_is_sqlite(self) -> bool:
        url = self.database_url.strip().lower()
        return not url or url.startswith("sqlite")

    @property
    def public_config(self) -> dict[str, Any]:
        """Información segura para exponer al frontend en /api/health."""
        return {
            "demo_mode": self.demo_mode,
            "environment": self.environment,
            "ai_providers": self.ai_keys_present,
            "modelos": {
                role: {
                    "proveedor": cfg["proveedor"],
                    "principal": cfg["principal"],
                    "fallbacks": cfg["fallbacks"],
                    "disponible": bool(self.available_candidates_for(role)),
                }
                for role, cfg in PIPELINE_MODELS.items()
            },
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    cors_raw = os.getenv("CORS_ORIGINS", "*")
    origins = tuple(o.strip() for o in cors_raw.split(",") if o.strip()) or ("*",)
    return Settings(
        environment=os.getenv("ENVIRONMENT", "development").strip() or "development",
        max_timeout_seconds=_env_int("MAX_TIMEOUT_SECONDS", 55),
        gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip() or None,
        nvidia_nim_api_key=(os.getenv("NVIDIA_NIM_API_KEY") or "").strip() or None,
        mistral_api_key=(os.getenv("MISTRAL_API_KEY") or "").strip() or None,
        session_secret=(os.getenv("SESSION_SECRET") or "development-only-change-me").strip(),
        admin_secret=(os.getenv("ADMIN_SECRET") or "").strip(),
        bre_b_key=(os.getenv("BRE_B_KEY") or "").strip(),
        database_url=(os.getenv("DATABASE_URL") or "").strip(),
        llm_timeout_seconds=_env_float("LLM_TIMEOUT_SECONDS", 30.0),
        cors_origins=origins,
    )


settings = get_settings()
