# Especificación Técnica y de Producto: Progresio Engine

> **Orquestador Multi-Agente para Formulación de Planes de Negocio y Levantamiento de Capital**

---

## Índice

1. [Visión general del proyecto](#1-visión-general-del-proyecto)
2. [Stack tecnológico y despliegue (Vercel + Neon)](#2-stack-tecnológico-y-despliegue-vercel--neon)
3. [Matriz de modelos IA y asignación de roles](#3-matriz-de-modelos-ia-y-asignación-de-roles)
4. [Arquitectura de ejecución serverless (anti-timeout en Vercel)](#4-arquitectura-de-ejecución-serverless-anti-timeout-en-vercel)
5. [Especificaciones de UX, diseño de interfaces (UI) y estilos](#5-especificaciones-de-ux-diseño-de-interfaces-ui-y-estilos)
6. [Estructura de directorios (compatible con Vercel)](#6-estructura-de-directorios-compatible-con-vercel)
7. [Flujo operativo por fases (modelo híbrido IA + validación humana)](#7-flujo-operativo-por-fases-modelo-híbrido-ia--validación-humana)
8. [Variables de entorno requeridas (.env)](#8-variables-de-entorno-requeridas-env)

---

## 1. Visión General del Proyecto

Sistema web full-stack diseñado para automatizar la investigación de mercado, estructuración estratégica y modelado financiero determinista orientado al **levantamiento de capital para emprendedores** (ángeles inversionistas, Venture Capital, banca y convocatorias en Colombia y Latinoamérica).

La plataforma combina una experiencia de usuario guiada y progresiva con una arquitectura backend **serverless y multi-proveedor**, enrutando cada tarea al modelo de IA más eficiente (**Google Gemini**, **NVIDIA Build** y **Mistral** con modelos abiertos) y delegando el 100 % de los cálculos financieros a **Python puro** para garantizar precisión absoluta sin alucinaciones numéricas.

---

## 2. Stack Tecnológico y Despliegue (Vercel + Neon)

### 2.1. Arquitectura de Infraestructura

- **Hosting Full-Stack:** **Vercel** (Frontend estático/SSR + Backend Python FastAPI mediante funciones serverless).
- **Base de Datos:** **Neon (PostgreSQL Serverless)** con *Connection Pooling* nativo (`-pooler`) y almacenamiento híbrido relacional + `JSONB` para persistencia de estados por fase.
- **Almacenamiento Temporal de Archivos:** Directorio `/tmp` de Vercel para generación al vuelo de entregables (`.docx`, `.xlsx`, `.pdf`) con descarga directa o almacenamiento en Vercel Blob / Cloudflare R2.

### 2.2. Stack de Software

- **Frontend:** HTML5, CSS3 moderno (CSS Grid / Flexbox / Variables CSS), JavaScript (o Next.js / React ligero) con diseño *Mobile-First* 100 % responsivo.
- **Backend:** Python 3.11+ con **FastAPI** y **SQLAlchemy / Psycopg 3** (`psycopg[binary]`).
- **Orquestación LLM:** **LiteLLM** + **Pydantic v2** (validación estricta de esquemas JSON).
- **Motor Financiero Determinista:** `pandas`, `numpy`, `numpy-financial`, `openpyxl` (evitar dependencias pesadas de SO como `weasyprint`; usar `python-docx` y `reportlab`).

---

## 3. Matriz de Modelos IA y Asignación de Roles

| Fase del Pipeline | Proveedor / Motor | Modelo Principal | Modelos de Respaldo (*Fallbacks*) | Función Específica |
| :--- | :--- | :--- | :--- | :--- |
| **1. Ingesta y Validación** | **Mistral** *(Open Weights)* | `mistral/mistral-small-latest` (`ministral-8b`) | `nvidia_nim/qwen/qwen2.5-72b-instruct` | Extraer datos del formulario del emprendedor, mapearlos a esquema `Pydantic` y detectar vacíos críticos. |
| **2. Investigación de Mercado** | **Google Gemini** | `gemini/gemini-2.5-flash` | `gemini/gemini-2.5-pro` | Búsqueda web en tiempo real (*Search Grounding*) para tamaño de mercado (TAM/SAM/SOM), competencia y normativa local. |
| **3. Motor Financiero** | **Python Determinista** | *Código Puro (Sin LLM)* | N/A | Calcular proyecciones a 5 años: P&G, Flujo de Caja Libre, Punto de Equilibrio, *Unit Economics* (CAC/LTV), VAN, TIR y Payback. |
| **4. Razonamiento Estratégico** | **NVIDIA Build** *(NIM API)* | `nvidia_nim/meta/llama-3.3-70b-instruct` | `nvidia_nim/deepseek-ai/deepseek-r1` | Redactar tesis de inversión, ventaja competitiva (*moat*), análisis de riesgos y uso de fondos. |
| **5. Ensamblaje y Auditoría** | **Mistral** *(Open Weights)* | `mistral/open-mixtral-8x22b` | `nvidia_nim/qwen/qwen2.5-72b-instruct` | Redactar capítulos operativos, unificar tono ejecutivo y auditar que todas las cifras coincidan con el JSON de Python. |

---

## 4. Arquitectura de Ejecución Serverless (Anti-Timeout en Vercel)

Dado que las funciones serverless en Vercel tienen límites de tiempo de ejecución (hasta 60s en plan Hobby), el pipeline **no se ejecuta en una sola petición monolítica**, sino mediante **orquestación por pasos persistentes en Neon**:

```text
[Frontend: Wizard Interactivo]
       │
       ├──► POST /api/proyectos/crear        ──► Guarda borrador inicial en Neon (JSONB)
       ├──► POST /api/proyectos/{id}/paso-1  ──► Mistral valida y estructura datos (~3-5s)
       ├──► POST /api/proyectos/{id}/paso-2  ──► Gemini investiga mercado con fuentes (~8-15s)
       ├──► POST /api/proyectos/{id}/paso-3  ──► Python calcula finanzas deterministas (<1s)
       ├──► POST /api/proyectos/{id}/paso-4  ──► NVIDIA Build + Mistral redactan y auditan (~15-25s)
       └──► GET  /api/proyectos/{id}/export  ──► Genera .docx y .xlsx en /tmp y descarga
```

Cada endpoint lee el estado anterior desde **Neon**, ejecuta su tarea atómica, guarda el resultado en la columna `estado_pipeline` (`JSONB`) y actualiza la barra de progreso en la interfaz del usuario.

---

## 5. Especificaciones de UX, Diseño de Interfaces (UI) y Estilos

### 5.1. Principios de Experiencia de Usuario (UX)

- **Divulgación Progresiva (*Wizard* por Pasos):** Formular un plan de negocio abruma si se presenta como un formulario gigante. La captura se divide en **5 micro-pasos claros** con guardado automático en Neon:
  1. *Identidad y Problema* (Propuesta de valor y sector).
  2. *Modelo de Negocio y Tracción* (Cómo gana dinero y estado actual).
  3. *Supuestos Financieros* (Precio promedio, costos unitarios, gastos fijos e inversión requerida).
  4. *Equipo y Uso de Fondos* (Destino porcentual del capital solicitado).
  5. *Generación y Revisión* (Panel en vivo del avance de los agentes).
- **Feedback Visual Transparente:** Durante la ejecución del orquestador, mostrar un *stepper* animado que indique exactamente qué está haciendo el sistema en tiempo real (ej. *"Analizando mercado en Colombia con Gemini..."*, *"Calculando VAN y TIR..."*, *"Auditando coherencia financiera..."*).
- **Previsualización Interactiva antes de Descargar:** El emprendedor puede revisar los indicadores financieros clave (VAN, TIR, Punto de Equilibrio) en tarjetas visuales y editar textos antes de exportar el Word/Excel final.
- **Cero Fricción y Ayuda Contextual:** Cada campo financiero incluye *tooltips* con ejemplos prácticos en pesos colombianos (COP) o dólares (USD) y botones de autocompletado de ejemplo para probar la herramienta en un clic.

### 5.2. Sistema de Diseño y Paleta de Estilos (UI)

Estética **"Fintech Ejecutiva / Editorial Limpia"**: transmite confianza financiera, claridad analítica y modernidad sin saturación visual.

#### Paleta de Colores (Variables CSS)

| Token | Valor | Uso |
| :--- | :--- | :--- |
| `--bg-primary` | `#F8FAFC` | Gris hielo muy suave para el fondo general; reduce fatiga visual. |
| `--bg-surface` | `#FFFFFF` | Blanco puro para tarjetas, formularios y contenedores elevados. |
| `--text-primary` | `#0F172A` | Azul pizarra oscuro; alto contraste y lectura cómoda. |
| `--text-secondary` | `#475569` | Gris neutro para subtítulos, etiquetas y ayudas. |
| `--brand-primary` | `#0F766E` | Verde esmeralda profundo; evoca crecimiento financiero, capital y solidez. |
| `--brand-hover` | `#115E59` | Estado hover de botones principales. |
| `--accent-secondary` | `#2563EB` | Azul cobalto para enlaces, badges de IA y gráficos. |
| `--status-success` | `#16A34A` | Estado de éxito. |
| `--status-warning` | `#D97706` | Estado de advertencia. |
| `--status-error` | `#DC2626` | Estado de error. |
| `--border-subtle` | `#E2E8F0` | Bordes finos de `1px` para separar bloques sin ruido. |

#### Tipografía

- **Títulos y UI:** `Plus Jakarta Sans` o `Inter` (pesos `600` y `700`, *tracking* ligeramente ajustado `-0.02em`).
- **Cuerpo de lectura:** `Inter` (`16px` base, interlineado `1.6` para evitar fatiga en textos largos).
- **Cifras y Tablas Financieras:** `JetBrains Mono` o `Inter` con `font-variant-numeric: tabular-nums` (alineación vertical perfecta de números y monedas).

#### Geometría, Sombras y Espaciado

- **Bordes redondeados:** `12px` en tarjetas principales, `8px` en inputs y botones, `9999px` (pill) en etiquetas de estado.
- **Elevación suave:** `box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04);`.
- **Espaciado:** Escala base de `8px` (`16px`, `24px`, `32px`, `48px` de respiro entre secciones).

### 5.3. Diseño Responsivo (*Mobile-First*)

- **Móvil (`< 640px`):**
  - Diseño en una sola columna (`100%` ancho útil con padding lateral de `16px`).
  - Barra de progreso superior compacta (`Paso 2 de 5`) y botones de navegación (`Anterior` / `Siguiente`) fijos en la parte inferior con área táctil mínima de `48px` de alto.
  - Tablas financieras con desplazamiento horizontal suave (`overflow-x: auto`) y primera columna fija (*sticky*).
- **Tablet (`640px – 1024px`):**
  - Rejilla de 2 columnas para tarjetas de métricas (VAN, TIR, Payback) y campos numéricos pareados.
- **Escritorio (`> 1024px`):**
  - Layout de **pantalla dividida (2 paneles)**: panel izquierdo (`60%`) para el formulario o editor de capítulos, y panel derecho fijo (`40%`) con el **Resumen Financiero en Vivo** y la guía del paso actual.

---

## 6. Estructura de Directorios (Compatible con Vercel)

```text
progresio-orchestrator/
├── vercel.json                  # Configuración de rutas Python/FastAPI y maxDuration
├── requirements.txt             # Dependencias ligeras optimizadas para Vercel
├── .env.example                 # Variables de entorno (APIs + Neon DATABASE_URL)
├── README.md                    # Esta especificación técnica y de UX
├── public/                      # Frontend estático responsivo (HTML/CSS/JS)
│   ├── index.html               # Landing + Wizard interactivo
│   ├── css/
│   │   └── styles.css           # Sistema de diseño, variables y media queries
│   └── js/
│       └── app.js               # Controlador del wizard, llamadas por pasos y gráficos
├── api/                         # Punto de entrada Serverless para Vercel
│   └── index.py                 # Instancia principal de FastAPI
└── app/
    ├── config.py                # Configuración de modelos, fallbacks y límites
    ├── database.py              # Conexión SQLAlchemy + Pooler de Neon (PostgreSQL)
    ├── models/
    │   └── project_db.py        # Modelo SQLAlchemy con columnas JSONB
    ├── schemas/
    │   ├── input_schema.py      # Esquemas Pydantic de entrada
    │   └── output_schema.py     # Esquemas Pydantic de salida financiera y editorial
    ├── agents/
    │   ├── router.py            # Wrapper LiteLLM con fallbacks entre Gemini/NVIDIA/Mistral
    │   ├── extractor.py         # Agente 1 (Mistral)
    │   ├── market_research.py   # Agente 2 (Gemini + Search Grounding)
    │   ├── strategist.py        # Agente 4 (NVIDIA Build - Llama 3.3 70B / DeepSeek R1)
    │   └── writer_auditor.py    # Agente 5 (Mistral)
    ├── finance/
    │   ├── calculator.py        # Motor matemático determinista (VAN, TIR, Flujo Caja)
    │   └── excel_builder.py     # Exportador .xlsx en /tmp
    └── exporters/
        └── docx_builder.py      # Exportador .docx ejecutivo en /tmp
```

---

## 7. Flujo Operativo por Fases (Modelo Híbrido IA + Validación Humana)

El servicio combina automatización multi-agente con control determinista y revisión experta antes de la entrega al emprendedor:

- **Fase 1: Captura y Diagnóstico (Automatizado — Mistral):**
  - Mediante el formulario web responsivo (o integración futura vía bot de WhatsApp/Telegram), el emprendedor responde las variables clave: **modelo de negocio, ticket promedio, costos unitarios, equipo fundador, monto buscado y destino de fondos**.
  - El agente extractor (`Mistral`) valida la completitud de la información y estructura el esquema `Pydantic` inicial en **Neon**.

- **Fase 2: Investigación de Mercado y Competencia (Automatizado — Google Gemini + Search Grounding):**
  - Reemplazando agentes locales por búsqueda en la nube con trazabilidad, `Gemini` recopila datos reales de **tamaño de mercado (TAM/SAM/SOM)**, tendencias del sector en Colombia/Latam, marco regulatorio y competidores directos con **fuentes y enlaces verificables**.

- **Fase 3: Modelado Financiero Determinista (100 % Python — Cero LLM):**
  - Un motor matemático en Python (`pandas` + `numpy-financial`, desarrollado y mantenido con ayuda de OpenCode) toma los supuestos validados y calcula con precisión exacta:
    - Estado de Resultados (P&G) proyectado a **3–5 años**.
    - Flujo de Caja Libre y Punto de Equilibrio.
    - *Unit Economics* (**CAC / LTV**).
    - Indicadores de viabilidad (**VAN, TIR y Payback**) y **tabla de uso de fondos**.
  - *Regla estricta:* Ningún modelo de lenguaje realiza cálculos matemáticos directos.

- **Fase 4: Redacción, Empaquetado y Auditoría Humana (NVIDIA Build + Mistral + Revisión Experta):**
  - **Generación automatizada:** `NVIDIA Build` (Llama 3.3 70B / DeepSeek-R1) y `Mistral` ensamblan el **Plan de Negocio en formato ejecutivo (Word `.docx` / PDF)**, el libro financiero (`.xlsx`) y el **guion estructurado para el Pitch Deck**, verificando que todas las cifras coincidan con el cálculo de Python.
  - **Validación humana (30–45 min):** Antes de liberar la entrega final al emprendedor, el consultor realiza una auditoría de coherencia estratégica y financiera desde el panel de revisión para asegurar calidad lista para inversionistas.

---

## 8. Variables de Entorno Requeridas (.env)

```env
# Proveedores de Modelos IA
GEMINI_API_KEY="tu_api_key_de_google_ai_studio"
NVIDIA_NIM_API_KEY="tu_api_key_de_nvidia_build"
MISTRAL_API_KEY="tu_api_key_de_mistral"

# Base de Datos Neon (usar URL con "-pooler" para entorno serverless en Vercel)
DATABASE_URL="postgresql://usuario:password@ep-nombre-proyecto-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"

# Configuración de Entorno
ENVIRONMENT="production"
MAX_TIMEOUT_SECONDS="55"
```
