"""Esquemas Pydantic de salida: finanzas deterministas, agentes y proyecto."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ===========================================================================
#  Motor financiero determinista
# ===========================================================================
class AnioProyeccion(BaseModel):
    anio: int
    etiqueta: str
    clientes_inicio: float
    clientes_fin: float
    clientes_promedio: float
    ingresos: float
    costo_ventas: float
    utilidad_bruta: float
    gastos_fijos: float
    ebit: float
    impuestos: float
    utilidad_neta: float
    flujo_caja_libre: float
    margen_bruto_pct: float
    margen_ebit_pct: float
    margen_neto_pct: float


class IndicadoresFinancieros(BaseModel):
    van: float
    tir_pct: float | None
    payback_anios: float | None
    payback_descontado_anios: float | None
    valor_terminal: float
    tasa_descuento_pct: float
    impuesto_pct: float
    inversion_inicial: float
    capital_solicitado: float
    horizonte_anios: int = 5


class UnitEconomics(BaseModel):
    ltv: float
    cac: float
    ltv_cac: float | None
    margen_contribucion_unitario: float
    margen_contribucion_pct: float
    churn_mensual_pct: float
    vida_cliente_meses: float | None
    payback_cac_meses: float | None


class PuntoEquilibrio(BaseModel):
    alcanzable: bool
    clientes_mes: float | None
    ingresos_mes: float | None
    mes_alcanzado: int | None
    anio_alcanzado: int | None


class UsoFondoItem(BaseModel):
    clave: str
    categoria: str
    porcentaje: float
    monto: float


class FinanceResult(BaseModel):
    moneda: str = "COP"
    formato: dict[str, str] = Field(default_factory=dict)
    supuestos: dict[str, Any] = Field(default_factory=dict)
    proyeccion: list[AnioProyeccion] = Field(default_factory=list)
    serie_flujo_caja: list[float] = Field(default_factory=list)
    indicadores: IndicadoresFinancieros
    unit_economics: UnitEconomics
    punto_equilibrio: PuntoEquilibrio
    uso_fondos: list[UsoFondoItem] = Field(default_factory=list)
    advertencias: list[str] = Field(default_factory=list)
    notas_metodologicas: list[str] = Field(default_factory=list)


# ===========================================================================
#  Agente 1 — Ingesta y validación (Mistral)
# ===========================================================================
class DatoFaltante(BaseModel):
    campo: str
    descripcion: str
    severidad: Literal["critico", "advertencia"] = "advertencia"


class ExtractionResult(BaseModel):
    valido: bool = True
    calidad_datos: int = Field(default=0, ge=0, le=100)
    resumen: str = ""
    sector_detectado: str = ""
    datos_faltantes: list[DatoFaltante] = Field(default_factory=list)
    alertas: list[str] = Field(default_factory=list)
    motor: str = "reglas deterministas"
    modo_demo: bool = False


# ===========================================================================
#  Agente 2 — Investigación de mercado (Gemini + Search Grounding)
# ===========================================================================
class Fuente(BaseModel):
    titulo: str
    url: str = ""
    tipo: str = "web"


class Competidor(BaseModel):
    nombre: str
    descripcion: str = ""
    diferenciador: str = ""


class TamSamSom(BaseModel):
    valor: str = "Por estimar"
    descripcion: str = ""
    metodo: str = ""


class MarketResearchResult(BaseModel):
    resumen_ejecutivo: str = ""
    tam: TamSamSom = Field(default_factory=TamSamSom)
    sam: TamSamSom = Field(default_factory=TamSamSom)
    som: TamSamSom = Field(default_factory=TamSamSom)
    tendencias: list[str] = Field(default_factory=list)
    competidores: list[Competidor] = Field(default_factory=list)
    marco_regulatorio: list[str] = Field(default_factory=list)
    fuentes: list[Fuente] = Field(default_factory=list)
    nivel_confianza: Literal["alto", "medio", "bajo"] = "medio"
    supuestos: list[str] = Field(default_factory=list)
    motor: str = "plantilla local"
    modo_demo: bool = False
    advertencia: str = ""


# ===========================================================================
#  Agente 4 — Razonamiento estratégico (NVIDIA Build)
# ===========================================================================
class Riesgo(BaseModel):
    riesgo: str
    impacto: Literal["alto", "medio", "bajo"] = "medio"
    mitigacion: str = ""


class StrategyResult(BaseModel):
    tesis_inversion: str = ""
    ventaja_competitiva: str = ""
    analisis_riesgos: list[Riesgo] = Field(default_factory=list)
    justificacion_uso_fondos: str = ""
    hitos: list[str] = Field(default_factory=list)
    foda: dict[str, list[str]] = Field(default_factory=dict)
    motor: str = "plantilla local"
    modo_demo: bool = False
    advertencia: str = ""


# ===========================================================================
#  Agente 5 — Ensamblaje y auditoría (Mistral)
# ===========================================================================
class Capitulo(BaseModel):
    id: str
    titulo: str
    contenido: str = ""
    orden: int = 0
    editable: bool = True


class SlidePitch(BaseModel):
    numero: int
    titulo: str
    puntos: list[str] = Field(default_factory=list)
    notas: str = ""


class AuditoriaResult(BaseModel):
    consistente: bool = True
    cifras_verificadas: int = 0
    placeholders_sin_resolver: list[str] = Field(default_factory=list)
    discrepancias: list[str] = Field(default_factory=list)
    notas: list[str] = Field(default_factory=list)
    resumen: str = ""


class EditorialResult(BaseModel):
    titulo_plan: str = "Plan de Negocio"
    capitulos: list[Capitulo] = Field(default_factory=list)
    pitch_deck: list[SlidePitch] = Field(default_factory=list)
    auditoria: AuditoriaResult = Field(default_factory=AuditoriaResult)
    motor: str = "plantilla local"
    modo_demo: bool = False
    advertencia: str = ""
    editado_por_humano: bool = False


# ===========================================================================
#  Proyecto (API)
# ===========================================================================
class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    titulo: str
    estado: str
    paso_actual: int
    estado_pipeline: dict[str, Any]
    creado_en: datetime
    actualizado_en: datetime
    paid: bool = False
    payment_status: str = "pending"


class StepResponse(BaseModel):
    paso: int
    resultado: dict[str, Any]
    proyecto: ProjectOut


class SimulacionResponse(BaseModel):
    disponible: bool
    resultado: FinanceResult | None = None
    errores: list[dict[str, str]] = Field(default_factory=list)
