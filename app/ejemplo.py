"""Proyecto de ejemplo (startup colombiana) para el botón «Cargar ejemplo».

Un solo origen de verdad: el backend lo expone en ``GET /api/ejemplo`` y el
frontend lo usa para rellenar el formulario en un clic.
"""
from __future__ import annotations

from typing import Any

EJEMPLO_PROYECTO: dict[str, Any] = {
    # --- Paso 1: Identidad y problema ---------------------------------
    "nombre_proyecto": "CaféTrazable",
    "sector": "AgTech / SaaS",
    "pais": "Colombia",
    "ciudad": "Bogotá",
    "etapa": "mvp",
    "propuesta_valor": (
        "Plataforma SaaS que digitaliza la trazabilidad del café de especialidad: conecta fincas "
        "productoras con compradores internacionales mediante expedientes verificables de origen, "
        "calidad y cumplimiento."
    ),
    "problema": (
        "Los caficultores de especialidad no pueden demostrar de forma confiable el origen y las "
        "prácticas de cada lote, y los compradores internacionales dedican semanas a auditar "
        "proveedores con registros dispersos en papel y hojas de cálculo."
    ),
    "descripcion_producto": (
        "Aplicación web y móvil para registrar cada lote desde la finca hasta la exportación: "
        "geolocalización, fotos, puntaje de catación, certificaciones y un enlace público de "
        "trazabilidad para compradores. Incluye tablero de proveedores y reportes de cumplimiento "
        "para tostadores y comercializadoras."
    ),
    # --- Paso 2: Modelo de negocio y tracción -------------------------
    "modelo_negocio": "suscripcion",
    "descripcion_modelo": (
        "Suscripción mensual por finca activa para comercializadoras y cooperativas, con un plan "
        "premium para tostadores internacionales que incluye reportes de cumplimiento y acceso "
        "a la API de trazabilidad. Cobro en pesos colombianos y renovación mensual."
    ),
    "clientes_actuales": 12,
    "ingresos_mensuales_actuales": 5400000,
    "traccion": (
        "12 fincas y 3 cooperativas activas en Huila y Nariño; 2 pilotos pagos con tostadores de "
        "Estados Unidos y una carta de intención de una comercializadora para 40 fincas adicionales."
    ),
    # --- Paso 3: Supuestos financieros --------------------------------
    "moneda": "COP",
    "precio_promedio": 450000,
    "costo_unitario": 90000,
    "clientes_iniciales": 12,
    "crecimiento_mensual": 8,
    "churn_mensual": 2,
    "gastos_fijos_mensuales": 9500000,
    "inversion_inicial": 45000000,
    "capital_solicitado": 350000000,
    "cac": 1800000,
    "tasa_descuento": 28,
    # --- Paso 4: Equipo y uso de fondos -------------------------------
    "fundadores": [
        {
            "nombre": "Mariana Gómez",
            "rol": "CEO — Estrategia, alianzas y comercial",
            "experiencia": (
                "8 años en agronegocios y exportación de café de especialidad; ex directora comercial "
                "de una comercializadora regional con presencia en 6 países."
            ),
        },
        {
            "nombre": "Andrés Salazar",
            "rol": "CTO — Producto y tecnología",
            "experiencia": (
                "Ingeniero de sistemas con 9 años construyendo plataformas SaaS B2B; lideró equipos "
                "de producto y datos en una fintech colombiana."
            ),
        },
    ],
    "uso_fondos": {
        "equipo": 30,
        "producto_tecnologia": 25,
        "marketing_ventas": 20,
        "operaciones": 10,
        "legal_administrativo": 5,
        "reserva": 10,
    },
}
