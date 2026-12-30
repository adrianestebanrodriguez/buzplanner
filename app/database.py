"""Conexión a base de datos.

- Producción (Vercel): Neon PostgreSQL Serverless usando la URL con `-pooler`
  y un pool pequeño (las funciones serverless son efímeras).
- Desarrollo local: si no hay `DATABASE_URL`, se usa SQLite (`progresio.db`).
"""
from __future__ import annotations

import logging
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BASE_DIR, settings

logger = logging.getLogger("progresio.database")


def normalize_database_url(url: str) -> str:
    """Normaliza la URL para usar el driver psycopg 3; vacío -> SQLite local."""
    url = (url or "").strip()
    if not url:
        return f"sqlite:///{(BASE_DIR / 'progresio.db').as_posix()}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _build_engine() -> Engine:
    url = normalize_database_url(settings.database_url)
    if url.startswith("sqlite"):
        logger.info("Base de datos local SQLite en uso.")
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            future=True,
        )
    logger.info("Base de datos PostgreSQL (Neon) en uso.")
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=2,
        pool_recycle=300,
        pool_timeout=15,
        future=True,
    )


engine: Engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


class Base(DeclarativeBase):
    """Base declarativa de SQLAlchemy."""


def get_db() -> Generator[Session, None, None]:
    """Dependencia FastAPI: entrega una sesión y la cierra al terminar."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Crea las tablas si no existen (idempotente)."""
    from app.models import project_db  # noqa: F401  (registra el modelo)

    Base.metadata.create_all(bind=engine)
