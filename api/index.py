"""Progresio Engine — instancia FastAPI (entrypoint serverless de Vercel).

Pipeline por pasos persistentes en `projects.estado_pipeline` (JSONB en Neon,
JSON en SQLite local):

- POST /api/proyectos/crear
- GET  /api/proyectos/{id}
- PUT  /api/proyectos/{id}/borrador          (autosave del wizard)
- POST /api/proyectos/{id}/simular           (previsualización financiera en vivo)
- POST /api/proyectos/{id}/paso-1            (Agente 1 · Mistral)
- POST /api/proyectos/{id}/paso-2            (Agente 2 · Gemini Search Grounding)
- POST /api/proyectos/{id}/paso-3            (Motor financiero determinista)
- POST /api/proyectos/{id}/paso-4            (Agentes 4 y 5 · NVIDIA Build + Mistral)
- PUT  /api/proyectos/{id}/editorial         (edición humana + re-auditoría)
- GET  /api/proyectos/{id}/export?formato=   (docx | xlsx | pdf)

Extras: GET /api/health, GET /api/ejemplo, GET /api/meta.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import logging
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

# En Vercel el módulo se carga desde /var/task/api/index.py: asegurar la raíz en sys.path.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, ValidationError  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from starlette.background import BackgroundTask  # noqa: E402

from app import __version__  # noqa: E402
from app.agents.extractor import extraer_datos  # noqa: E402
from app.agents.market_research import investigar_mercado  # noqa: E402
from app.agents.strategist import analizar_estrategia  # noqa: E402
from app.agents.writer_auditor import (  # noqa: E402
    construir_placeholders,
    generar_editorial,
    reauditar_editorial,
)
from app.config import PUBLIC_DIR, get_settings  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.ejemplo import EJEMPLO_PROYECTO  # noqa: E402
from app.exporters.docx_builder import build_docx  # noqa: E402
from app.exporters.pdf_builder import build_pdf  # noqa: E402
from app.finance.calculator import calcular_finanzas  # noqa: E402
from app.finance.excel_builder import build_excel  # noqa: E402
from app.models.project_db import Customer, CustomerProject, PaymentRequest, Project  # noqa: E402
from app.schemas.input_schema import (  # noqa: E402
    ETAPAS,
    MODELOS_NEGOCIO,
    USO_FONDOS_CATEGORIAS,
    USO_FONDOS_DEFAULT,
    ProjectInput,
    build_project_input,
    build_simulacion_input,
    errores_validacion,
)
from app.schemas.output_schema import (  # noqa: E402
    Capitulo,
    EditorialResult,
    ExtractionResult,
    FinanceResult,
    MarketResearchResult,
    ProjectOut,
    SimulacionResponse,
    SlidePitch,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("progresio.api")

settings = get_settings()


# ===========================================================================
#  Ciclo de vida y app
# ===========================================================================
@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    logger.info("Progresio Engine iniciado (modo demo=%s, db=%s)", settings.demo_mode, "sqlite" if settings.db_is_sqlite else "postgresql")
    yield


api = FastAPI(
    title="Progresio Engine API",
    description="Orquestador multi-agente para planes de negocio y levantamiento de capital.",
    version=__version__,
    lifespan=lifespan,
)

# Vercel Python entrypoint compatibility: expose `app` alias
app = api

_origins = list(settings.cors_origins)
api.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials="*" not in _origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


# ===========================================================================
#  Manejo de errores
# ===========================================================================
@api.exception_handler(RequestValidationError)
async def _manejar_error_validacion(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": {
                "mensaje": "La solicitud contiene datos inválidos.",
                "errores": errores_validacion(exc),  # type: ignore[arg-type]
            }
        },
    )


@api.exception_handler(Exception)
async def _manejar_error_interno(_: Request, exc: Exception) -> JSONResponse:  # pragma: no cover - red de seguridad
    logger.exception("Error no controlado: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Ocurrió un error interno procesando la solicitud. Intenta nuevamente en unos segundos."},
    )


# ===========================================================================
#  Esquemas de la API
# ===========================================================================
class CrearProyectoRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    titulo: str | None = Field(default=None, max_length=180)
    input: dict[str, Any] = Field(default_factory=dict)


class GuardarBorradorRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input: dict[str, Any] = Field(default_factory=dict)
    paso_actual: int | None = Field(default=None, ge=1, le=5)
    titulo: str | None = Field(default=None, max_length=180)


class PasoRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input: dict[str, Any] | None = None


class EditorialUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    titulo_plan: str | None = Field(default=None, max_length=200)
    capitulos: list[Capitulo] = Field(min_length=1, max_length=30)
    pitch_deck: list[SlidePitch] | None = Field(default=None, max_length=20)


class SimulacionRequest(BaseModel):
    """Acepta el borrador tal cual (se ignoran los campos no financieros)."""

    model_config = ConfigDict(extra="allow")


class RegistrarClienteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    nombre: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    whatsapp: str = Field(min_length=7, max_length=30)


class ComprobantePagoRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    referencia: str = Field(default="", max_length=120)
    nota: str = Field(default="", max_length=600)


class EstadoPagoRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    estado: Literal["approved", "rejected"]


class AsociarProyectoRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: str = Field(min_length=5, max_length=254)


# ===========================================================================
#  Utilidades de estado del pipeline
# ===========================================================================
RESULTADOS_ORDEN = ("extraccion", "mercado", "finanzas", "estrategia", "editorial")


def _nuevo_estado(draft: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "version": 1,
        "input": copy.deepcopy(draft or {}),
        "input_valido": None,
        "resultados": {clave: None for clave in RESULTADOS_ORDEN},
        "progreso": {"porcentaje": 0, "mensaje": ""},
        "meta": {"demo_mode": settings.demo_mode, "motores": {}},
    }


def _estado(project: Project) -> dict[str, Any]:
    """Devuelve una copia profunda normalizada de `estado_pipeline`."""
    estado = copy.deepcopy(project.estado_pipeline or {})
    base = _nuevo_estado()
    base.update({k: v for k, v in estado.items() if k not in ("resultados", "progreso", "meta")})
    resultados = estado.get("resultados") or {}
    base["resultados"] = {clave: resultados.get(clave) for clave in RESULTADOS_ORDEN}
    progreso = estado.get("progreso") or {}
    base["progreso"] = {"porcentaje": progreso.get("porcentaje", 0), "mensaje": progreso.get("mensaje", "")}
    meta = estado.get("meta") or {}
    base["meta"] = {"demo_mode": meta.get("demo_mode", settings.demo_mode), "motores": dict(meta.get("motores") or {})}
    return base


def _guardar_estado(project: Project, estado: dict[str, Any]) -> None:
    # Reasignar el dict garantiza que SQLAlchemy detecte el cambio en la columna JSON.
    project.estado_pipeline = copy.deepcopy(estado)


def _progreso(estado: dict[str, Any], porcentaje: int, mensaje: str) -> None:
    estado["progreso"] = {"porcentaje": int(porcentaje), "mensaje": mensaje}


def _invalidar_posteriores(estado: dict[str, Any], conservar: str) -> None:
    indice = RESULTADOS_ORDEN.index(conservar)
    for clave in RESULTADOS_ORDEN[indice + 1 :]:
        estado["resultados"][clave] = None
        estado["meta"]["motores"].pop(clave, None)


def _proyecto_out(project: Project, paid: bool = False, payment_status: str = "pending") -> dict[str, Any]:
    data = ProjectOut.model_validate(project).model_dump(mode="json")
    data["paid"] = paid
    data["payment_status"] = payment_status
    return data


def _payment_status(db: Session, project_id: str) -> tuple[bool, str]:
    pago = db.execute(select(PaymentRequest).where(PaymentRequest.project_id == project_id)).scalar_one_or_none()
    if pago is None:
        return False, "pending"
    return pago.status == "approved", pago.status


def _customer_from_request(request: Request, db: Session) -> Customer:
    raw = request.cookies.get("customer_session", "")
    try:
        customer_id, signature = raw.split(".", 1)
        expected = hmac.new(settings.session_secret.encode(), customer_id.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
    except (ValueError, AttributeError):
        raise HTTPException(status_code=401, detail="Regístrate antes de continuar.") from None
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=401, detail="Tu sesión expiró. Regístrate nuevamente.")
    return customer


def _project_for_customer(request: Request, db: Session, proyecto_id: str) -> tuple[Project, Customer]:
    customer = _customer_from_request(request, db)
    association = db.get(CustomerProject, {"customer_id": customer.id, "project_id": proyecto_id})
    if association is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    project = _get_or_404(db, proyecto_id)
    return project, customer


def _set_customer_cookie(response: Response, customer_id: str) -> None:
    signature = hmac.new(settings.session_secret.encode(), customer_id.encode(), hashlib.sha256).hexdigest()
    response.set_cookie(
        "customer_session",
        f"{customer_id}.{signature}",
        httponly=True,
        secure=settings.environment == "production",
        samesite="lax",
        max_age=60 * 60 * 24 * 365,
        path="/",
    )


def _get_or_404(db: Session, proyecto_id: str) -> Project:
    project = db.get(Project, proyecto_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    return project


def _error_validacion_422(exc: ValidationError, mensaje: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"mensaje": mensaje, "errores": errores_validacion(exc)})


def _input_validado(estado: dict[str, Any]) -> ProjectInput:
    crudo = estado.get("input_valido")
    if not crudo:
        raise HTTPException(
            status_code=409,
            detail="Aún no hay datos validados. Completa el formulario y ejecuta el paso 1.",
        )
    try:
        return ProjectInput.model_validate(crudo)
    except ValidationError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "mensaje": "Los datos guardados ya no son válidos. Vuelve a ejecutar el paso 1.",
                "errores": errores_validacion(exc),
            },
        ) from None


def _deadline_llm() -> float:
    """Timestamp `time.monotonic()` que acota las llamadas LLM de este request.

    Deja margen frente al límite serverless (60 s en Vercel) para escritura en
    base de datos y respuesta HTTP.
    """
    limite = max(8.0, min(settings.pipeline_budget_seconds, settings.max_timeout_seconds - 5.0))
    return time.monotonic() + limite


# ===========================================================================
#  Endpoints informativos
# ===========================================================================
@api.get("/api/health", tags=["sistema"])
def health() -> dict[str, Any]:
    """Estado del servicio, modo demo y matriz de modelos IA disponibles."""
    return {
        "estado": "ok",
        "version": __version__,
        "database": "sqlite" if settings.db_is_sqlite else "postgresql",
        **settings.public_config,
    }


@api.get("/api/meta", tags=["sistema"])
def meta() -> dict[str, Any]:
    """Catálogos del formulario (etapas, modelos de negocio, uso de fondos y defaults)."""
    return {
        "etapas": [{"valor": k, "etiqueta": v} for k, v in ETAPAS.items()],
        "modelos_negocio": [{"valor": k, "etiqueta": v} for k, v in MODELOS_NEGOCIO.items()],
        "uso_fondos": [{"clave": k, "etiqueta": v, "default": USO_FONDOS_DEFAULT[k]} for k, v in USO_FONDOS_CATEGORIAS.items()],
        "monedas": ["COP", "USD"],
        "max_fundadores": 6,
        "pasos": 5,
    }


# ===========================================================================
#  Registro de cliente y sesión
# ===========================================================================
@api.post("/api/clientes/registrar", tags=["clientes"])
def registrar_cliente(payload: RegistrarClienteRequest, db: Session = Depends(get_db)) -> JSONResponse:
    nombre = payload.nombre.strip()
    email = payload.email.strip().lower()
    whatsapp = "".join(ch for ch in payload.whatsapp.strip() if ch.isdigit() or ch == "+")
    customer = db.execute(select(Customer).where(Customer.email == email)).scalar_one_or_none()
    if customer is None:
        customer = Customer(nombre=nombre, email=email, whatsapp=whatsapp)
        db.add(customer)
        db.commit()
        db.refresh(customer)
    response = JSONResponse(
        {"cliente": {"id": customer.id, "nombre": customer.nombre, "email": customer.email, "whatsapp": customer.whatsapp}}
    )
    _set_customer_cookie(response, customer.id)
    return response


@api.get("/api/clientes/me", tags=["clientes"])
def cliente_actual(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    customer = _customer_from_request(request, db)
    return {"cliente": {"id": customer.id, "nombre": customer.nombre, "email": customer.email, "whatsapp": customer.whatsapp}}


# ===========================================================================
#  Pago manual Bre-B
# ===========================================================================
@api.post("/api/proyectos/{proyecto_id}/pago/solicitar", tags=["pagos"])
def solicitar_pago(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    project, customer = _project_for_customer(request, db, proyecto_id)
    if project.estado != "completado":
        raise HTTPException(status_code=409, detail="Genera el plan completo antes de solicitar el pago.")
    pago = db.execute(select(PaymentRequest).where(PaymentRequest.project_id == proyecto_id)).scalar_one_or_none()
    if pago is None:
        pago = PaymentRequest(project_id=proyecto_id, customer_id=customer.id, amount_cop=450000)
        db.add(pago)
        db.commit()
        db.refresh(pago)
    return {
        "pago": {
            "id": pago.id,
            "estado": pago.status,
            "monto_cop": pago.amount_cop,
            "referencia": pago.referencia,
            "bre_b_key": settings.bre_b_key or "",
            "instrucciones": (
                "Consigna COP $450.000 a la llave Bre-B configurada. Luego registra la referencia de la transferencia."
                if settings.bre_b_key
                else "Configura BRE_B_KEY en el servidor antes de mostrar la llave Bre-B al cliente."
            ),
        }
    }


@api.post("/api/proyectos/{proyecto_id}/pago/comprobante", tags=["pagos"])
def registrar_comprobante(
    request: Request,
    proyecto_id: str,
    payload: ComprobantePagoRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _project_for_customer(request, db, proyecto_id)
    pago = db.execute(select(PaymentRequest).where(PaymentRequest.project_id == proyecto_id)).scalar_one_or_none()
    if pago is None:
        raise HTTPException(status_code=409, detail="Solicita el pago primero.")
    if pago.status == "approved":
        raise HTTPException(status_code=409, detail="Este pago ya fue aprobado.")
    pago.referencia = payload.referencia.strip()
    pago.nota = payload.nota.strip()
    pago.status = "pending"
    db.commit()
    db.refresh(pago)
    return {"pago": {"id": pago.id, "estado": pago.status, "referencia": pago.referencia}}


@api.get("/api/proyectos/{proyecto_id}/pago", tags=["pagos"])
def estado_pago(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    _project_for_customer(request, db, proyecto_id)
    pago = db.execute(select(PaymentRequest).where(PaymentRequest.project_id == proyecto_id)).scalar_one_or_none()
    return {
        "pago": None
        if pago is None
        else {
            "id": pago.id,
            "estado": pago.status,
            "monto_cop": pago.amount_cop,
            "referencia": pago.referencia,
        }
    }


def _admin_authorized(request: Request) -> None:
    if not settings.admin_secret or request.headers.get("x-admin-key") != settings.admin_secret:
        raise HTTPException(status_code=401, detail="Clave administrativa inválida.")


@api.get("/api/admin/pagos", tags=["admin"])
def listar_pagos_admin(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _admin_authorized(request)
    pagos = db.execute(
        select(PaymentRequest, Customer, Project)
        .join(Customer, Customer.id == PaymentRequest.customer_id)
        .join(Project, Project.id == PaymentRequest.project_id)
        .order_by(PaymentRequest.creado_en.desc())
    ).all()
    return {
        "pagos": [
            {
                "id": pago.id,
                "project_id": pago.project_id,
                "project_title": project.titulo,
                "customer_name": customer.nombre,
                "email": customer.email,
                "whatsapp": customer.whatsapp,
                "estado": pago.status,
                "monto_cop": pago.amount_cop,
                "referencia": pago.referencia,
                "nota": pago.nota,
                "creado_en": pago.creado_en.isoformat(),
            }
            for pago, customer, project in pagos
        ]
    }


@api.get("/api/admin/proyectos", tags=["admin"])
def listar_proyectos_admin(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    _admin_authorized(request)
    filas = db.execute(
        select(Project, Customer, CustomerProject)
        .outerjoin(CustomerProject, CustomerProject.project_id == Project.id)
        .outerjoin(Customer, Customer.id == CustomerProject.customer_id)
        .order_by(Project.actualizado_en.desc())
    ).all()
    proyectos = []
    for project, customer, association in filas:
        paid, payment_status = _payment_status(db, project.id)
        proyectos.append(
            {
                "id": project.id,
                "titulo": project.titulo,
                "estado": project.estado,
                "paso_actual": project.paso_actual,
                "paid": paid,
                "payment_status": payment_status,
                "creado_en": project.creado_en.isoformat() if project.creado_en else None,
                "actualizado_en": project.actualizado_en.isoformat() if project.actualizado_en else None,
                "customer": (
                    None
                    if customer is None
                    else {
                        "id": customer.id,
                        "nombre": customer.nombre,
                        "email": customer.email,
                        "whatsapp": customer.whatsapp,
                    }
                ),
                "association": association is not None,
            }
        )
    return {"proyectos": proyectos}


@api.get("/api/admin/proyectos/{proyecto_id}", tags=["admin"])
def obtener_proyecto_admin(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    _admin_authorized(request)
    project = _get_or_404(db, proyecto_id)
    association = db.execute(
        select(CustomerProject).where(CustomerProject.project_id == proyecto_id)
    ).scalar_one_or_none()
    customer = db.get(Customer, association.customer_id) if association else None
    paid, payment_status = _payment_status(db, proyecto_id)
    return {
        "proyecto": _proyecto_out(project, paid=paid, payment_status=payment_status),
        "customer": (
            None
            if customer is None
            else {
                "id": customer.id,
                "nombre": customer.nombre,
                "email": customer.email,
                "whatsapp": customer.whatsapp,
            }
        ),
    }


@api.post("/api/admin/proyectos/{proyecto_id}/regenerar-mercado", tags=["admin"])
def regenerar_mercado_admin(
    request: Request,
    proyecto_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _admin_authorized(request)
    project = _get_or_404(db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)
    extraccion_cruda = estado["resultados"].get("extraccion")
    extraccion = ExtractionResult.model_validate(extraccion_cruda) if extraccion_cruda else None
    mercado = investigar_mercado(data, extraccion, deadline=_deadline_llm())
    _invalidar_posteriores(estado, "mercado")
    estado["resultados"]["mercado"] = mercado.model_dump(mode="json")
    estado["meta"]["motores"]["mercado"] = mercado.motor
    estado["progreso"] = {"porcentaje": 50, "mensaje": "Investigación de mercado regenerada."}
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"resultado": estado["resultados"]["mercado"], "proyecto": _proyecto_out(project)}


@api.post("/api/admin/proyectos/{proyecto_id}/regenerar-plan", tags=["admin"])
def regenerar_plan_admin(
    request: Request,
    proyecto_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _admin_authorized(request)
    project = _get_or_404(db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)
    mercado_crudo = estado["resultados"].get("mercado")
    finanzas_crudas = estado["resultados"].get("finanzas")
    if not mercado_crudo or not finanzas_crudas:
        raise HTTPException(status_code=409, detail="El proyecto no tiene mercado y finanzas suficientes.")
    mercado = MarketResearchResult.model_validate(mercado_crudo)
    finanzas = FinanceResult.model_validate(finanzas_crudas)
    deadline = _deadline_llm()
    estrategia = analizar_estrategia(data, finanzas, mercado, deadline=deadline)
    editorial = generar_editorial(data, finanzas, mercado, estrategia, deadline=deadline)
    estado["resultados"]["estrategia"] = estrategia.model_dump(mode="json")
    estado["resultados"]["editorial"] = editorial.model_dump(mode="json")
    estado["meta"]["motores"]["estrategia"] = estrategia.motor
    estado["meta"]["motores"]["editorial"] = editorial.motor
    estado["progreso"] = {"porcentaje": 100, "mensaje": "Plan regenerado administrativamente."}
    project.estado = "completado"
    project.paso_actual = 5
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {
        "estrategia": estado["resultados"]["estrategia"],
        "editorial": estado["resultados"]["editorial"],
        "proyecto": _proyecto_out(project),
    }


@api.post("/api/admin/proyectos/{proyecto_id}/regenerar-finanzas", tags=["admin"])
def regenerar_finanzas_admin(
    request: Request,
    proyecto_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _admin_authorized(request)
    project = _get_or_404(db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)
    finanzas = calcular_finanzas(data)
    _invalidar_posteriores(estado, "finanzas")
    estado["resultados"]["finanzas"] = finanzas.model_dump(mode="json")
    estado["meta"]["motores"]["finanzas"] = "motor determinista Python (numpy-financial)"
    estado["progreso"] = {"porcentaje": 70, "mensaje": "Finanzas regeneradas."}
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"resultado": estado["resultados"]["finanzas"], "proyecto": _proyecto_out(project)}


@api.post("/api/admin/pagos/{pago_id}/estado", tags=["admin"])
def cambiar_estado_pago_admin(
    request: Request,
    pago_id: str,
    payload: EstadoPagoRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _admin_authorized(request)
    pago = db.get(PaymentRequest, pago_id)
    if pago is None:
        raise HTTPException(status_code=404, detail="Pago no encontrado.")
    pago.status = payload.estado
    db.commit()
    db.refresh(pago)
    return {"pago": {"id": pago.id, "project_id": pago.project_id, "estado": pago.status}}


@api.post("/api/admin/proyectos/{proyecto_id}/asociar", tags=["admin"])
def asociar_proyecto_admin(
    request: Request,
    proyecto_id: str,
    payload: AsociarProyectoRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Asocia un proyecto antiguo a un cliente registrado."""
    _admin_authorized(request)
    project = _get_or_404(db, proyecto_id)
    customer = db.execute(select(Customer).where(Customer.email == payload.email.strip().lower())).scalar_one_or_none()
    if customer is None:
        raise HTTPException(status_code=404, detail="Cliente no encontrado.")
    association = db.get(CustomerProject, {"customer_id": customer.id, "project_id": project.id})
    if association is None:
        db.add(CustomerProject(customer_id=customer.id, project_id=project.id))
        db.commit()
    return {"asociado": True, "project_id": project.id, "customer_id": customer.id}


@api.get("/api/ejemplo", tags=["sistema"])
def ejemplo() -> dict[str, Any]:
    """Datos de ejemplo (startup colombiana) para autocompletar el formulario."""
    return {"ejemplo": EJEMPLO_PROYECTO}


# ===========================================================================
#  CRUD del proyecto y borrador
# ===========================================================================
@api.post("/api/proyectos/crear", status_code=201, tags=["proyectos"])
def crear_proyecto(request: Request, payload: CrearProyectoRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    customer = _customer_from_request(request, db)
    draft = payload.input or {}
    titulo = (payload.titulo or "").strip() or str(draft.get("nombre_proyecto") or "").strip() or "Proyecto sin título"
    estado = _nuevo_estado(draft)
    project = Project(
        titulo=titulo[:180],
        estado="borrador",
        paso_actual=1,
        estado_pipeline=estado,
    )
    db.add(project)
    db.flush()
    db.add(CustomerProject(customer_id=customer.id, project_id=project.id))
    db.commit()
    db.refresh(project)
    return {"proyecto": _proyecto_out(project)}


@api.get("/api/proyectos/{proyecto_id}", tags=["proyectos"])
def obtener_proyecto(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    project, _ = _project_for_customer(request, db, proyecto_id)
    paid, status = _payment_status(db, proyecto_id)
    out = _proyecto_out(project, paid=paid, payment_status=status)
    if not paid:
        pipeline = copy.deepcopy(out["estado_pipeline"])
        for clave in RESULTADOS_ORDEN:
            pipeline["resultados"][clave] = None
        pipeline["input_valido"] = None
        out["estado_pipeline"] = pipeline
    return {"proyecto": out}


@api.get("/api/proyectos", tags=["proyectos"])
def listar_proyectos(request: Request, limite: int = Query(default=10, ge=1, le=50), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Proyectos recientes (resumen liviano, sin el JSON completo del pipeline)."""
    customer = _customer_from_request(request, db)
    filas = db.execute(
        select(Project)
        .join(CustomerProject, CustomerProject.project_id == Project.id)
        .where(CustomerProject.customer_id == customer.id)
        .order_by(Project.actualizado_en.desc())
        .limit(limite)
    ).scalars().all()
    proyectos = []
    for project in filas:
        paid, payment_status = _payment_status(db, project.id)
        proyectos.append(
            {
                "id": project.id,
                "titulo": project.titulo,
                "estado": project.estado,
                "paso_actual": project.paso_actual,
                "paid": paid,
                "payment_status": payment_status,
                "creado_en": project.creado_en.isoformat() if project.creado_en else None,
                "actualizado_en": project.actualizado_en.isoformat() if project.actualizado_en else None,
            }
        )
    return {"proyectos": proyectos}


@api.put("/api/proyectos/{proyecto_id}/borrador", tags=["proyectos"])
def guardar_borrador(request: Request, proyecto_id: str, payload: GuardarBorradorRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Autosave del wizard: guarda el borrador crudo sin ejecutar agentes."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    if len(str(payload.input)) > 250_000:
        raise HTTPException(status_code=413, detail="El borrador excede el tamaño máximo permitido.")
    estado = _estado(project)
    estado["input"] = copy.deepcopy(payload.input or {})
    if payload.paso_actual is not None:
        project.paso_actual = payload.paso_actual
    nombre = str((payload.input or {}).get("nombre_proyecto") or "").strip()
    if payload.titulo and payload.titulo.strip():
        project.titulo = payload.titulo.strip()[:180]
    elif nombre:
        project.titulo = nombre[:180]
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"proyecto": _proyecto_out(project)}


# ===========================================================================
#  Simulación financiera en vivo (sin LLM, sin persistir)
# ===========================================================================
@api.post("/api/proyectos/{proyecto_id}/simular", response_model=SimulacionResponse, tags=["finanzas"])
def simular(request: Request, proyecto_id: str, payload: SimulacionRequest, db: Session = Depends(get_db)) -> SimulacionResponse:
    """Calcula VAN, TIR, payback, punto de equilibrio y uso de fondos en vivo.

    Devuelve siempre 200 con `disponible=false` y la lista de errores de
    validación cuando los supuestos todavía no permiten calcular.
    """
    _project_for_customer(request, db, proyecto_id)
    draft = payload.model_dump()
    try:
        sim = build_simulacion_input(draft)
        resultado = calcular_finanzas(sim.to_project_input())
    except ValidationError as exc:
        return SimulacionResponse(disponible=False, resultado=None, errores=errores_validacion(exc))
    return SimulacionResponse(disponible=True, resultado=resultado, errores=[])


# ===========================================================================
#  Pipeline por pasos
# ===========================================================================
@api.post("/api/proyectos/{proyecto_id}/paso-1", tags=["pipeline"])
def paso_1(request: Request, proyecto_id: str, payload: PasoRequest | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Agente 1 · Ingesta y validación (Mistral con fallback a Qwen)."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    estado = _estado(project)
    if payload is not None and payload.input is not None:
        estado["input"] = copy.deepcopy(payload.input)
    draft = estado.get("input") or {}

    try:
        data = build_project_input(draft)
    except ValidationError as exc:
        raise _error_validacion_422(exc, "Revisa los datos del formulario: hay campos incompletos o inválidos.") from None

    estado["input_valido"] = data.model_dump(mode="json")
    project.titulo = data.nombre_proyecto[:180]
    _invalidar_posteriores(estado, "extraccion")
    _progreso(estado, 10, f"Validando y estructurando «{data.nombre_proyecto}»…")

    deadline = _deadline_llm()
    extraccion = extraer_datos(data, deadline=deadline)

    estado["resultados"]["extraccion"] = extraccion.model_dump(mode="json")
    estado["meta"]["motores"]["extraccion"] = extraccion.motor
    estado["progreso"] = {
        "porcentaje": 25,
        "mensaje": f"Datos validados. Calidad de la información: {extraccion.calidad_datos}/100.",
    }
    project.estado = "en_proceso"
    project.paso_actual = max(project.paso_actual, 2)
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"paso": 1, "resultado": estado["resultados"]["extraccion"], "proyecto": _proyecto_out(project)}


@api.post("/api/proyectos/{proyecto_id}/paso-2", tags=["pipeline"])
def paso_2(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Agente 2 · Investigación de mercado con Gemini + Search Grounding."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)
    extraccion_cruda = estado["resultados"].get("extraccion")
    extraccion = ExtractionResult.model_validate(extraccion_cruda) if extraccion_cruda else None

    _progreso(estado, 35, f"Analizando mercado en {data.pais} con Gemini…")
    deadline = _deadline_llm()
    mercado = investigar_mercado(data, extraccion, deadline=deadline)

    _invalidar_posteriores(estado, "mercado")
    estado["resultados"]["mercado"] = mercado.model_dump(mode="json")
    estado["meta"]["motores"]["mercado"] = mercado.motor
    estado["progreso"] = {
        "porcentaje": 50,
        "mensaje": (
            "Investigación de mercado completada con fuentes verificables."
            if not mercado.modo_demo
            else "Investigación de mercado generada en modo demo (sin búsqueda web)."
        ),
    }
    project.estado = "en_proceso"
    project.paso_actual = max(project.paso_actual, 3)
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"paso": 2, "resultado": estado["resultados"]["mercado"], "proyecto": _proyecto_out(project)}


@api.post("/api/proyectos/{proyecto_id}/paso-3", tags=["pipeline"])
def paso_3(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Motor financiero determinista (100 % Python, sin LLM)."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)

    _progreso(estado, 60, "Calculando VAN, TIR, payback y punto de equilibrio…")
    finanzas = calcular_finanzas(data)

    _invalidar_posteriores(estado, "finanzas")
    estado["resultados"]["finanzas"] = finanzas.model_dump(mode="json")
    estado["meta"]["motores"]["finanzas"] = "motor determinista Python (numpy-financial)"
    estado["progreso"] = {
        "porcentaje": 70,
        "mensaje": f"Modelo financiero calculado: VAN {finanzas.formato.get('van', 'N/D')} y TIR {finanzas.formato.get('tir', 'N/D')}.",
    }
    project.estado = "en_proceso"
    project.paso_actual = max(project.paso_actual, 4)
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"paso": 3, "resultado": estado["resultados"]["finanzas"], "proyecto": _proyecto_out(project)}


@api.post("/api/proyectos/{proyecto_id}/paso-4", tags=["pipeline"])
def paso_4(request: Request, proyecto_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Agentes 4 y 5 · Estrategia (NVIDIA Build) + redacción y auditoría (Mistral)."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)

    faltantes = [
        nombre
        for nombre, clave in (("mercado (paso 2)", "mercado"), ("finanzas (paso 3)", "finanzas"))
        if not estado["resultados"].get(clave)
    ]
    if faltantes:
        raise HTTPException(
            status_code=409,
            detail=f"Faltan resultados previos: {', '.join(faltantes)}. Ejecuta los pasos anteriores antes de generar el plan.",
        )

    try:
        mercado = MarketResearchResult.model_validate(estado["resultados"]["mercado"])
        finanzas = FinanceResult.model_validate(estado["resultados"]["finanzas"])
    except ValidationError as exc:  # pragma: no cover - estado corrupto
        raise HTTPException(status_code=409, detail="Los resultados previos están incompletos o corruptos. Vuelve a ejecutar los pasos 2 y 3.") from exc

    _progreso(estado, 78, "Redactando tesis de inversión, riesgos y hoja de ruta con NVIDIA Build…")
    deadline = _deadline_llm()
    estrategia = analizar_estrategia(data, finanzas, mercado, deadline=deadline)

    _progreso(estado, 90, "Ensamblando capítulos, pitch deck y auditando coherencia financiera…")
    editorial = generar_editorial(data, finanzas, mercado, estrategia, deadline=deadline)

    estado["resultados"]["estrategia"] = estrategia.model_dump(mode="json")
    estado["resultados"]["editorial"] = editorial.model_dump(mode="json")
    estado["meta"]["motores"]["estrategia"] = estrategia.motor
    estado["meta"]["motores"]["editorial"] = editorial.motor
    estado["progreso"] = {
        "porcentaje": 100,
        "mensaje": "Plan de negocio, libro financiero y guion de pitch listos para revisión.",
    }
    project.estado = "completado"
    project.paso_actual = 5
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {
        "paso": 4,
        "resultado": {
            "estrategia": estado["resultados"]["estrategia"],
            "editorial": estado["resultados"]["editorial"],
        },
        "proyecto": _proyecto_out(project),
    }


# ===========================================================================
#  Edición humana de capítulos y pitch (re-auditoría determinista)
# ===========================================================================
@api.put("/api/proyectos/{proyecto_id}/editorial", tags=["pipeline"])
def actualizar_editorial(request: Request, proyecto_id: str, payload: EditorialUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Guarda la edición humana de capítulos/pitch y recalcula la auditoría."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    estado = _estado(project)
    data = _input_validado(estado)

    finanzas_crudo = estado["resultados"].get("finanzas")
    editorial_crudo = estado["resultados"].get("editorial")
    if not finanzas_crudo or not editorial_crudo:
        raise HTTPException(status_code=409, detail="Aún no hay capítulos redactados. Ejecuta el pipeline completo (paso 4) antes de editar.")

    try:
        finanzas = FinanceResult.model_validate(finanzas_crudo)
        editorial_previo = EditorialResult.model_validate(editorial_crudo)
    except ValidationError:  # pragma: no cover
        raise HTTPException(status_code=409, detail="Los resultados editoriales guardados están incompletos. Vuelve a ejecutar el paso 4.") from None

    mercado = (
        MarketResearchResult.model_validate(estado["resultados"]["mercado"])
        if estado["resultados"].get("mercado")
        else MarketResearchResult()
    )

    # --- Validaciones de edición ------------------------------------------
    errores: list[dict[str, str]] = []
    capitulos_limpios: list[Capitulo] = []
    vistos: set[str] = set()
    for i, cap in enumerate(payload.capitulos):
        titulo = cap.titulo.strip()
        contenido = cap.contenido.strip()
        cid = (cap.id or "").strip() or f"capitulo_{i + 1}"
        if not titulo:
            errores.append({"campo": f"capitulos.{i}.titulo", "etiqueta": f"Capítulo {i + 1}", "mensaje": "El título no puede estar vacío.", "tipo": "value_error"})
        if not contenido:
            errores.append({"campo": f"capitulos.{i}.contenido", "etiqueta": titulo or f"Capítulo {i + 1}", "mensaje": "El contenido no puede estar vacío.", "tipo": "value_error"})
        elif len(contenido) > 20_000:
            errores.append({"campo": f"capitulos.{i}.contenido", "etiqueta": titulo or f"Capítulo {i + 1}", "mensaje": "El capítulo supera el máximo de 20.000 caracteres.", "tipo": "value_error"})
        if cid in vistos:
            cid = f"{cid}_{i + 1}"
        vistos.add(cid)
        capitulos_limpios.append(
            Capitulo(id=cid, titulo=titulo or f"Capítulo {i + 1}", contenido=contenido, orden=i, editable=True)
        )

    pitch_limpio: list[SlidePitch] = []
    if payload.pitch_deck is not None:
        for i, slide in enumerate(payload.pitch_deck, start=1):
            titulo = slide.titulo.strip()
            if not titulo:
                errores.append({"campo": f"pitch_deck.{i - 1}.titulo", "etiqueta": f"Diapositiva {i}", "mensaje": "El título de la diapositiva no puede estar vacío.", "tipo": "value_error"})
            if len(slide.puntos) > 8:
                errores.append({"campo": f"pitch_deck.{i - 1}.puntos", "etiqueta": f"Diapositiva {i}", "mensaje": "Máximo 8 viñetas por diapositiva.", "tipo": "value_error"})
            puntos = [p.strip() for p in slide.puntos if p and p.strip()][:8]
            notas = slide.notas.strip()
            if len(notas) > 1_500:
                errores.append({"campo": f"pitch_deck.{i - 1}.notas", "etiqueta": f"Diapositiva {i}", "mensaje": "Las notas del expositor no pueden superar 1.500 caracteres.", "tipo": "value_error"})
            pitch_limpio.append(SlidePitch(numero=i, titulo=titulo or f"Diapositiva {i}", puntos=puntos, notas=notas[:1_500]))
    else:
        pitch_limpio = list(editorial_previo.pitch_deck)

    if errores:
        raise HTTPException(status_code=422, detail={"mensaje": "Revisa los textos antes de guardar.", "errores": errores})

    placeholders = construir_placeholders(data, finanzas, mercado)
    auditoria = reauditar_editorial(
        capitulos_limpios,
        pitch_limpio,
        finanzas,
        placeholders,
        cifras_previas=editorial_previo.auditoria.cifras_verificadas,
    )

    editorial = EditorialResult(
        titulo_plan=(payload.titulo_plan or "").strip()[:200] or editorial_previo.titulo_plan,
        capitulos=capitulos_limpios,
        pitch_deck=pitch_limpio,
        auditoria=auditoria,
        motor=editorial_previo.motor,
        modo_demo=editorial_previo.modo_demo,
        advertencia=editorial_previo.advertencia,
        editado_por_humano=True,
    )

    estado["resultados"]["editorial"] = editorial.model_dump(mode="json")
    estado["progreso"] = {
        "porcentaje": 100,
        "mensaje": (
            "Cambios guardados. Auditoría superada: las cifras coinciden con el motor financiero."
            if auditoria.consistente
            else "Cambios guardados con observaciones de auditoría: revisa las cifras señaladas."
        ),
    }
    _guardar_estado(project, estado)
    db.commit()
    db.refresh(project)
    return {"resultado": estado["resultados"]["editorial"], "proyecto": _proyecto_out(project)}


# ===========================================================================
#  Exportables (.docx, .xlsx, .pdf) generados en /tmp
# ===========================================================================
_MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


@api.get("/api/admin/proyectos/{proyecto_id}/export", tags=["admin"])
def exportar_proyecto_admin(
    request: Request,
    proyecto_id: str,
    background_tasks: BackgroundTasks,
    formato: Literal["docx", "xlsx", "pdf"] = Query(default="docx"),
    db: Session = Depends(get_db),
) -> FileResponse:
    _admin_authorized(request)
    project = _get_or_404(db, proyecto_id)
    estado = _estado(project)
    if not (estado.get("input_valido") or estado.get("input")):
        raise HTTPException(status_code=400, detail="El proyecto no tiene datos guardados.")
    try:
        if formato == "xlsx":
            ruta, nombre_descarga = build_excel(estado)
        elif formato == "docx":
            ruta, nombre_descarga = build_docx(estado)
        else:
            ruta, nombre_descarga = build_pdf(estado)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        logger.exception("Error admin generando %s para %s", formato, proyecto_id)
        raise HTTPException(status_code=500, detail=f"No se pudo generar el archivo {formato.upper()}.") from exc
    background_tasks.add_task(_borrar_archivo_temporal, str(ruta))
    return FileResponse(
        path=str(ruta),
        media_type=_MEDIA_TYPES[formato],
        filename=nombre_descarga,
        headers={"Cache-Control": "no-store", "X-Export-Format": formato},
    )


def _borrar_archivo_temporal(ruta: str) -> None:
    try:
        Path(ruta).unlink(missing_ok=True)
    except OSError as exc:  # pragma: no cover
        logger.warning("No se pudo borrar el temporal %s: %s", ruta, exc)


@api.get("/api/proyectos/{proyecto_id}/export", tags=["exportables"])
def exportar_proyecto(
    request: Request,
    proyecto_id: str,
    background_tasks: BackgroundTasks,
    formato: Literal["docx", "xlsx", "pdf"] = Query(default="docx", description="Formato del entregable"),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Genera el entregable solicitado en el directorio temporal y lo descarga."""
    project, _ = _project_for_customer(request, db, proyecto_id)
    paid, _ = _payment_status(db, proyecto_id)
    if not paid:
        raise HTTPException(status_code=402, detail="Paga COP $450.000 y espera la aprobación para descargar.")
    estado = _estado(project)
    if not (estado.get("input_valido") or estado.get("input")):
        raise HTTPException(status_code=400, detail="El proyecto no tiene datos guardados.")

    try:
        if formato == "xlsx":
            ruta, nombre_descarga = build_excel(estado)
        elif formato == "docx":
            ruta, nombre_descarga = build_docx(estado)
        else:
            ruta, nombre_descarga = build_pdf(estado)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:  # pragma: no cover
        logger.exception("Error generando %s para %s", formato, proyecto_id)
        raise HTTPException(status_code=500, detail=f"No se pudo generar el archivo {formato.upper()}. Intenta nuevamente.") from exc

    # FastAPI adjunta `background_tasks` a la Response devuelta; el archivo temporal
    # se elimina después de enviar la descarga.
    background_tasks.add_task(_borrar_archivo_temporal, str(ruta))
    return FileResponse(
        path=str(ruta),
        media_type=_MEDIA_TYPES[formato],
        filename=nombre_descarga,
        headers={"Cache-Control": "no-store", "X-Export-Format": formato},
    )


# ===========================================================================
#  Frontend estático (debe montarse al final para no tapar /api/*)
# ===========================================================================
if PUBLIC_DIR.exists():
    api.mount("/", StaticFiles(directory=str(PUBLIC_DIR), html=True), name="public")
