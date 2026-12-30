"""Esquemas Pydantic de entrada (wizard de 5 pasos).

- `ProjectInput`: dato validado y completo que alimenta al pipeline.
- `SimulacionInput`: subconjunto financiero para la previsualización en vivo.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

# ---------------------------------------------------------------------------
# Catálogos (compartidos con el frontend a través de /api/health o el HTML)
# ---------------------------------------------------------------------------
ETAPAS: dict[str, str] = {
    "idea": "Idea / validación",
    "mvp": "MVP en construcción",
    "traccion_temprana": "Tracción temprana",
    "crecimiento": "Crecimiento",
}

MODELOS_NEGOCIO: dict[str, str] = {
    "suscripcion": "Suscripción",
    "transaccional": "Transaccional (comisión por venta)",
    "marketplace": "Marketplace",
    "servicios": "Servicios profesionales",
    "licenciamiento": "Licenciamiento",
    "otro": "Otro",
}

USO_FONDOS_CATEGORIAS: dict[str, str] = {
    "equipo": "Equipo y talento",
    "producto_tecnologia": "Producto y tecnología",
    "marketing_ventas": "Marketing y ventas",
    "operaciones": "Operaciones",
    "legal_administrativo": "Legal y administrativo",
    "reserva": "Reserva / capital de trabajo",
}

# Reparto sugerido por defecto (suma 100 %)
USO_FONDOS_DEFAULT: dict[str, float] = {
    "equipo": 30.0,
    "producto_tecnologia": 25.0,
    "marketing_ventas": 20.0,
    "operaciones": 10.0,
    "legal_administrativo": 5.0,
    "reserva": 10.0,
}


class Fundador(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(min_length=1, max_length=120)
    rol: str = Field(default="", max_length=120)
    experiencia: str = Field(default="", max_length=600)


class UsoFondos(BaseModel):
    """Porcentaje del capital solicitado destinado a cada categoría (suma 100 %)."""

    equipo: float = Field(default=30.0, ge=0, le=100)
    producto_tecnologia: float = Field(default=25.0, ge=0, le=100)
    marketing_ventas: float = Field(default=20.0, ge=0, le=100)
    operaciones: float = Field(default=10.0, ge=0, le=100)
    legal_administrativo: float = Field(default=5.0, ge=0, le=100)
    reserva: float = Field(default=10.0, ge=0, le=100)

    @model_validator(mode="after")
    def _suma_cien(self) -> "UsoFondos":
        total = self.total
        if abs(total - 100.0) > 0.5:
            raise ValueError(
                f"La suma de los porcentajes de uso de fondos debe ser 100 % (actual: {total:.1f} %)."
            )
        return self

    @property
    def total(self) -> float:
        return sum(self.as_dict().values())

    def as_dict(self) -> dict[str, float]:
        return {clave: float(getattr(self, clave)) for clave in USO_FONDOS_CATEGORIAS}

    @classmethod
    def default(cls) -> "UsoFondos":
        return cls(**USO_FONDOS_DEFAULT)


class ProjectInput(BaseModel):
    """Formulario completo del emprendedor, validado (pasos 1 a 4 del wizard)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    # --- Paso 1: Identidad y problema -----------------------------------
    nombre_proyecto: str = Field(min_length=2, max_length=120)
    sector: str = Field(min_length=2, max_length=80)
    pais: str = Field(default="Colombia", min_length=2, max_length=80)
    ciudad: str = Field(default="", max_length=80)
    etapa: Literal["idea", "mvp", "traccion_temprana", "crecimiento"] = "mvp"
    propuesta_valor: str = Field(min_length=10, max_length=1200)
    problema: str = Field(min_length=10, max_length=1200)
    descripcion_producto: str = Field(default="", max_length=1500)

    # --- Paso 2: Modelo de negocio y tracción ---------------------------
    modelo_negocio: Literal[
        "suscripcion", "transaccional", "marketplace", "servicios", "licenciamiento", "otro"
    ] = "suscripcion"
    descripcion_modelo: str = Field(default="", max_length=1200)
    clientes_actuales: int = Field(default=0, ge=0, le=100_000_000)
    ingresos_mensuales_actuales: float = Field(default=0.0, ge=0)
    traccion: str = Field(default="", max_length=1200)

    # --- Paso 3: Supuestos financieros ----------------------------------
    moneda: Literal["COP", "USD"] = "COP"
    precio_promedio: float = Field(gt=0, description="Ingreso promedio por cliente al mes (o por transacción).")
    costo_unitario: float = Field(ge=0, description="Costo variable de servir a un cliente al mes (o por transacción).")
    clientes_iniciales: int = Field(ge=1, le=100_000_000, description="Clientes activos al iniciar la proyección.")
    crecimiento_mensual: float = Field(ge=0, le=100, description="Crecimiento bruto mensual de clientes (%).")
    churn_mensual: float = Field(default=3.0, ge=0, le=100, description="Cancelación mensual de clientes (%).")
    gastos_fijos_mensuales: float = Field(ge=0)
    inversion_inicial: float = Field(ge=0)
    capital_solicitado: float = Field(gt=0)
    cac: float = Field(default=0.0, ge=0, description="Costo de adquisición por cliente.")
    tasa_descuento: float = Field(default=25.0, ge=0, le=100, description="Tasa de descuento anual (%) para VAN.")

    # --- Paso 4: Equipo y uso de fondos ---------------------------------
    fundadores: list[Fundador] = Field(default_factory=list, max_length=6)
    uso_fondos: UsoFondos = Field(default_factory=UsoFondos.default)


class SimulacionInput(BaseModel):
    """Subconjunto financiero para la simulación en vivo del panel derecho."""

    model_config = ConfigDict(extra="ignore")

    moneda: Literal["COP", "USD"] = "COP"
    precio_promedio: float = Field(gt=0)
    costo_unitario: float = Field(ge=0)
    clientes_iniciales: int = Field(ge=1)
    crecimiento_mensual: float = Field(ge=0, le=100)
    gastos_fijos_mensuales: float = Field(ge=0)
    inversion_inicial: float = Field(ge=0)
    churn_mensual: float = Field(default=3.0, ge=0, le=100)
    cac: float = Field(default=0.0, ge=0)
    tasa_descuento: float = Field(default=25.0, ge=0, le=100)
    capital_solicitado: float = Field(default=0.0, ge=0)
    uso_fondos: UsoFondos = Field(default_factory=UsoFondos.default)

    def to_project_input(self) -> ProjectInput:
        """Construye un ProjectInput válido rellenando los campos no financieros."""
        return ProjectInput(
            nombre_proyecto="Proyección en vivo",
            sector="Simulación",
            pais="Colombia",
            propuesta_valor="Simulación financiera en vivo de los supuestos del emprendedor.",
            problema="Simulación financiera en vivo de los supuestos del emprendedor.",
            precio_promedio=self.precio_promedio,
            costo_unitario=self.costo_unitario,
            clientes_iniciales=self.clientes_iniciales,
            crecimiento_mensual=self.crecimiento_mensual,
            churn_mensual=self.churn_mensual,
            gastos_fijos_mensuales=self.gastos_fijos_mensuales,
            inversion_inicial=self.inversion_inicial,
            capital_solicitado=max(self.capital_solicitado, 1.0),
            cac=self.cac,
            tasa_descuento=self.tasa_descuento,
            moneda=self.moneda,
            uso_fondos=self.uso_fondos,
        )


# ---------------------------------------------------------------------------
# Utilidades de parseo tolerante para borradores que llegan del frontend
# ---------------------------------------------------------------------------
def _to_float(valor: Any) -> Any:
    if isinstance(valor, str):
        texto = valor.strip().replace(",", ".")
        if texto == "":
            return None
        try:
            return float(texto)
        except ValueError:
            return valor
    return valor


def _to_int(valor: Any) -> Any:
    if isinstance(valor, str):
        texto = valor.strip()
        if texto == "":
            return None
        try:
            return int(float(texto.replace(",", ".")))
        except ValueError:
            return valor
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    return valor


def build_simulacion_input(draft: dict[str, Any]) -> SimulacionInput:
    """Extrae y normaliza los campos financieros de un borrador (lanza ValidationError)."""
    data: dict[str, Any] = {}
    float_fields = (
        "precio_promedio",
        "costo_unitario",
        "crecimiento_mensual",
        "churn_mensual",
        "gastos_fijos_mensuales",
        "inversion_inicial",
        "capital_solicitado",
        "cac",
        "tasa_descuento",
    )
    for key in float_fields:
        if key in draft and draft[key] not in (None, ""):
            value = _to_float(draft[key])
            if value is not None:
                data[key] = value
    if "clientes_iniciales" in draft and draft["clientes_iniciales"] not in (None, ""):
        value = _to_int(draft["clientes_iniciales"])
        if value is not None:
            data["clientes_iniciales"] = value
    if draft.get("moneda") in ("COP", "USD"):
        data["moneda"] = draft["moneda"]

    uso = draft.get("uso_fondos")
    if isinstance(uso, dict) and uso:
        uso_limpio: dict[str, float] = {}
        for key in USO_FONDOS_CATEGORIAS:
            if key in uso:
                value = _to_float(uso[key])
                if value is not None:
                    uso_limpio[key] = value
        if uso_limpio:
            data["uso_fondos"] = uso_limpio

    return SimulacionInput.model_validate(data)


_CAMPOS_NUMERICOS_ENTEROS = ("clientes_iniciales", "clientes_actuales")
_CAMPOS_NUMERICOS_DECIMALES = (
    "ingresos_mensuales_actuales",
    "precio_promedio",
    "costo_unitario",
    "crecimiento_mensual",
    "churn_mensual",
    "gastos_fijos_mensuales",
    "inversion_inicial",
    "capital_solicitado",
    "cac",
    "tasa_descuento",
)
_CAMPOS_TEXTO = (
    "nombre_proyecto",
    "sector",
    "pais",
    "ciudad",
    "etapa",
    "propuesta_valor",
    "problema",
    "descripcion_producto",
    "modelo_negocio",
    "descripcion_modelo",
    "traccion",
    "moneda",
)


def _limpiar_uso_fondos(valor: Any, *, completar_defaults: bool = False) -> Any:
    """Normaliza el diccionario de uso de fondos; si viene parcial, completa con el default."""
    if not isinstance(valor, dict) or not valor:
        return valor
    limpio: dict[str, float] = {}
    for key in USO_FONDOS_CATEGORIAS:
        if key in valor:
            convertido = _to_float(valor[key])
            if convertido is not None:
                limpio[key] = convertido
            elif valor[key] not in (None, ""):
                limpio[key] = valor[key]
    if completar_defaults:
        for key, default in USO_FONDOS_DEFAULT.items():
            limpio.setdefault(key, default)
    return limpio


def build_project_input(draft: dict[str, Any]) -> ProjectInput:
    """Construye un `ProjectInput` validado a partir del borrador crudo del frontend.

    Tolera números enviados como texto ("450000", "8,5"), cadenas con espacios,
    filas vacías de fundadores y un `uso_fondos` parcial (se completa con los
    porcentajes sugeridos antes de validar que sume 100 %). Lanza `ValidationError`.
    """
    draft = draft or {}
    data: dict[str, Any] = {}

    for key in _CAMPOS_TEXTO:
        if key in draft and draft[key] is not None:
            valor = draft[key]
            data[key] = valor.strip() if isinstance(valor, str) else valor

    # País por defecto si viene vacío
    if not str(data.get("pais") or "").strip() and "pais" in data:
        data.pop("pais", None)

    for key in _CAMPOS_NUMERICOS_DECIMALES:
        if key in draft and draft[key] not in (None, ""):
            valor = _to_float(draft[key])
            if valor is not None:
                data[key] = valor
            else:
                data[key] = draft[key]
    for key in _CAMPOS_NUMERICOS_ENTEROS:
        if key in draft and draft[key] not in (None, ""):
            valor = _to_int(draft[key])
            if valor is not None:
                data[key] = valor
            else:
                data[key] = draft[key]

    if "fundadores" in draft and isinstance(draft["fundadores"], list):
        fundadores: list[dict[str, str]] = []
        for item in draft["fundadores"]:
            if not isinstance(item, dict):
                continue
            nombre = str(item.get("nombre", "") or "").strip()
            rol = str(item.get("rol", "") or "").strip()
            experiencia = str(item.get("experiencia", "") or "").strip()
            if not nombre and not rol and not experiencia:
                continue  # fila vacía del formulario
            fundadores.append({"nombre": nombre, "rol": rol[:120], "experiencia": experiencia[:600]})
        data["fundadores"] = fundadores

    if "uso_fondos" in draft and isinstance(draft["uso_fondos"], dict) and draft["uso_fondos"]:
        data["uso_fondos"] = _limpiar_uso_fondos(draft["uso_fondos"], completar_defaults=True)

    return ProjectInput.model_validate(data)


# ---------------------------------------------------------------------------
# Mensajes de error en español para la API y el frontend
# ---------------------------------------------------------------------------
_MENSAJES_ERROR: dict[str, str] = {
    "missing": "Este campo es obligatorio.",
    "greater_than": "Debe ser mayor que {gt}.",
    "greater_than_equal": "Debe ser mayor o igual que {ge}.",
    "less_than": "Debe ser menor que {lt}.",
    "less_than_equal": "Debe ser menor o igual que {le}.",
    "string_too_short": "Debe tener al menos {min_length} caracteres.",
    "string_too_long": "No puede superar {max_length} caracteres.",
    "too_long": "No puede tener más de {max_length} elementos.",
    "literal_error": "Selecciona una opción válida.",
    "float_parsing": "Ingresa un número válido.",
    "int_parsing": "Ingresa un número entero válido.",
    "int_from_float": "Ingresa un número entero válido.",
    "float_type": "Ingresa un número válido.",
    "int_type": "Ingresa un número entero válido.",
    "string_type": "Ingresa un texto válido.",
    "list_type": "El valor debe ser una lista.",
    "dict_type": "El valor debe ser un objeto.",
    "model_type": "La estructura de los datos no es válida.",
    "json_invalid": "El cuerpo de la solicitud no es un JSON válido.",
}

_ETIQUETAS_CAMPO: dict[str, str] = {
    "nombre_proyecto": "Nombre del proyecto",
    "sector": "Sector",
    "pais": "País",
    "ciudad": "Ciudad",
    "etapa": "Etapa",
    "propuesta_valor": "Propuesta de valor",
    "problema": "Problema",
    "descripcion_producto": "Descripción del producto",
    "modelo_negocio": "Modelo de negocio",
    "descripcion_modelo": "Descripción del modelo",
    "clientes_actuales": "Clientes actuales",
    "ingresos_mensuales_actuales": "Ingresos mensuales actuales",
    "traccion": "Tracción",
    "moneda": "Moneda",
    "precio_promedio": "Precio promedio",
    "costo_unitario": "Costo unitario",
    "clientes_iniciales": "Clientes iniciales",
    "crecimiento_mensual": "Crecimiento mensual",
    "churn_mensual": "Churn mensual",
    "gastos_fijos_mensuales": "Gastos fijos mensuales",
    "inversion_inicial": "Inversión inicial",
    "capital_solicitado": "Capital solicitado",
    "cac": "CAC",
    "tasa_descuento": "Tasa de descuento",
    "fundadores": "Fundadores",
    "uso_fondos": "Uso de fondos",
}


def etiqueta_campo(campo: str) -> str:
    """Traduce una ruta de campo Pydantic (``uso_fondos.equipo``) a texto legible."""
    raiz = campo.split(".", 1)[0]
    base = _ETIQUETAS_CAMPO.get(raiz, raiz.replace("_", " ").capitalize())
    if "." in campo:
        resto = campo.split(".", 1)[1]
        return f"{base} · {resto.replace('_', ' ')}"
    return base


def _mensaje_es(err: dict[str, Any]) -> str:
    tipo = str(err.get("type", "value_error"))
    ctx = err.get("ctx") or {}
    plantilla = _MENSAJES_ERROR.get(tipo)
    if plantilla:
        try:
            return plantilla.format(**ctx)
        except (KeyError, IndexError):
            return plantilla
    msg = str(err.get("msg", "Valor inválido"))
    for prefijo in ("Value error, ", "Assertion failed, "):
        if msg.startswith(prefijo):
            msg = msg[len(prefijo) :]
    return msg[:1].upper() + msg[1:] if msg else "Valor inválido."


def errores_validacion(exc: ValidationError) -> list[dict[str, str]]:
    """Traduce errores de Pydantic a una estructura simple (en español) para la API."""
    salida: list[dict[str, str]] = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", []) if p not in ("body",)]
        campo = ".".join(loc) or "general"
        salida.append(
            {
                "campo": campo,
                "etiqueta": etiqueta_campo(campo) if campo != "general" else "Formulario",
                "mensaje": _mensaje_es(err),
                "tipo": str(err.get("type", "value_error")),
            }
        )
    return salida
