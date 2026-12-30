"""Modelo SQLAlchemy del proyecto (tabla `projects`).

`estado_pipeline` es una columna JSONB en PostgreSQL (variante JSON en SQLite
para desarrollo local) que guarda todo el estado por fase del pipeline:
borrador del formulario, resultados de cada agente, finanzas y edición humana.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

# JSONB en PostgreSQL (Neon), JSON estándar en SQLite local.
JSONVariant = JSON().with_variant(JSONB, "postgresql")


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    titulo: Mapped[str] = mapped_column(String(180), nullable=False, default="Proyecto sin título")
    estado: Mapped[str] = mapped_column(String(24), nullable=False, default="borrador", index=True)
    """borrador | en_proceso | completado | error"""
    paso_actual: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    """Micro-paso del wizard (1..5)."""
    estado_pipeline: Mapped[dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Project id={self.id} titulo={self.titulo!r} estado={self.estado}>"
