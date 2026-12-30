# Progresio Engine

**Orquestador multi-agente para planes de negocio y levantamiento de capital.**

[GitHub Repository](https://github.com/adrianestebanrodriguez/buzplanner) ·
[ESPECIFICACIÓN TÉCNICA](ESPECIFICACION_TECNICA.md)

---

## 📡 Demo en vivo

El proyecto está desplegado en Vercel y conectado a Neon PostgreSQL.
Sin claves de IA configuradas funciona en **modo demo** con plantillas deterministas y finanzas 100 % Python.

---

## 🚀 Quickstart

### 1. Clona el repositorio

```bash
git clone https://github.com/adrianestebanrodriguez/buzplanner.git
cd buzplanner
```

### 2. Variables de entorno

Copia `.env.example` a `.env` y completa tus credenciales:

```bash
cp .env.example .env
```

**`.env` esenciales** (nunca commitees este archivo; está en `.gitignore`):

| Variable | Descripción |
|---|---|
| `DATABASE_URL` | PostgreSQL Neon pooler: `postgresql://user:pass@ep-xxxx-pooler.c- us-east-2.aws.neon.tech/db?sslmode=require` |
| `DATABASE_URL_UNPOOLED` | Sin pooler (directo) |
| `GEMINI_API_KEY` | Clave Google Gemini |
| `MISTRAL_API_KEY` | Clave Mistral |
| `NVIDIA_NIM_API_KEY` | Clave NVIDIA NIM |
| `AWS_ENDPOINT_URL_S3` | Endpoint S3 compatible (ej. `https://bucket.storage.c- us-east-2.aws.neon.tech`) |
| `AWS_ACCESS_KEY_ID` | Access key S3 |
| `AWS_SECRET_ACCESS_KEY` | Secret key S3 |
| `S3_BUCKET` | Nombre del bucket |
| `ENVIRONMENT` | `development` / `production` |
| `MAX_TIMEOUT_SECONDS` | Límite superior (recomendado `55`) |
| `LLM_TIMEOUT_SECONDS` | Timeout por llamada LLM (recomendado `18`) |
| `CORS_ORIGINS` | Orígenes permitidos (ej. `*` para dev) |

### 3. Despliegue en Vercel

1. Importa el repositorio en Vercel.
2. Configura las **Variables de entorno** en el panel de Vercel (igual que en `.env`).
3. Vercel detectará automáticamente:
   - `api/index.py` como entrada serverless
   - `vercel.json` con rutas legacy
   - `public/` como carpeta estática

### 4. Modo demo (sin claves)

Si no configurás ninguna clave IA, el sistema funcionará automáticamente en modo demo:

- Plantillas locales para investigación de mercado, estrategia y redacción
- Motor financiero 100 % determinista en Python (pandas, numpy-financial)
- Auditoría automática de coherencia de cifras
- Exportaciones xlsx / docx / PDF válidos

---

## 📁 Estructura del proyecto

```
Buzplanner/
├── .env.example          # Plantilla (sin claves reales)
├── .gitignore           # Excluye .env, *.db, __pycache__, exports/, tmp/
├── ESPECIFICACION_TECNICA.md  # Fuente de verdad funcional, UX y estructura
├── README.md            # Este archivo
├── vercel.json          # Configuración Vercel (legacy builds/routes)
├── requirements.txt     # Dependencias Python
├── api/
│   └── index.py         # FastAPI completo: endpoints, lifespan, CORS, error handlers
├── app/
│   ├── __init__.py
│   ├── config.py        # Settings, PIPELINE_MODELS, reasoning_token_headroom
│   ├── database.py      # PostgreSQL pooler + SQLite fallback, JSONB variante
│   ├── models/project_db.py
│   ├── schemas/
│   │   ├── input_schema.py
│   │   └── output_schema.py
│   ├── agents/
│   │   ├── extractor.py
│   │   ├── market_research.py
│   │   ├── strategist.py
│   │   ├── router.py    # LiteLLM router con detección truncamiento + headroom
│   │   └── writer_auditor.py  # Placeholders canónicos + auditoría determinista
│   ├── finance/
│   │   ├── calculator.py      # VAN, TIR, payback, P&G 100 % Python
│   │   ├── excel_builder.py
│   │   └── pdf_builder.py
│   └── ejemplo.py       # EJEMPLO_PROYECTO (CaféTrazable)
├── public/
│   ├── index.html       # Landing + wizard 5 pasos + resultados (mobile-first)
│   ├── css/
│   │   └── styles.css   # Tokens CSS exactos, mobile + desktop, prefer-reduced-motion
│   └── js/
│       └── app.js       # Controlador vanilla JS: estado, wizard, simulación, pipeline,
│                          # renderizado resultados, editor editorial, export docx/xlsx/pdf
├── smoke.db             # Base de datos de prueba (en .gitignore)
└── __pycache__/
```

---

## 🔧 Arqitectura clave

### Backend (FastAPI + Serverless)

- **Vercel (FastAPI serverless)** en `api/index.py`
- **Neon PostgreSQL** (pooler) + fallback `sqlite:///progresio.db`
- `DATABASE_URL` normalizada a `postgresql+psycopg://`; `db_is_sqlite` retorna True si URL vacía o empieza por `sqlite`
- **LiteLLM 1.114.2** con routing/fallbacks por rol:
  - `extract` → Mistral → NVIDIA NIM → Qwen
  - `market_research` → Gemini 3.5 flash-lite → Gemini 3.1 flash-lite
  - `strategist` → NVIDIA NIM → Qwen → NVIDIA nano-omni
  - `writer_auditor` → Mistral → NVIDIA NIM → Qwen
- `response_format={"type":"json_object"}` en todos los modelos
- `deadline` con `time.monotonic()` y `_deadline_llm()` API (presupuesto `max(8, min(pipeline_budget_seconds, max_timeout_seconds - 5))`, ~47 s)
- **Probes reales** actualizaron modelos y `max_tokens` por hallazgos de proveedores

### Frontend (Vanilla JS, Mobile-First)

- **Landing**: hero, features grid, "cómo funciona" (5 pasos), CTA
- **Wizard (5 pasos)**: validación por paso, focus-visible al heading, `aria-current="step"`, skip link, landmarks
- **Resultados**: KPIs en vivo, gráfico FCC SVG, tabla P&G sticky first column, unit economics, mercado TAM/SAM/SOM/FODA, estrategia/FODA/riesgos/hitos, editorial editable, pitch deck, exportación docx/xlsx/pdf
- **Paleta CSS exacta**: `--bg-primary:#F8FAFC`, `--bg-surface:#FFFFFF`, `--text-primary:#0F172A`, etc.
- **Tipografía**: Jakarta Sans/Inter/JetBrains Mono con `tabular-nums`
- **Responsive**: móvil columna única + nav fija (targets ≥48px); desktop 60/40 con resumen financiero vivo
- **Accesibilidad**: `<form>` semántico, `<label for>`, `aria-describedby`, `:user-invalid` + `aria-invalid`, live region, `<progress>` nativo, toggletips con popover/anchor `@supports`, `prefers-reduced-motion`, `safe-area-inset`, tablas con `<caption>` y wrapper `tabindex="0" role="region"`

### Seguridad

- Claves solo en `.env` local (en `.gitignore`; **no commitear**)
- `/api/health` expone `demo_mode` y matriz de proveedores (no imprime claves)
- **Recomendación**: rotar las claves compartidas en el chat

---

## 🧪 Modo demo

Funciona sin ninguna clave IA:

- Plantillas locales para mercado, estrategia y redacción
- Finanzas 100 % Python (deterministas)
- Auditoría: `consistente`, `discrepancias`, `placeholders_sin_resolver`
- Exportaciones xlsx / docx / PDF con datos de ejemplo (CaféTrazable)

Con claves reales: `demo_mode: False`, usa Gemini / NVIDIA / Mistral reales.

---

## 📦 Endpoints API

| Método | Endpoint | Descripción |
|---|---|---|
| `GET` | `/api/health` | Estado, modo demo, matriz de modelos IA |
| `GET` | `/api/meta` | Catálogos: etapas, modelos negocio, uso fondos, monedas |
| `GET` | `/api/ejemplo` | Datos ejemplo (startup Colombiana CaféTrazable) |
| `POST` | `/api/proyectos/crear` | Crear proyecto (201 `{"proyecto": ...}`) |
| `POST` | `/api/proyectos/{id}/paso-1` | Paso 1: Identidad y problema |
| `POST` | `/api/proyectos/{id}/paso-2` | Paso 2: Modelo y tracción |
| `POST` | `/api/proyectos/{id}/paso-3` | Paso 3: Supuestos financieros |
| `POST` | `/api/proyectos/{id}/paso-4` | Paso 4: Equipo y uso fondos + estrategia + editorial |
| `GET` | `/api/proyectos/{id}` | Obtener proyecto por ID |
| `GET` | `/api/proyectos/{id}/export` | Exportar docx / xlsx / pdf |
| `PUT` | `/api/proyectos/{id}/borrador` | Guardar borrador (autosave debounced) |
| `POST` | `/api/proyectos/{id}/simular` | Simulación financiera en vivo |
| `PUT` | `/api/proyectos/{id}/editorial` | Edición humana + re-auditoría |

---

## 📜 Specs técnicos

Consultá la fuente de verdad completa en [`ESPECIFICACION_TECNICA.md`](ESPECIFICACION_TECNICA.md):

- Arquitectura completa (backend/frontend)
- Paleta CSS exacta y tipografía
- UX/accesibility (Modern Web Guidance)
- Endpoints por pasos persistentes en `estado_pipeline`
- Modelos LLM actualizados por sondas reales
- Hallazgos críticos de proveedores
- Seguridad y recomendaciones

---

## 👨‍💻 Desarrollo

### Pruebas

```bash
# Modo demo + SQLite temporal
python -m pytest tests/
```

### Health check

```bash
curl http://localhost:8000/api/health
# => {"estado":"ok","version":"0.1.0","database":"postgresql","demo_mode":true,...}
```

### Smoke test (TestClient)

```bash
python -c "
from fastapi.testclient import TestClient
from api.index import api
client = TestClient(api)
r = client.get('/api/health')
print(r.status_code, r.json()['demo_mode'])
"
```

---

## ⚠️ Recomendación de seguridad

Las API keys compartidas durante el desarrollo (Gemini, NVIDIA NIM, Mistral) fueron almacenadas en `.env` local y visualizadas en esta conversación. Se recomienda **rotar** esas claves en sus respectivos consolas para evitar usos no autorizados.

---

Hecho con ❤️ por Adrián Esteban Rodríguez  
**Progresio Engine** — Planes de negocio con cifras auditadas para inversionistas.