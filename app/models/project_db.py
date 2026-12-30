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


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True, index=True)
    whatsapp: Mapped[str] = mapped_column(String(30), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class CustomerProject(Base):
    __tablename__ = "customer_projects"

    customer_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PaymentRequest(Base):
    __tablename__ = "payment_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True, index=True)
    customer_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    amount_cop: Mapped[int] = mapped_column(Integer, nullable=False, default=450000)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    """pending | approved | rejected"""
    referencia: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    nota: Mapped[str] = mapped_column(String(600), nullable=False, default="")
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utcnow)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
