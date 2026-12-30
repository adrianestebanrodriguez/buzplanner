/* ==========================================================================
   Progresio Engine · Controlador del frontend (vanilla JS, sin dependencias)
   Wizard de 5 pasos + simulación financiera en vivo + resultados y exportables.
   ========================================================================== */
(() => {
  'use strict';

  // -------------------------------------------------------------------------
  //  Helpers DOM
  // -------------------------------------------------------------------------
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const SVG_NS = 'http://www.w3.org/2000/svg';

  function h(tag, props = {}, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, String(v));
    }

    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined || c === false) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }

  function svgEl(tag, attrs = {}, ...children) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined) continue;
      el.setAttribute(k, String(v));
    }
    for (const c of children.flat(Infinity)) {
      if (c === null || c === undefined) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }

  const anuncios = () => $('#anuncios');
  let anuncioTimeout = null;
  function anunciar(mensaje) {
    const region = anuncios();
    if (!region) return;
    region.textContent = '';
    window.clearTimeout(anuncioTimeout);
    anuncioTimeout = window.setTimeout(() => { region.textContent = mensaje; }, 40);
  }

  let toastTimer = null;
  function toast(mensaje, tipo = 'info') {
    const el = $('#toast');
    if (!el) return;
    el.textContent = mensaje;
    el.className = `toast${tipo === 'error' ? ' toast-error' : tipo === 'ok' ? ' toast-ok' : ''}`;
    el.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { el.hidden = true; }, 4200);
  }

  // -------------------------------------------------------------------------
  //  Estado y constantes
  // -------------------------------------------------------------------------
  const STORAGE_KEY = 'progresio_proyecto_id';
  const HISTORY_KEY = 'progresio_proyectos';
  const UMBRAL_SUMA = 0.5;

  const state = {
    vista: 'inicio',
    paso: 1,
    proyectoId: null,
    proyecto: null,
    ejemplo: null,
    demoMode: true,
    motoresSalud: {},
    simulacion: null,
    simSeq: 0,
    simTimer: null,
    autosaveTimer: null,
    autosaveEnCurso: false,
    autosavePendiente: false,
    ejecutando: false,
    pasoFallido: 1,
    editorialDirty: false,
    editorialGuardando: false,
    exportando: null,
    creandoProyecto: false,
    cliente: null,
    registroPendiente: null,
    capitulosAbiertos: new Set(),
  };

  const CAMPOS_TEXTO = [
    'nombre_proyecto', 'sector', 'pais', 'ciudad', 'etapa', 'problema', 'propuesta_valor',
    'descripcion_producto', 'modelo_negocio', 'ingresos_mensuales_actuales', 'clientes_actuales',
    'descripcion_modelo', 'traccion', 'moneda', 'precio_promedio', 'costo_unitario',
    'clientes_iniciales', 'crecimiento_mensual', 'churn_mensual', 'gastos_fijos_mensuales',
    'inversion_inicial', 'capital_solicitado', 'cac', 'tasa_descuento',
  ];
  const CAMPOS_NUMERICOS = [
    'ingresos_mensuales_actuales', 'clientes_actuales', 'precio_promedio', 'costo_unitario',
    'clientes_iniciales', 'crecimiento_mensual', 'churn_mensual', 'gastos_fijos_mensuales',
    'inversion_inicial', 'capital_solicitado', 'cac', 'tasa_descuento',
  ];
  const CAMPOS_FINANCIEROS = new Set([
    'moneda', 'precio_promedio', 'costo_unitario', 'clientes_iniciales', 'crecimiento_mensual',
    'churn_mensual', 'gastos_fijos_mensuales', 'inversion_inicial', 'capital_solicitado',
    'cac', 'tasa_descuento',
  ]);

  const USO_CATEGORIAS = [
    { clave: 'equipo', etiqueta: 'Equipo y talento', defecto: 30 },
    { clave: 'producto_tecnologia', etiqueta: 'Producto y tecnología', defecto: 25 },
    { clave: 'marketing_ventas', etiqueta: 'Marketing y ventas', defecto: 20 },
    { clave: 'operaciones', etiqueta: 'Operaciones', defecto: 10 },
    { clave: 'legal_administrativo', etiqueta: 'Legal y administrativo', defecto: 5 },
    { clave: 'reserva', etiqueta: 'Reserva / capital de trabajo', defecto: 10 },
  ];
  const USO_DEFAULT = Object.fromEntries(USO_CATEGORIAS.map((c) => [c.clave, c.defecto]));

  const ETAPAS = {
    idea: 'Idea / validación', mvp: 'MVP en construcción',
    traccion_temprana: 'Tracción temprana', crecimiento: 'Crecimiento',
  };
  const MODELOS = {
    suscripcion: 'Suscripción', transaccional: 'Transaccional', marketplace: 'Marketplace',
    servicios: 'Servicios profesionales', licenciamiento: 'Licenciamiento', otro: 'Otro',
  };
  const MONEDAS = { COP: '$', USD: 'US$' };

  const GUIAS = {
    1: { titulo: 'Identidad y problema', texto: 'Describe el proyecto con claridad. Un inversionista debe entender en 30 segundos qué haces, para quién y qué dolor resuelves.' },
    2: { titulo: 'Modelo de negocio y tracción', texto: 'Explica cómo entra el dinero y qué evidencia tienes hoy (clientes, pilotos, cartas de intención). La tracción reduce el riesgo percibido.' },
    3: { titulo: 'Supuestos financieros', texto: 'Sé conservador y realista: precio, costo variable, gastos fijos y crecimiento. El panel derecho calcula VAN, TIR, payback y punto de equilibrio con Python.' },
    4: { titulo: 'Equipo y uso de fondos', texto: 'Presenta experiencia relevante del equipo y reparte el capital con lógica: producto, ventas y operación deben sostener el plan de 18 meses.' },
    5: { titulo: 'Generación y revisión', texto: 'El orquestador ejecuta cada agente y guarda el avance. Al terminar podrás editar los capítulos, revisar la auditoría y exportar Word, Excel o PDF.' },
  };

  function leerNumero(valor) {
    if (valor === '' || valor === null || valor === undefined) return NaN;
    return Number(String(valor).replace(',', '.'));
  }

  function simboloMoneda(moneda) {
    return MONEDAS[moneda] || '$';
  }

  function formatearNumero(valor, decimales = 0) {
    if (!Number.isFinite(valor)) return '—';
    return new Intl.NumberFormat('es-CO', { minimumFractionDigits: decimales, maximumFractionDigits: decimales }).format(valor);
  }

  function formatearMoneda(valor, moneda = 'COP', decimales = 0) {
    if (!Number.isFinite(valor)) return '—';
    const signo = valor < 0 ? '−' : '';
    return `${signo}${simboloMoneda(moneda)} ${formatearNumero(Math.abs(valor), decimales)}`;
  }

  function formatearCompacto(valor, moneda = 'COP') {
    if (!Number.isFinite(valor)) return '—';
    const signo = valor < 0 ? '−' : '';
    const abs = Math.abs(valor);
    if (abs >= 1e6) return `${signo}${simboloMoneda(moneda)} ${formatearNumero(abs / 1e6, 1)} M`;
    if (abs >= 1e3) return `${signo}${simboloMoneda(moneda)} ${formatearNumero(abs / 1e3, 0)} K`;
    return `${signo}${simboloMoneda(moneda)} ${formatearNumero(abs, 0)}`;
  }

  function formatearFecha(iso) {
    if (!iso) return '—';
    const fecha = new Date(iso);
    if (Number.isNaN(fecha.getTime())) return '—';
    return new Intl.DateTimeFormat('es-CO', { dateStyle: 'medium', timeStyle: 'short' }).format(fecha);
  }

  function plural(n, singular, pluralTxt) {
    return `${n} ${n === 1 ? singular : pluralTxt}`;
  }

  // -------------------------------------------------------------------------
  //  Cliente API
  // -------------------------------------------------------------------------
  class ApiError extends Error {
    constructor(mensaje, status = 0, errores = []) {
      super(mensaje);
      this.name = 'ApiError';
      this.status = status;
      this.errores = errores;
    }
  }

  function mensajeDeDetalle(detalle, status) {
    if (typeof detalle === 'string') return detalle;
    if (detalle && typeof detalle === 'object') {
      if (typeof detalle.mensaje === 'string') return detalle.mensaje;
      if (Array.isArray(detalle)) {
        const partes = detalle.map((e) => (e && e.msg ? `${e.loc ? e.loc.join('.') + ': ' : ''}${e.msg}` : String(e)));
        if (partes.length) return `Datos inválidos: ${partes.slice(0, 2).join(' · ')}`;
      }
      return `Error ${status || ''} en la solicitud.`.trim();
    }
    return status === 404 ? 'Recurso no encontrado.' : 'No se pudo completar la solicitud.';
  }

  async function api(ruta, { method = 'GET', body, raw = false, signal } = {}) {
    const opts = { method, headers: {}, signal };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(ruta, opts);
    } catch (err) {
      if (err && err.name === 'AbortError') throw err;
      throw new ApiError('No se pudo conectar con el servidor. Revisa tu conexión e intenta de nuevo.', 0);
    }
    if (raw) {
      if (!res.ok) {
        let data = null;
        try { data = await res.json(); } catch { /* respuesta no JSON */ }
        const detalle = data ? data.detail : null;
        throw new ApiError(mensajeDeDetalle(detalle, res.status), res.status, detalle && detalle.errores ? detalle.errores : []);
      }
      return res;
    }
    let data = null;
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) {
      try { data = await res.json(); } catch { data = null; }
    }
    if (!res.ok) {
      const detalle = data ? data.detail : null;
      throw new ApiError(
        mensajeDeDetalle(detalle, res.status),
        res.status,
        detalle && Array.isArray(detalle.errores) ? detalle.errores : [],
      );
    }
    return data;
  }

  // -------------------------------------------------------------------------
  //  Navegación entre vistas
  // -------------------------------------------------------------------------
  function mostrarVista(nombre, { scroll = true } = {}) {
    state.vista = nombre;
    $('#vista-inicio').hidden = nombre !== 'inicio';
    $('#vista-wizard').hidden = nombre !== 'wizard';
    $('#vista-resultados').hidden = nombre !== 'resultados';
    $('#vista-pago').hidden = nombre !== 'pago';
    $('#vista-mis-proyectos').hidden = nombre !== 'mis-proyectos';
    const cta = $('#btn-header-cta');
    if (cta) cta.hidden = nombre !== 'inicio';
    document.body.classList.toggle('vista-wizard-activa', nombre === 'wizard');
    if (scroll) window.scrollTo({ top: 0, behavior: 'auto' });
  }

  function abrirInicio() {
    mostrarVista('inicio');
    actualizarBannerContinuar();
    const titulo = $('#hero-titulo');
    if (titulo) titulo.focus({ preventScroll: true });
  }

  // -------------------------------------------------------------------------
  //  Cargar salud del servicio (badge de modo demo / IA conectada)
  // -------------------------------------------------------------------------
  async function cargarSalud() {
    try {
      const salud = await api('/api/health');
      state.demoMode = Boolean(salud.demo_mode);
      state.motoresSalud = salud.modelos || {};
      const badge = $('#badge-modo');
      if (badge) {
        badge.hidden = false;
        if (state.demoMode) {
          badge.className = 'badge badge-demo';
          badge.textContent = 'Modo demo';
          badge.title = 'Sin claves de IA configuradas: investigación y redacción con plantillas locales; finanzas 100 % Python.';
        } else {
          const activos = Object.values(salud.ai_providers || {}).filter(Boolean).length;
          badge.className = 'badge badge-ia';
          badge.textContent = 'IA conectada';
          badge.title = `${activos} proveedor(es) de IA configurado(s). Las finanzas siempre se calculan en Python.`;
        }
      }
    } catch {
      /* El servicio puede estar iniciando; el badge queda oculto. */
    }
  }

  // -------------------------------------------------------------------------
  //  Formulario: leer, llenar, fundadores y uso de fondos
  // -------------------------------------------------------------------------
  function leerDraft() {
    const draft = {};
    for (const id of CAMPOS_TEXTO) {
      const el = document.getElementById(id);
      if (el) draft[id] = el.value;
    }
    draft.fundadores = $$('#fundadores-lista .fundador-fila').map((fila) => ({
      nombre: (fila.querySelector('[data-fundador="nombre"]')?.value || '').trim(),
      rol: (fila.querySelector('[data-fundador="rol"]')?.value || '').trim(),
      experiencia: (fila.querySelector('[data-fundador="experiencia"]')?.value || '').trim(),
    })).filter((f) => f.nombre || f.rol || f.experiencia);
    draft.uso_fondos = {};
    for (const cat of USO_CATEGORIAS) {
      const input = document.getElementById(`uso-${cat.clave}-num`);
      draft.uso_fondos[cat.clave] = input ? input.value : String(USO_DEFAULT[cat.clave]);
    }
    return draft;
  }

  function actualizarSimbolosMoneda() {
    const moneda = $('#moneda')?.value === 'USD' ? 'USD' : 'COP';
    $$('[data-moneda-simbolo]').forEach((el) => { el.textContent = simboloMoneda(moneda); });
  }

  function llenarFormulario(draft) {
    const d = draft || {};
    for (const id of CAMPOS_TEXTO) {
      const el = document.getElementById(id);
      if (!el) continue;
      if (Object.prototype.hasOwnProperty.call(d, id) && d[id] !== null && d[id] !== undefined) {
        el.value = String(d[id]);
      } else {
        el.value = '';
      }
    }
    // Valores por defecto si el borrador no los trae
    if (!$('#pais').value) $('#pais').value = 'Colombia';
    if (!$('#etapa').value) $('#etapa').value = 'mvp';
    if (!$('#modelo_negocio').value) $('#modelo_negocio').value = 'suscripcion';
    if (!$('#moneda').value) $('#moneda').value = 'COP';

    // Fundadores
    const lista = $('#fundadores-lista');
    lista.textContent = '';
    const fundadores = Array.isArray(d.fundadores) ? d.fundadores.filter((f) => f && (f.nombre || f.rol || f.experiencia)) : [];
    if (fundadores.length) fundadores.slice(0, 6).forEach((f) => agregarFundador(f));
    else agregarFundador();
    actualizarBotonesFundadores();

    // Uso de fondos
    const uso = (d.uso_fondos && typeof d.uso_fondos === 'object') ? d.uso_fondos : {};
    for (const cat of USO_CATEGORIAS) {
      const valor = uso[cat.clave] !== undefined && uso[cat.clave] !== null && uso[cat.clave] !== ''
        ? Number(String(uso[cat.clave]).replace(',', '.'))
        : USO_DEFAULT[cat.clave];
      const num = document.getElementById(`uso-${cat.clave}-num`);
      const range = document.getElementById(`uso-${cat.clave}-range`);
      const seguro = Number.isFinite(valor) ? Math.min(100, Math.max(0, valor)) : USO_DEFAULT[cat.clave];
      if (num) num.value = String(seguro);
      if (range) range.value = String(Math.round(seguro));
    }
    actualizarSimbolosMoneda();
    actualizarUsoUI();
    limpiarTodosLosErrores();
  }

  let fundadorUid = 0;
  function agregarFundador(datos = {}) {
    const lista = $('#fundadores-lista');
    if (!lista) return null;
    if ($$('.fundador-fila', lista).length >= 6) {
      toast('Puedes registrar hasta 6 fundadores.', 'error');
      return null;
    }
    const vacio = $('.fundador-vacio', lista);
    if (vacio) vacio.remove();
    const tpl = $('#tpl-fundador');
    const nodo = tpl.content.firstElementChild.cloneNode(true);
    fundadorUid += 1;
    const uid = fundadorUid;
    nodo.setAttribute('role', 'group');
    nodo.setAttribute('aria-label', `Fundador ${$$('.fundador-fila', lista).length + 1}`);
    const mapa = [['nombre', 'nombre'], ['rol', 'rol'], ['experiencia', 'experiencia']];
    for (const [clave] of mapa) {
      const control = nodo.querySelector(`[data-fundador="${clave}"]`);
      const label = control ? control.closest('.campo')?.querySelector('label') : null;
      if (control) {
        const id = `fundador-${uid}-${clave}`;
        control.id = id;
        if (label) { label.htmlFor = id; label.textContent = clave === 'nombre' ? 'Nombre completo' : clave === 'rol' ? 'Rol' : 'Experiencia relevante'; }
        control.value = datos[clave] || '';
      }
    }
    const quitar = nodo.querySelector('.btn-quitar-fundador');
    if (quitar) {
      quitar.addEventListener('click', () => {
        const fila = quitar.closest('.fundador-fila');
        if (fila) fila.remove();
        if (!$$('.fundador-fila', lista).length) renderVacioFundadores();
        actualizarBotonesFundadores();
        programarAutosave();
        anunciar('Fundador eliminado.');
      });
    }
    lista.append(nodo);
    return nodo;
  }

  function renderVacioFundadores() {
    const lista = $('#fundadores-lista');
    if (!lista || $$('.fundador-fila', lista).length) return;
    if ($('.fundador-vacio', lista)) return;
    lista.append(h('p', { class: 'fundador-vacio', text: 'Aún no has añadido fundadores. Puedes continuar sin equipo registrado, aunque los inversionistas suelen valorarlo.' }));
  }

  function actualizarBotonesFundadores() {
    const cantidad = $$('#fundadores-lista .fundador-fila').length;
    const btn = $('#btn-agregar-fundador');
    if (btn) {
      btn.disabled = cantidad >= 6;
      btn.textContent = cantidad >= 6 ? 'Máximo 6 fundadores' : '+ Añadir fundador';
    }
  }

  function leerUso() {
    const uso = {};
    let total = 0;
    for (const cat of USO_CATEGORIAS) {
      const input = document.getElementById(`uso-${cat.clave}-num`);
      const val = Math.max(0, Math.min(100, leerNumero(input?.value ?? '') || 0));
      uso[cat.clave] = val;
      total += val;
    }
    return { uso, total };
  }

  function actualizarUsoUI() {
    const { uso, total } = leerUso();
    const moneda = $('#moneda')?.value === 'USD' ? 'USD' : 'COP';
    const capital = leerNumero($('#capital_solicitado')?.value ?? '');
    const hayCapital = Number.isFinite(capital) && capital > 0;
    for (const cat of USO_CATEGORIAS) {
      const monto = $('[data-uso-monto="' + cat.clave + '"]');
      if (!monto) continue;
      monto.textContent = hayCapital ? formatearMoneda(capital * (uso[cat.clave] / 100), moneda) : '—';
    }
    const totalEl = $('#uso-total');
    if (!totalEl) return;
    const valido = Math.abs(total - 100) <= UMBRAL_SUMA;
    const redondeado = Math.round(total * 10) / 10;
    totalEl.classList.toggle('invalido', !valido);
    totalEl.classList.toggle('ok', valido);
    totalEl.textContent = '';
    totalEl.append(
      document.createTextNode(`Total asignado: ${formatearNumero(redondeado, redondeado % 1 ? 1 : 0)} %`),
      valido ? ' · suma correcta.' : ' · debe sumar 100 % (±0,5).',
    );
    if (valido) {
      for (const cat of USO_CATEGORIAS) {
        const input = document.getElementById(`uso-${cat.clave}-num`);
        if (input && input.getAttribute('aria-invalid') === 'true') limpiarErrorCampo(input);
      }
    }
  }

  // -------------------------------------------------------------------------
  //  Validación accesible (por paso)
  // -------------------------------------------------------------------------
  function contenedorCampo(input) {
    return input.closest('.campo');
  }

  function mostrarErrorCampo(input, mensaje) {
    const filaUso = input.closest('.uso-fila');
    const campo = contenedorCampo(input);
    const contenedor = campo || filaUso;
    if (!contenedor) return;
    let error = contenedor.querySelector('.error-campo');
    if (!error) {
      error = h('p', { class: 'error-campo' });
      if (filaUso) {
        filaUso.append(error);
      } else {
        const ancla = campo.querySelector('.input-affix') || input;
        ancla.insertAdjacentElement('afterend', error);
      }
    }
    const baseId = input.id || `campo-${Math.random().toString(36).slice(2, 8)}`;
    const errorId = `err-${baseId}`;
    error.id = errorId;
    error.textContent = mensaje;
    // Quitar anuncios role=alert duplicados: usar el anunciador global
    input.setAttribute('aria-invalid', 'true');
    const descritos = new Set((input.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean));
    descritos.add(errorId);
    if (input.dataset.describedbyBase === undefined) {
      input.dataset.describedbyBase = (input.getAttribute('aria-describedby') || '').trim();
    }
    input.setAttribute('aria-describedby', Array.from(descritos).join(' '));
  }

  function limpiarErrorCampo(input) {
    const campo = contenedorCampo(input);
    const contenedor = campo || input.closest('.uso-fila');
    if (!contenedor) return;
    const error = contenedor.querySelector('.error-campo');
    if (error) error.remove();
    input.removeAttribute('aria-invalid');
    if (input.dataset.describedbyBase !== undefined) {
      const base = input.dataset.describedbyBase;
      if (base) input.setAttribute('aria-describedby', base);
      else input.removeAttribute('aria-describedby');
      delete input.dataset.describedbyBase;
    }
  }

  function limpiarTodosLosErrores() {
    $$('.error-campo').forEach((e) => e.remove());
    $$('[aria-invalid="true"]').forEach((el) => {
      el.removeAttribute('aria-invalid');
      if (el.dataset.describedbyBase !== undefined) {
        if (el.dataset.describedbyBase) el.setAttribute('aria-describedby', el.dataset.describedbyBase);
        else el.removeAttribute('aria-describedby');
        delete el.dataset.describedbyBase;
      }
    });
    const total = $('#uso-total');
    if (total) total.classList.remove('invalido');
  }

  function etiquetaDeCampo(input) {
    if (input.id) {
      const label = document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
      if (label && label.textContent.trim()) return label.textContent.replace(/\s*\(opcional\)\s*$/i, '').trim();
    }
    const campo = contenedorCampo(input);
    const label = campo ? campo.querySelector('label') : null;
    return (label && label.textContent.trim()) || input.name || 'Campo';
  }

  function validarControl(input) {
    const etiqueta = etiquetaDeCampo(input);
    const raw = (input.value || '').trim();
    const esTexto = input.tagName === 'TEXTAREA' || input.type === 'text' || input.tagName === 'SELECT';
    if (input.required) {
      if (esTexto && !raw) return `${etiqueta}: este campo es obligatorio.`;
      if (!esTexto && raw === '') return `${etiqueta}: este campo es obligatorio.`;
    }
    if (raw === '') return null;
    if (input.type === 'number') {
      const num = leerNumero(raw);
      if (!Number.isFinite(num) || input.validity.badInput) return `${etiqueta}: ingresa un número válido.`;
      const min = input.getAttribute('min');
      const max = input.getAttribute('max');
      if (min !== null && min !== '' && num < Number(min)) {
        return Number(min) === 0 ? `${etiqueta}: debe ser mayor o igual que 0.` : `${etiqueta}: debe ser al menos ${formatearNumero(Number(min), Number.isInteger(Number(min)) ? 0 : 1)}.`;
      }
      if (max !== null && max !== '' && num > Number(max)) {
        return `${etiqueta}: debe ser como máximo ${formatearNumero(Number(max), Number.isInteger(Number(max)) ? 0 : 1)}.`;
      }
      if (input.step === '1' && !Number.isInteger(num)) return `${etiqueta}: ingresa un número entero.`;
      return null;
    }
    const minL = Number(input.getAttribute('minlength') || 0);
    const maxL = Number(input.getAttribute('maxlength') || 0);
    if (minL && raw.length < minL) return `${etiqueta}: debe tener al menos ${minL} caracteres.`;
    if (maxL && input.value.length > maxL) return `${etiqueta}: no puede superar ${maxL} caracteres.`;
    return null;
  }

  function camposDelPaso(paso) {
    const fieldset = document.querySelector(`.paso[data-paso="${paso}"]`);
    if (!fieldset) return [];
    return $$('input, select, textarea', fieldset).filter((el) => !el.disabled && el.type !== 'hidden' && el.type !== 'button' && !el.closest('template'));
  }

  function validarPaso(paso, { focus = true, anunciarErrores = true } = {}) {
    const errores = [];
    let primero = null;
    if (paso === 4) {
      // Fundadores: nombre obligatorio si la fila tiene datos; máximo 6
      for (const fila of $$('#fundadores-lista .fundador-fila')) {
        const nombre = fila.querySelector('[data-fundador="nombre"]');
        const rol = fila.querySelector('[data-fundador="rol"]');
        const exp = fila.querySelector('[data-fundador="experiencia"]');
        const tieneDatos = [nombre, rol, exp].some((c) => c && c.value.trim() !== '');
        if (nombre) {
          if (tieneDatos && !nombre.value.trim()) {
            const msg = 'Nombre del fundador: completa el nombre o elimina la fila.';
            errores.push(msg);
            mostrarErrorCampo(nombre, msg);
            if (!primero) primero = nombre;
          } else {
            limpiarErrorCampo(nombre);
          }
        }
      }
      const { total } = leerUso();
      if (Math.abs(total - 100) > UMBRAL_SUMA) {
        const msg = `Uso de fondos: la suma actual es ${formatearNumero(Math.round(total * 10) / 10, 1)} % y debe ser 100 % (±0,5).`;
        errores.push(msg);
        const primerUso = $('#uso-equipo-num');
        if (primerUso) {
          mostrarErrorCampo(primerUso, msg);
          if (!primero) primero = primerUso;
        }
      } else {
        USO_CATEGORIAS.forEach((cat) => {
          const input = document.getElementById(`uso-${cat.clave}-num`);
          if (input) limpiarErrorCampo(input);
        });
      }
    } else {
      for (const input of camposDelPaso(paso)) {
        if (input.closest('#fundadores-lista')) continue;
        const msg = validarControl(input);
        if (msg) {
          errores.push(msg);
          mostrarErrorCampo(input, msg);
          if (!primero) primero = input;
        } else {
          limpiarErrorCampo(input);
        }
      }
    }
    if (errores.length && focus && primero) {
      const fieldset = primero.closest('.paso');
      if (fieldset && fieldset.hidden) {
        // El paso destino está oculto: primero hay que mostrarlo (lo gestiona quien llama)
      }
      primero.focus();
      primero.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
    if (errores.length && anunciarErrores) {
      anunciar(`Hay ${plural(errores.length, 'campo por corregir', 'campos por corregir')}. ${errores[0]}`);
    }
    return { ok: errores.length === 0, errores, primero };
  }

  function validarTodosLosPasos() {
    const porPaso = [];
    for (let n = 1; n <= 4; n += 1) {
      const res = validarPaso(n, { focus: false, anunciarErrores: false });
      if (!res.ok) porPaso.push({ paso: n, ...res });
    }
    return porPaso;
  }

  function enlazarLimpiarError(input) {
    if (!input || input.dataset.limpiaError === '1') return;
    input.dataset.limpiaError = '1';
    const revisar = () => {
      if (input.getAttribute('aria-invalid') !== 'true') return;
      if (input.closest('#fundadores-lista')) {
        const fila = input.closest('.fundador-fila');
        const nombre = fila ? fila.querySelector('[data-fundador="nombre"]') : null;
        if (nombre && nombre.value.trim()) limpiarErrorCampo(nombre);
      } else if (!validarControl(input)) {
        limpiarErrorCampo(input);
      }
    };
    input.addEventListener('input', revisar);
    input.addEventListener('change', revisar);
  }

  // -------------------------------------------------------------------------
  //  Simulación financiera en vivo
  // -------------------------------------------------------------------------
  function programarSimulacion(demora = 500) {
    window.clearTimeout(state.simTimer);
    state.simTimer = window.setTimeout(() => { simularAhora(); }, demora);
  }

  function setKpi(id, valor, sub, clase = '') {
    const el = document.getElementById(`kpi-${id}`);
    if (!el) return;
    el.textContent = valor;
    el.classList.remove('positivo', 'negativo');
    if (clase) el.classList.add(clase);
    const subEl = el.closest('.kpi')?.querySelector('.kpi-sub');
    if (subEl && sub !== undefined) subEl.textContent = sub;
  }

  function pintarSimulacion(fin) {
    if (!fin || !fin.formato) {
      setKpi('van', '—', 'Valor actual neto a 5 años');
      setKpi('tir', '—', 'Tasa interna de retorno');
      setKpi('payback', '—', 'Recuperación de la inversión');
      setKpi('equilibrio', '—', 'Clientes por mes');
      setKpi('ltvcac', '—', 'Retorno por cliente adquirido');
      setKpi('capital', '—', 'Monto a levantar');
      actualizarUsoUI();
      return;
    }
    const f = fin.formato;
    const ind = fin.indicadores || {};
    const vanClase = Number.isFinite(ind.van) ? (ind.van >= 0 ? 'positivo' : 'negativo') : '';
    setKpi('van', f.van || 'N/D', `Tasa de descuento ${f.tasa_descuento || '—'}`, vanClase);
    setKpi('tir', f.tir || 'N/D', 'Sobre flujo de caja + valor terminal', (f.tir && f.tir !== 'N/D') ? 'positivo' : '');
    setKpi('payback', f.payback || 'N/D', `Payback descontado: ${f.payback_descontado || 'N/D'}`);
    setKpi('equilibrio', f.punto_equilibrio_clientes || 'N/D', f.punto_equilibrio_mes || 'Clientes por mes');
    setKpi('ltvcac', f.ltv_cac || 'N/D', `LTV ${f.ltv || 'N/D'} · CAC ${f.cac || 'N/D'}`,
      (fin.unit_economics && fin.unit_economics.ltv_cac >= 3) ? 'positivo' : '');
    setKpi('capital', f.capital_solicitado || 'N/D', `Inversión inicial: ${f.inversion_inicial || 'N/D'}`);
    actualizarUsoUI();
  }

  async function simularAhora() {
    if (!state.proyectoId) {
      pintarSimulacion(null);
      return;
    }
    const seq = ++state.simSeq;
    const draft = leerDraft();
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}/simular`, { method: 'POST', body: draft });
      if (seq !== state.simSeq) return;
      const estadoEl = $('#sim-estado');
      const erroresEl = $('#sim-errores');
      if (data.disponible && data.resultado) {
        state.simulacion = data.resultado;
        pintarSimulacion(data.resultado);
        if (estadoEl) estadoEl.textContent = 'Proyección actualizada con tus supuestos actuales.';
        if (erroresEl) { erroresEl.hidden = true; erroresEl.textContent = ''; }
      } else {
        state.simulacion = null;
        pintarSimulacion(null);
        if (estadoEl) estadoEl.textContent = 'Completa los supuestos financieros para ver la proyección:';
        if (erroresEl) {
          erroresEl.textContent = '';
          (data.errores || []).slice(0, 5).forEach((e) => {
            erroresEl.append(h('li', { text: `${e.etiqueta || e.campo || 'Campo'}: ${e.mensaje || ''}` }));
          });
          erroresEl.hidden = !(data.errores || []).length;
        }
      }
    } catch (err) {
      if (seq !== state.simSeq) return;
      if (err instanceof ApiError) {
        const estadoEl = $('#sim-estado');
        if (estadoEl) estadoEl.textContent = 'No se pudo calcular la proyección en vivo en este momento.';
      }
    }
  }

  // -------------------------------------------------------------------------
  //  Pasos del wizard
  // -------------------------------------------------------------------------
  function actualizarGuia(paso) {
    const guia = GUIAS[paso] || GUIAS[1];
    const t = $('#guia-titulo');
    const p = $('#guia-texto');
    if (t) t.textContent = guia.titulo;
    if (p) p.textContent = guia.texto;
  }

  function renderResumenPaso5() {
    const cont = $('#resumen-paso5');
    if (!cont) return;
    const d = leerDraft();
    const moneda = d.moneda === 'USD' ? 'USD' : 'COP';
    const capital = leerNumero(d.capital_solicitado);
    const precio = leerNumero(d.precio_promedio);
    const fundadores = d.fundadores.length;
    const items = [
      ['Proyecto', d.nombre_proyecto || '—'],
      ['Sector', d.sector || '—'],
      ['Etapa', ETAPAS[d.etapa] || d.etapa || '—'],
      ['Ubicación', [d.ciudad, d.pais].filter(Boolean).join(', ') || '—'],
      ['Modelo', MODELOS[d.modelo_negocio] || d.modelo_negocio || '—'],
      ['Capital a levantar', Number.isFinite(capital) ? formatearMoneda(capital, moneda) : '—'],
      ['Precio promedio', Number.isFinite(precio) ? formatearMoneda(precio, moneda) : '—'],
      ['Fundadores', fundadores ? plural(fundadores, 'fundador', 'fundadores') : 'Sin registrar'],
    ];
    cont.textContent = '';
    for (const [label, valor] of items) {
      cont.append(h('div', {}, h('span', { text: label }), h('strong', { text: valor })));
    }
  }

  function irAPaso(paso, { focus = true } = {}) {
    const destino = Math.min(5, Math.max(1, Number(paso) || 1));
    state.paso = destino;
    $$('.paso').forEach((fs) => { fs.hidden = Number(fs.dataset.paso) !== destino; });
    $$('#stepper-wizard .stepper-paso').forEach((btn) => {
      const n = Number(btn.dataset.irPaso);
      if (n === destino) btn.setAttribute('aria-current', 'step');
      else btn.removeAttribute('aria-current');
      btn.classList.toggle('completado', n < destino);
    });
    const texto = `Paso ${destino} de 5`;
    const contador = $('#wizard-contador');
    if (contador) contador.textContent = texto;
    const navPaso = $('#wizard-nav-paso');
    if (navPaso) navPaso.textContent = texto;
    const progreso = $('#progreso-wizard');
    if (progreso) {
      progreso.value = destino;
      progreso.textContent = texto;
      progreso.setAttribute('aria-valuetext', texto);
    }
    const btnAnterior = $('#btn-anterior');
    const btnSiguiente = $('#btn-siguiente');
    if (btnAnterior) btnAnterior.disabled = destino === 1;
    if (btnSiguiente) {
      btnSiguiente.hidden = destino === 5;
      btnSiguiente.textContent = destino === 4 ? 'Ir a generar →' : 'Siguiente →';
    }
    actualizarGuia(destino);
    if (destino === 5) {
      renderResumenPaso5();
      sincronizarPaso5();
    }
    if (focus) {
      const heading = document.getElementById(`titulo-paso-${destino}`);
      if (heading) {
        heading.focus({ preventScroll: true });
        heading.scrollIntoView({ block: 'start', behavior: 'auto' });
        window.scrollBy(0, -90);
      }
    }
  }

  async function asegurarProyecto() {
    if (state.proyectoId && state.proyecto) return state.proyecto;
    if (!state.cliente) {
      try {
        const data = await api('/api/clientes/me');
        state.cliente = data.cliente;
      } catch {
        mostrarRegistro(() => abrirWizard());
        return;
      }
    }
    if (state.proyectoId) {
      const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}`);
      state.proyecto = data.proyecto;
      if (!data.proyecto.paid) {
        mostrarPago();
        return;
      }
      registrarProyecto(state.proyectoId);
      return data.proyecto;
    }
    const draft = leerDraft();
    const titulo = (draft.nombre_proyecto || '').trim() || 'Proyecto sin título';
    const data = await api('/api/proyectos/crear', { method: 'POST', body: { titulo, input: draft } });
    state.proyecto = data.proyecto;
    state.proyectoId = data.proyecto.id;
    try { localStorage.setItem(STORAGE_KEY, state.proyectoId); } catch { /* almacenamiento no disponible */ }
    registrarProyecto(state.proyectoId);
    return data.proyecto;
  }

  async function crearProyectoDesdeCambio() {
    if (state.proyectoId || state.creandoProyecto) return;
    state.creandoProyecto = true;
    try {
      await asegurarProyecto();
      await guardarBorrador(true);
      await cargarListaProyectos();
    } catch (err) {
      if (err instanceof ApiError && err.status !== 0) {
        toast(`No se pudo guardar el proyecto: ${err.message}`, 'error');
      }
    } finally {
      state.creandoProyecto = false;
    }
  }

  async function guardarBorrador(silencioso = true) {
    if (!state.proyectoId) return true;
    if (state.autosaveEnCurso) {
      state.autosavePendiente = true;
      return true;
    }
    state.autosaveEnCurso = true;
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}/borrador`, {
        method: 'PUT',
        body: { input: leerDraft(), paso_actual: state.paso },
      });
      state.proyecto = data.proyecto;
      return true;
    } catch (err) {
      if (!silencioso) throw err;
      if (err instanceof ApiError && err.status !== 0) toast(`No se pudo guardar el borrador: ${err.message}`, 'error');
      return false;
    } finally {
      state.autosaveEnCurso = false;
      if (state.autosavePendiente) {
        state.autosavePendiente = false;
        programarAutosave(300);
      }
    }
  }

  function programarAutosave(demora = 900) {
    if (state.vista !== 'wizard' || !state.proyectoId || state.ejecutando) return;
    window.clearTimeout(state.autosaveTimer);
    state.autosaveTimer = window.setTimeout(() => { guardarBorrador(true); }, demora);
  }

  async function irSiguiente() {
    if (state.ejecutando) return;
    // Al salir del paso 2, reutilizar clientes actuales como clientes iniciales si está vacío
    if (state.paso === 2) {
      const iniciales = $('#clientes_iniciales');
      const actuales = leerNumero($('#clientes_actuales')?.value ?? '');
      if (iniciales && iniciales.value.trim() === '' && Number.isFinite(actuales) && actuales >= 1) {
        iniciales.value = String(Math.round(actuales));
      }
    }
    const validacion = validarPaso(state.paso, { focus: true, anunciarErrores: true });
    if (!validacion.ok) return;
    if (state.paso >= 4) {
      // Asegurar que todo el formulario sea válido antes de llegar al paso 5
      const fallos = validarTodosLosPasos();
      if (fallos.length) {
        const primero = fallos[0];
        irAPaso(primero.paso, { focus: false });
        validarPaso(primero.paso, { focus: true, anunciarErrores: true });
        return;
      }
    }
    const btn = $('#btn-siguiente');
    if (btn) btn.disabled = true;
    try {
      await asegurarProyecto();
      await guardarBorrador(false);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'No se pudo guardar el avance. Intenta de nuevo.', 'error');
      return;
    } finally {
      if (btn) btn.disabled = false;
    }
    irAPaso(state.paso + 1);
    if (state.paso === 3 || state.paso === 4) simularAhora();
    if (state.paso === 4) actualizarUsoUI();
  }

  async function irAIndicePaso(destino) {
    if (state.ejecutando) return;
    const n = Number(destino) || 1;
    if (n === state.paso) return;
    if (n < state.paso) {
      irAPaso(n);
      return;
    }
    for (let p = state.paso; p < n; p += 1) {
      if (p === 2) {
        const iniciales = $('#clientes_iniciales');
        const actuales = leerNumero($('#clientes_actuales')?.value ?? '');
        if (iniciales && iniciales.value.trim() === '' && Number.isFinite(actuales) && actuales >= 1) {
          iniciales.value = String(Math.round(actuales));
        }
      }
      const res = validarPaso(p, { focus: false, anunciarErrores: false });
      if (!res.ok) {
        irAPaso(p, { focus: false });
        validarPaso(p, { focus: true, anunciarErrores: true });
        return;
      }
    }
    try {
      await asegurarProyecto();
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'No se pudo crear el proyecto.', 'error');
      return;
    }
    irAPaso(n);
    if (n === 3 || n === 4) simularAhora();
    if (n === 4) actualizarUsoUI();
  }
  // -------------------------------------------------------------------------
  //  Pipeline de generación (paso 5) y generación de resultados
  // -------------------------------------------------------------------------
  const FASES = [
    {
      clave: 'extraccion', paso: 1, hito: 25, rango: [5, 22],
      mensajes: () => ['Validando y estructurando datos con Mistral…', 'Detectando vacíos críticos y calidad de la información…'],
    },
    {
      clave: 'mercado', paso: 2, hito: 50, rango: [27, 47],
      mensajes: (d) => [`Analizando mercado en ${d.pais || 'tu país'} con Gemini…`, 'Buscando fuentes verificables, competidores y normativa…'],
    },
    {
      clave: 'finanzas', paso: 3, hito: 70, rango: [52, 66],
      mensajes: () => ['Calculando VAN y TIR…', 'Proyectando P&G, flujo de caja y punto de equilibrio…', 'Calculando LTV, CAC y payback…'],
    },
    {
      clave: 'editorial', paso: 4, hito: 96, rango: [73, 93],
      mensajes: () => ['Redactando tesis de inversión, riesgos y hoja de ruta…', 'Ensamblando capítulos y guion de pitch…', 'Auditando coherencia financiera…'],
    },
  ];

  function setProgresoPipeline(valor) {
    const p = $('#progreso-pipeline');
    if (!p) return;
    const v = Math.max(0, Math.min(100, Math.round(valor)));
    p.value = v;
    p.textContent = `${v} %`;
  }

  function animarProgresoHasta(tope) {
    window.clearInterval(state.progresoTimer);
    state.progresoTimer = window.setInterval(() => {
      const p = $('#progreso-pipeline');
      if (!p) return;
      const actual = Number(p.value) || 0;
      if (actual >= tope) {
        window.clearInterval(state.progresoTimer);
        state.progresoTimer = null;
        return;
      }
      setProgresoPipeline(Math.min(tope, actual + 1));
    }, 900);
  }

  function detenerAnimacionProgreso() {
    window.clearInterval(state.progresoTimer);
    state.progresoTimer = null;
  }

  function setEstadoEjecucion(texto) {
    const el = $('#estado-ejecucion');
    if (el) el.textContent = texto;
  }

  function marcarFase(clave, estado) {
    const li = document.querySelector(`#stepper-ejecucion li[data-fase="${clave}"]`);
    if (!li) return;
    li.classList.remove('activo', 'completado', 'error');
    if (estado) li.classList.add(estado);
  }

  function prepararFasesHasta(pasoCompletado) {
    for (const fase of FASES) {
      if (fase.paso <= pasoCompletado) marcarFase(fase.clave, 'completado');
      else marcarFase(fase.clave, '');
    }
    if (pasoCompletado >= 4) marcarFase('listo', 'completado');
    else marcarFase('listo', '');
  }

  function sincronizarPaso5() {
    if (state.ejecutando) return;
    const ed = state.proyecto?.estado_pipeline?.resultados?.editorial;
    const errBox = $('#error-ejecucion');
    if (errBox) errBox.hidden = true;
    const btn = $('#btn-generar');
    const acciones = $('#acciones-post-pipeline');
    if (ed && state.pasoFallido <= 1) {
      prepararFasesHasta(4);
      setProgresoPipeline(100);
      setEstadoEjecucion('Plan generado y guardado. Puedes revisarlo, editarlo o regenerarlo con los datos actuales.');
      if (btn) { btn.disabled = false; btn.textContent = 'Regenerar plan'; }
      if (acciones) acciones.hidden = false;
      return;
    }
    if (acciones) acciones.hidden = true;
    if (state.pasoFallido > 1) {
      const hechos = state.pasoFallido - 1;
      prepararFasesHasta(hechos);
      setProgresoPipeline(FASES[hechos - 1]?.hito || 0);
      setEstadoEjecucion(`Algunas fases ya están guardadas. Puedes continuar desde la fase ${state.pasoFallido}.`);
      if (btn) { btn.disabled = false; btn.textContent = 'Continuar generación'; }
      return;
    }
    prepararFasesHasta(0);
    setProgresoPipeline(0);
    setEstadoEjecucion('Listo para comenzar. Verifica el resumen y pulsa «Generar plan».');
    if (btn) { btn.disabled = false; btn.textContent = 'Generar plan'; }
  }

  function mostrarErrorEjecucion(err) {
    const box = $('#error-ejecucion');
    if (!box) return;
    box.textContent = '';
    const mensaje = err instanceof ApiError ? err.message : 'Ocurrió un error inesperado durante la generación.';
    box.append(h('strong', { text: 'No se pudo completar esta fase. ' }), document.createTextNode(mensaje));
    const errores = (err instanceof ApiError && Array.isArray(err.errores)) ? err.errores : [];
    if (errores.length) {
      const ul = h('ul', {});
      errores.slice(0, 8).forEach((e) => {
        const etiqueta = e.etiqueta || e.campo || 'Campo';
        ul.append(h('li', { text: `${etiqueta}: ${e.mensaje || ''}` }));
      });
      box.append(ul);
    }
    const pista = h('p', { class: 'ayuda', style: 'margin-top:8px', text: 'Tu avance quedó guardado. Revisa el mensaje y pulsa de nuevo para reintentar.' });
    box.append(pista);
    box.hidden = false;
  }

  async function generarPlan() {
    if (state.ejecutando) return;
    // 1. Validar todo el formulario (pasos 1 a 4)
    const fallos = validarTodosLosPasos();
    if (fallos.length) {
      const primero = fallos[0];
      irAPaso(primero.paso, { focus: false });
      validarPaso(primero.paso, { focus: true, anunciarErrores: true });
      toast('Revisa los campos marcados antes de generar el plan.', 'error');
      return;
    }
    const edPrevio = state.proyecto?.estado_pipeline?.resultados?.editorial;
    const generandoDeNuevo = Boolean(edPrevio);
    if (generandoDeNuevo) state.pasoFallido = 1;
    const inicio = Math.min(Math.max(state.pasoFallido || 1, 1), 4);
    const draft = leerDraft();

    const btn = $('#btn-generar');
    const errBox = $('#error-ejecucion');
    const acciones = $('#acciones-post-pipeline');
    if (errBox) errBox.hidden = true;
    if (acciones) acciones.hidden = true;
    if (btn) btn.disabled = true;

    // 2. Asegurar proyecto y borrador persistidos
    try {
      await asegurarProyecto();
      await guardarBorrador(false);
    } catch (err) {
      if (btn) btn.disabled = false;
      mostrarErrorEjecucion(err);
      return;
    }

    // 3. Preparar UI de ejecución
    state.ejecutando = true;
    if (btn) btn.textContent = 'Generando…';
    const hitoPrevio = inicio === 1 ? 0 : FASES[inicio - 2].hito;
    prepararFasesHasta(inicio - 1);
    setProgresoPipeline(hitoPrevio);
    setEstadoEjecucion('Iniciando orquestador…');
    anunciar('Generación iniciada. Ejecutando agentes en secuencia.');

    try {
      for (let paso = inicio; paso <= 4; paso += 1) {
        const fase = FASES[paso - 1];
        marcarFase(fase.clave, 'activo');
        const mensajes = fase.mensajes(draft);
        let indiceMsg = 0;
        setEstadoEjecucion(mensajes[0]);
        const rotador = mensajes.length > 1
          ? window.setInterval(() => {
            indiceMsg = (indiceMsg + 1) % mensajes.length;
            setEstadoEjecucion(mensajes[indiceMsg]);
          }, 4200)
          : null;
        animarProgresoHasta(fase.rango[1]);

        try {
          const body = paso === 1 ? { input: draft } : undefined;
          const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}/paso-${paso}`, { method: 'POST', body });
          if (data && data.proyecto) state.proyecto = data.proyecto;
          detenerAnimacionProgreso();
          if (rotador) window.clearInterval(rotador);
          setProgresoPipeline(fase.hito);
          marcarFase(fase.clave, 'completado');
        } catch (err) {
          detenerAnimacionProgreso();
          if (rotador) window.clearInterval(rotador);
          marcarFase(fase.clave, 'error');
          state.pasoFallido = paso;
          state.ejecutando = false;
          setEstadoEjecucion(`La fase ${paso} no se pudo completar. Revisa el detalle y reintenta.`);
          mostrarErrorEjecucion(err);
          if (btn) {
            btn.disabled = false;
            btn.textContent = paso > 1 ? `Reintentar desde la fase ${paso}` : 'Reintentar generación';
          }
          anunciar(`Error en la generación: ${err instanceof ApiError ? err.message : 'error inesperado'}`);
          // Sincronizar el estado real guardado (las fases previas sí quedaron persistidas)
          try {
            const fresco = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}`);
            state.proyecto = fresco.proyecto;
          } catch { /* sin conexión: conservamos el estado local */ }
          return;
        }
      }

      // 4. Éxito
      marcarFase('listo', 'completado');
      setProgresoPipeline(100);
      setEstadoEjecucion('Plan listo: capítulos, pitch y auditoría disponibles para revisión.');
      state.pasoFallido = 1;
      state.ejecutando = false;
      if (acciones) acciones.hidden = false;
      if (btn) { btn.disabled = false; btn.textContent = 'Regenerar plan'; }
      anunciar('Plan generado correctamente. Ya puedes revisarlo y exportarlo.');
      const btnVer = $('#btn-ver-resultados');
      if (btnVer) btnVer.focus();
    } finally {
      detenerAnimacionProgreso();
      state.ejecutando = false;
    }
  }

  // -------------------------------------------------------------------------
  //  Utilidades de renderizado de resultados
  // -------------------------------------------------------------------------
  function limpiar(nodo) {
    if (nodo) nodo.textContent = '';
    return nodo;
  }

  function parrafo(texto, clase = '') {
    return h('p', { class: clase || null, text: texto || '' });
  }

  function p(texto, clase = '') {
    if (texto === 'vacio') return parrafo(clase, 'vacio');
    return parrafo(texto, clase);
  }

  function lista(items, clase = 'lista-simple') {
    if (!items || !items.length) return null;
    return h('ul', { class: clase }, items.map((t) => h('li', { text: String(t) })));
  }

  function pillTexto(texto, clase = '') {
    return h('span', { class: `pill ${clase}`.trim(), text: texto });
  }

  function crearTarjetaMini(label, valor, sub = '') {
    return h('div', { class: 'mini-card' },
      h('p', { class: 'mini-label', text: label }),
      h('p', { class: 'mini-valor', text: valor }),
      sub ? h('p', { class: 'mini-sub', text: sub }) : null,
    );
  }

  function crearTabla({ columnas, filas, caption = '', ariaLabel = '', clase = '', filaHeader = true }) {
    const table = h('table', { class: `data-table ${clase}`.trim() });
    if (caption) table.append(h('caption', { text: caption }));
    const thead = h('thead', {}, h('tr', {}, columnas.map((c) => h('th', { scope: 'col', text: c }))));
    const tbody = h('tbody', {});
    for (const fila of filas) {
      const esArreglo = Array.isArray(fila);
      const celdas = esArreglo ? fila : fila.celdas;
      const tr = h('tr', { class: !esArreglo && fila.clase ? fila.clase : null });
      celdas.forEach((celda, i) => {
        const obj = (celda && typeof celda === 'object') ? celda : { texto: celda };
        const tag = (i === 0 && filaHeader && (esArreglo || fila.filaHeader !== false)) ? 'th' : 'td';
        const attrs = {};
        if (tag === 'th') attrs.scope = 'row';
        if (obj.clase) attrs.class = obj.clase;
        attrs.text = obj.texto === null || obj.texto === undefined ? '' : String(obj.texto);
        tr.append(h(tag, attrs));
      });
      tbody.append(tr);
    }
    table.append(thead, tbody);
    return h('div', {
      class: 'tabla-wrap', tabindex: '0', role: 'region',
      'aria-label': ariaLabel || caption || 'Tabla de datos',
    }, table);
  }

  function cifraMonetaria(valor, moneda) {
    if (!Number.isFinite(Number(valor))) return '—';
    const v = Number(valor);
    const signo = v < 0 ? '−' : '';
    return `${signo}${simboloMoneda(moneda)} ${formatearNumero(Math.abs(v), 0)}`;
  }

  function porcentaje(valor, decimales = 1) {
    if (!Number.isFinite(Number(valor))) return '—';
    const v = Number(valor);
    return `${v < 0 ? '−' : ''}${formatearNumero(Math.abs(v), decimales)} %`;
  }

  function claseSigno(valor) {
    return Number(valor) < 0 ? 'num-neg' : 'num-pos';
  }

  // -------------------------------------------------------------------------
  //  Resultados: carga y render principal
  // -------------------------------------------------------------------------
  function mostrarRegistro(callback = null) {
    state.registroPendiente = callback;
    const dialog = $('#dialog-registro');
    if (dialog && !dialog.open) dialog.showModal();
  }

  async function registrarCliente(ev) {
    ev.preventDefault();
    const nombre = $('#registro-nombre')?.value.trim() || '';
    const email = $('#registro-email')?.value.trim() || '';
    const whatsapp = $('#registro-whatsapp')?.value.trim() || '';
    const estado = $('#registro-estado');
    if (nombre.length < 2 || !email.includes('@') || whatsapp.length < 7) {
      if (estado) estado.textContent = 'Completa nombre, correo y WhatsApp válidos.';
      return;
    }
    try {
      const data = await api('/api/clientes/registrar', {
        method: 'POST',
        body: { nombre, email, whatsapp },
      });
      state.cliente = data.cliente;
      const dialog = $('#dialog-registro');
      if (dialog?.open) dialog.close();
      const callback = state.registroPendiente;
      state.registroPendiente = null;
      if (callback) callback();
    } catch (err) {
      if (estado) estado.textContent = err instanceof ApiError ? err.message : 'No se pudo registrar.';
    }
  }

  async function mostrarPago() {
    if (!state.proyectoId) return;
    mostrarVista('pago');
    const keyEl = $('#pago-breb-key');
    const estado = $('#pago-estado');
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}/pago/solicitar`, { method: 'POST' });
      if (keyEl) keyEl.textContent = data.pago.bre_b_key || 'Llave Bre-B pendiente de configuración';
      if (data.pago.estado === 'approved') {
        if (estado) estado.textContent = 'Pago aprobado. Desbloqueando tu plan…';
        verResultados();
      } else if (data.pago.estado === 'pending' && data.pago.referencia) {
        if (estado) estado.textContent = 'Comprobante enviado. Espera la aprobación manual.';
      }
    } catch (err) {
      if (estado) estado.textContent = err instanceof ApiError ? err.message : 'No se pudo preparar el pago.';
    }
  }

  async function enviarComprobante(ev) {
    ev.preventDefault();
    const referencia = $('#pago-referencia')?.value.trim() || '';
    const nota = $('#pago-nota')?.value.trim() || '';
    const estado = $('#pago-estado');
    if (!referencia) {
      if (estado) estado.textContent = 'Registra la referencia de la transferencia.';
      return;
    }
    try {
      await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}/pago/comprobante`, {
        method: 'POST',
        body: { referencia, nota },
      });
      if (estado) estado.textContent = 'Comprobante enviado. Espera la aprobación manual antes de descargar.';
      toast('Comprobante enviado.', 'ok');
    } catch (err) {
      if (estado) estado.textContent = err instanceof ApiError ? err.message : 'No se pudo enviar el comprobante.';
    }
  }

  async function verResultados() {
    if (!state.proyectoId) return;
    if (state.editorialDirty && !window.confirm('Tienes cambios sin guardar en los capítulos. ¿Quieres salir sin guardar?')) return;
    mostrarVista('resultados');
    const cargando = $('#res-cargando');
    const contenido = $('#res-contenido');
    cargando.hidden = false;
    contenido.hidden = true;
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}`);
      state.proyecto = data.proyecto;
      if (!data.proyecto.paid) {
        mostrarPago();
        return;
      }
      const ed = data.proyecto?.estado_pipeline?.resultados?.editorial;
      if (!ed) {
        toast('Aún no hay un plan generado. Completa la generación en el paso 5.', 'error');
        mostrarVista('wizard');
        irAPaso(5);
        return;
      }
      renderResultados(data.proyecto);
      state.editorialDirty = false;
      contenido.hidden = false;
      window.scrollTo({ top: 0, behavior: 'auto' });
      const titulo = $('#res-titulo');
      if (titulo) titulo.focus({ preventScroll: true });
    } catch (err) {
      console.error('Error al cargar el proyecto:', err);
      toast(err instanceof ApiError ? err.message : 'No se pudo cargar el proyecto.', 'error');
      mostrarVista('inicio');
    } finally {
      cargando.hidden = true;
    }
  }

  function renderResultados(proyecto) {
    const est = proyecto.estado_pipeline || {};
    const res = est.resultados || {};
    const input = est.input_valido || est.input || {};
    const diag = res.extraccion;
    const mer = res.mercado;
    const fin = res.finanzas;
    const estr = res.estrategia;
    const ed = res.editorial;

    const titulo = $('#res-titulo');
    titulo.textContent = ed.titulo_plan || proyecto.titulo || 'Plan de negocio';
    titulo.setAttribute('tabindex', '-1');

    const estadoEl = $('#res-estado');
    estadoEl.textContent = ed.editado_por_humano ? 'Plan completado · editado' : 'Plan completado';
    estadoEl.className = 'pill pill-ok';

    const ubicacion = [input.ciudad, input.pais].filter(Boolean).join(', ');
    $('#res-meta-texto').textContent = `Actualizado ${formatearFecha(proyecto.actualizado_en)} · ${input.sector || 'Sector sin definir'}${ubicacion ? ` · ${ubicacion}` : ''}`;

    renderBanners(diag, mer, fin, estr, ed);
    renderKpisResultados(fin);
    renderDiagnostico(diag, input);
    renderFinanzas(fin);
    renderMercado(mer);
    renderEstrategia(estr);
    renderEditorial(ed, { conservarAbiertos: false });
    renderPitch(ed.pitch_deck || []);
    document.title = `${ed.titulo_plan || proyecto.titulo || 'Plan de negocio'} · Progresio Engine`;
  }

  function renderBanners(diag, mer, fin, estr, ed) {
    const cont = limpiar($('#res-banners'));
    if (!cont) return;
    const agregar = (texto, tipo = 'info', negrita = '') => {
      const p = h('p', { class: `banner banner-${tipo}` });
      if (negrita) p.append(h('strong', { text: `${negrita} ` }));
      p.append(document.createTextNode(texto));
      cont.append(p);
    };
    const demo = [];
    if (diag?.modo_demo) demo.push('diagnóstico');
    if (mer?.modo_demo) demo.push('investigación de mercado');
    if (estr?.modo_demo) demo.push('estrategia');
    if (ed?.modo_demo) demo.push('redacción/auditoría');
    if (demo.length) {
      agregar(
        `Se usaron plantillas locales o de respaldo en: ${demo.join(', ')}. Las cifras financieras siempre provienen del motor determinista en Python; valida el contenido cualitativo antes de compartirlo.`,
        'warning', 'Fases sin IA:',
      );
    }
    const advertencias = [[mer?.advertencia, 'Mercado'], [estr?.advertencia, 'Estrategia'], [ed?.advertencia, 'Editorial']]
      .filter(([t]) => t && String(t).trim());
    for (const [texto, etiqueta] of advertencias) {
      agregar(String(texto), 'info', `${etiqueta}:`);
    }
    if (mer && !mer.modo_demo && (!mer.fuentes || !mer.fuentes.length)) {
      agregar('La investigación de mercado no incluyó fuentes enlazadas. Verifica los datos antes de citarlos.', 'warning', 'Trazabilidad:');
    }
    if (fin?.advertencias?.length) {
      agregar(`El modelo financiero registró ${plural(fin.advertencias.length, 'advertencia', 'advertencias')}; revisa la sección de finanzas.`, 'warning', 'Finanzas:');
    }
    if (ed?.auditoria && !ed.auditoria.consistente) {
      agregar('La auditoría editorial detectó observaciones. Revisa las cifras señaladas antes de exportar.', 'warning', 'Auditoría:');
    }
  }

  function renderKpisResultados(fin) {
    const cont = limpiar($('#res-kpis'));
    if (!cont) return;
    if (!fin || !fin.formato) {
      cont.append(p('vacio', 'Los resultados financieros no están disponibles.'));
      return;
    }
    const f = fin.formato;
    const ind = fin.indicadores || {};
    const ue = fin.unit_economics || {};
    const items = [
      { label: 'VAN', valor: f.van, sub: `Tasa de descuento ${f.tasa_descuento || '—'}`, clase: Number(ind.van) >= 0 ? 'positivo' : 'negativo', destacado: true },
      { label: 'TIR', valor: f.tir, sub: 'Sobre flujo de caja + valor terminal', clase: f.tir && f.tir !== 'N/D' ? 'positivo' : '' },
      { label: 'Payback', valor: f.payback, sub: `Payback descontado: ${f.payback_descontado || 'N/D'}` },
      { label: 'Punto de equilibrio', valor: f.punto_equilibrio_clientes, sub: f.punto_equilibrio_mes || 'Clientes por mes' },
      { label: 'LTV / CAC', valor: f.ltv_cac, sub: `LTV ${f.ltv} · CAC ${f.cac}`, clase: Number(ue.ltv_cac) >= 3 ? 'positivo' : '' },
      { label: 'Capital solicitado', valor: f.capital_solicitado, sub: `Inversión inicial: ${f.inversion_inicial}` },
    ];
    for (const item of items) {
      cont.append(h('article', { class: `kpi${item.destacado ? ' kpi-destacado' : ''}` },
        h('p', { class: 'kpi-label', text: item.label }),
        h('p', { class: `kpi-valor ${item.clase || ''}`.trim(), text: item.valor || 'N/D' }),
        h('p', { class: 'kpi-sub', text: item.sub }),
      ));
    }
  }

  function renderDiagnostico(diag, input) {
    const cont = limpiar($('#diag-contenido'));
    if (!cont) return;
    if (!diag) {
      cont.append(p('vacio', 'Sin diagnóstico disponible.'));
      return;
    }
    cont.append(parrafo(diag.resumen || 'Sin resumen del diagnóstico.'));
    const meta = h('div', { class: 'res-meta', style: 'margin: 12px 0 4px' },
      pillTexto(`Calidad de datos: ${diag.calidad_datos ?? '—'}/100`, diag.calidad_datos >= 75 ? 'pill-ok' : diag.calidad_datos >= 50 ? 'pill-warn' : 'pill-error'),
      pillTexto(`Sector detectado: ${diag.sector_detectado || input.sector || '—'}`, 'pill-brand'),
      pillTexto(`Etapa: ${ETAPAS[input.etapa] || input.etapa || '—'}`),
      pillTexto(`Motor: ${diag.motor || 'reglas deterministas'}`),
    );
    cont.append(meta);
    if (diag.alertas?.length) {
      cont.append(h('h3', { class: 'subtitulo', text: 'Alertas del diagnóstico' }));
      const ul = lista(diag.alertas, 'lista-avisos');
      if (ul) cont.append(ul);
    }
    if (diag.datos_faltantes?.length) {
      cont.append(h('h3', { class: 'subtitulo', text: 'Datos por completar' }));
      const ul = h('ul', { class: 'lista-simple' });
      diag.datos_faltantes.forEach((f) => {
        ul.append(h('li', {},
          h('strong', { text: `${f.campo}: ` }),
          document.createTextNode(f.descripcion || ''),
          f.severidad === 'critico' ? h('span', { class: 'pill pill-error', style: 'margin-left:6px', text: 'Crítico' }) : null,
        ));
      });
      cont.append(ul);
    } else {
      cont.append(h('p', { class: 'ayuda', style: 'margin-top:12px', text: 'No se detectaron vacíos críticos en la información suministrada.' }));
    }
  }

  function renderFinanzas(fin) {
    const grafico = limpiar($('#fin-grafico-svg'));
    const tabla = limpiar($('#fin-tabla-proyeccion'));
    const unit = limpiar($('#fin-unit'));
    const advertencias = limpiar($('#fin-advertencias'));
    const uso = limpiar($('#fin-uso'));
    const supuestos = limpiar($('#fin-supuestos'));
    const notas = limpiar($('#fin-notas'));
    const ingresosGrafico = limpiar($('#fin-grafico-ingresos'));
    const usoGrafico = limpiar($('#fin-grafico-uso'));
    if (!fin) {
      if (tabla) tabla.append(p('vacio', 'Sin resultados financieros.'));
      return;
    }
    const moneda = fin.moneda || 'COP';
    const f = fin.formato || {};
    renderGraficoFlujo(fin, grafico);
    renderGraficoIngresos(fin, ingresosGrafico);
    renderGraficoUsoFondos(fin, usoGrafico);
    renderTablaProyeccion(fin, tabla);
    renderUnitEconomics(fin, unit);
    renderAdvertenciasFinancieras(fin, advertencias);
    renderUsoFondos(fin, uso);
    renderSupuestosFinancieros(fin, supuestos, moneda);
    if (notas) {
      if (fin.notas_metodologicas?.length) {
        notas.append(h('h4', { class: 'subtitulo', text: 'Notas metodológicas' }));
        const ul = h('ul', { class: 'lista-notas' }, fin.notas_metodologicas.map((n) => h('li', { text: String(n) })));
        notas.append(ul);
      }
    }
  }

  function renderGraficoFlujo(fin, cont) {
    if (!cont) return;
    const serie = Array.isArray(fin.serie_flujo_caja) ? fin.serie_flujo_caja.map(Number) : [];
    if (serie.length < 2) {
      cont.append(p('vacio', 'Sin serie de flujo de caja disponible.'));
      return;
    }

    const moneda = fin.moneda || 'COP';
    const W = 680, H = 250, padL = 14, padR = 14, padT = 30, padB = 36;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxVal = Math.max(0, ...serie);
    const minVal = Math.min(0, ...serie);
    const rango = (maxVal - minVal) || 1;
    const y = (v) => padT + ((maxVal - v) / rango) * plotH;
    const zeroY = y(0);
    const paso = plotW / serie.length;
    const anchoBarra = Math.min(66, paso * 0.58);

    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-labelledby': 'grafico-titulo grafico-desc', preserveAspectRatio: 'xMidYMid meet' });
    svg.append(svgEl('title', { id: 'grafico-titulo' }, 'Flujo de caja libre anual'));
    const descripcion = serie.map((v, i) => `${i === 0 ? 'Año 0' : `Año ${i}`}: ${formatearCompacto(v, moneda)}`).join('; ');
    svg.append(svgEl('desc', { id: 'grafico-desc' }, `Barras del flujo de caja libre por año. ${descripcion}.`));
    svg.append(svgEl('line', { x1: padL, x2: W - padR, y1: zeroY, y2: zeroY, stroke: '#CBD5E1', 'stroke-width': 1 }));
    serie.forEach((valor, i) => {
      const centro = padL + paso * i + paso / 2;
      const x = centro - anchoBarra / 2;
      const altura = Math.max(2, Math.abs(valor) / rango * plotH);
      const yBarra = valor >= 0 ? zeroY - altura : zeroY;
      svg.append(svgEl('rect', {
        x: x.toFixed(1), y: yBarra.toFixed(1), width: anchoBarra.toFixed(1), height: altura.toFixed(1), rx: 4,
        fill: valor >= 0 ? '#0F766E' : '#DC2626', opacity: valor >= 0 ? 0.92 : 0.82,
      }));
      const etiquetaValor = formatearCompacto(valor, moneda);
      const yTexto = valor >= 0 ? Math.max(14, yBarra - 7) : Math.min(H - padB + 4, yBarra + altura + 15);
      svg.append(svgEl('text', {
        x: centro.toFixed(1), y: yTexto.toFixed(1), 'text-anchor': 'middle',
        'font-size': 11, 'font-family': 'JetBrains Mono, monospace', fill: valor >= 0 ? '#0F172A' : '#991B1B',
      }, etiquetaValor));
      svg.append(svgEl('text', {
        x: centro.toFixed(1), y: H - 12, 'text-anchor': 'middle', 'font-size': 11,
        'font-family': 'Inter, sans-serif', fill: '#475569',
      }, i === 0 ? 'Año 0' : `Año ${i}`));
    });
    cont.append(svg);
  }

  function renderGraficoIngresos(fin, cont) {
    if (!cont) return;
    const proy = fin.proyeccion || [];
    if (!proy.length) {
      cont.append(p('vacio', 'Sin proyección anual disponible.'));
      return;
    }
    const W = 680, H = 250, padL = 55, padR = 15, padT = 25, padB = 35;
    const ingresos = proy.map((a) => Number(a.ingresos) || 0);
    const ebit = proy.map((a) => Number(a.ebit) || 0);
    const maxVal = Math.max(...ingresos, ...ebit, 1);
    const minVal = Math.min(...ingresos, ...ebit, 0);
    const rango = maxVal - minVal || 1;
    const x = (i) => padL + (i * (W - padL - padR)) / Math.max(1, proy.length - 1);
    const y = (v) => padT + ((maxVal - v) / rango) * (H - padT - padB);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', preserveAspectRatio: 'xMidYMid meet' });
    svg.append(svgEl('title', {}, 'Ingresos y EBIT proyectados'));
    const puntos = (serie) => serie.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
    svg.append(svgEl('polyline', { points: puntos(ingresos), fill: 'none', stroke: '#2563EB', 'stroke-width': 3 }));
    svg.append(svgEl('polyline', { points: puntos(ebit), fill: 'none', stroke: '#0F766E', 'stroke-width': 3 }));
    proy.forEach((a, i) => {
      svg.append(svgEl('circle', { cx: x(i), cy: y(ingresos[i]), r: 4, fill: '#2563EB' }));
      svg.append(svgEl('circle', { cx: x(i), cy: y(ebit[i]), r: 4, fill: '#0F766E' }));
      svg.append(svgEl('text', { x: x(i), y: H - 10, 'text-anchor': 'middle', 'font-size': 11, fill: '#475569' }, a.etiqueta || `Año ${i + 1}`));
    });
    svg.append(svgEl('text', { x: 8, y: 16, 'font-size': 11, fill: '#2563EB' }, 'Ingresos'));
    svg.append(svgEl('text', { x: 72, y: 16, 'font-size': 11, fill: '#0F766E' }, 'EBIT'));
    cont.append(svg);
  }

  function renderGraficoUsoFondos(fin, cont) {
    if (!cont) return;
    const uso = fin.uso_fondos || [];
    if (!uso.length) {
      cont.append(p('vacio', 'Sin distribución de uso de fondos.'));
      return;
    }
    const W = 680, H = Math.max(150, uso.length * 34 + 30), padL = 170, padR = 45;
    const maxVal = Math.max(...uso.map((i) => Number(i.porcentaje) || 0), 1);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', preserveAspectRatio: 'xMidYMid meet' });
    svg.append(svgEl('title', {}, 'Uso de fondos'));
    uso.forEach((item, i) => {
      const y = 26 + i * 34;
      const pct = Number(item.porcentaje) || 0;
      const width = ((W - padL - padR) * pct) / maxVal;
      svg.append(svgEl('text', { x: 5, y: y + 12, 'font-size': 12, fill: '#475569' }, item.categoria || item.clave || 'Categoría'));
      svg.append(svgEl('rect', { x: padL, y, width: width.toFixed(1), height: 20, rx: 4, fill: '#14B8A6' }));
      svg.append(svgEl('text', { x: padL + width + 6, y: y + 14, 'font-size': 11, fill: '#0F172A' }, `${formatearNumero(pct, 1)} %`));
    });
    cont.append(svg);
  }

  function renderTablaProyeccion(fin, cont) {
    if (!cont) return;
    const proy = fin.proyeccion || [];
    if (!proy.length) {
      cont.append(p('vacio', 'Sin proyección anual disponible.'));
      return;
    }
    const moneda = fin.moneda || 'COP';
    const columnas = ['Concepto', ...proy.map((p) => p.etiqueta || `Año ${p.anio}`)];
    const fila = (concepto, valores, { clase = '', formato = (v) => cifraMonetaria(v, moneda), claseValor = null } = {}) => ({
      celdas: [
        { texto: concepto },
        ...valores.map((v) => ({ texto: formato(v), clase: claseValor ? claseValor(v) : '' })),
      ],
      clase,
    });
    const filas = [
      fila('Clientes al cierre', proy.map((p) => p.clientes_fin), { formato: (v) => formatearNumero(Number(v), 0) }),
      fila('Ingresos', proy.map((p) => p.ingresos)),
      fila('Costo de ventas', proy.map((p) => p.costo_ventas)),
      fila('Utilidad bruta', proy.map((p) => p.utilidad_bruta)),
      fila('Gastos fijos', proy.map((p) => p.gastos_fijos)),
      fila('EBIT', proy.map((p) => p.ebit), { claseValor: claseSigno }),
      fila('Impuestos', proy.map((p) => p.impuestos)),
      fila('Utilidad neta', proy.map((p) => p.utilidad_neta), { claseValor: claseSigno }),
      fila('Flujo de caja libre', proy.map((p) => p.flujo_caja_libre), { clase: 'fila-total', claseValor: claseSigno }),
      fila('Margen bruto', proy.map((p) => p.margen_bruto_pct), { formato: (v) => porcentaje(v) }),
      fila('Margen EBIT', proy.map((p) => p.margen_ebit_pct), { formato: (v) => porcentaje(v) }),
      fila('Margen neto', proy.map((p) => p.margen_neto_pct), { formato: (v) => porcentaje(v) }),
    ];
    const caption = `Año 0: inversión inicial de ${fin.formato?.inversion_inicial || cifraMonetaria(fin.indicadores?.inversion_inicial, moneda)} (salida que inicia el flujo). Valor terminal con Gordon al 2 % incluido en el flujo del año 5. Cifras en ${moneda}.`;
    cont.append(crearTabla({
      columnas, filas, caption,
      ariaLabel: 'Estado de resultados y flujo de caja libre proyectados a cinco años',
    }));
  }

  function renderUnitEconomics(fin, cont) {
    if (!cont) return;
    const f = fin.formato || {};
    const ue = fin.unit_economics || {};
    const pe = fin.punto_equilibrio || {};
    const items = [
      ['LTV', f.ltv || 'N/D', 'Valor de vida del cliente'],
      ['CAC', f.cac || 'N/D', 'Costo de adquisición'],
      ['LTV / CAC', f.ltv_cac || 'N/D', 'Saludable desde 3,0x'],
      ['Margen de contribución', f.margen_contribucion || 'N/D', `Unitario: ${cifraMonetaria(ue.margen_contribucion_unitario, fin.moneda)}`],
      ['Churn mensual', f.churn_mensual || 'N/D', 'Cancelación de clientes'],
      ['Vida promedio del cliente', f.vida_cliente_meses || 'N/D', 'Meses estimados de permanencia'],
      ['Payback de CAC', Number.isFinite(ue.payback_cac_meses) ? `${formatearNumero(ue.payback_cac_meses, 1)} meses` : 'N/D', 'Tiempo para recuperar el CAC'],
      ['Punto de equilibrio', f.punto_equilibrio_clientes || 'N/D', f.punto_equilibrio_mes || 'Clientes por mes'],
      ['Ingresos de equilibrio', f.punto_equilibrio_ingresos || 'N/D', 'Ventas mensuales necesarias'],
      ['Clientes al año 5', f.clientes_anio_5 || 'N/D', `Crecimiento neto mensual ${formatearNumero(fin.supuestos?.crecimiento_neto_mensual_pct ?? NaN, 2)} %`],
      ['Margen bruto año 1', f.margen_bruto || 'N/D', 'Utilidad bruta / ingresos'],
      ['Ingresos año 5', f.ingresos_anio_5 || 'N/D', `EBIT año 5: ${f.ebit_anio_5 || 'N/D'}`],
    ];
    for (const [label, valor, sub] of items) cont.append(crearTarjetaMini(label, valor, sub));
  }

  function renderAdvertenciasFinancieras(fin, cont) {
    if (!cont) return;
    cont.textContent = '';
    if (!fin.advertencias?.length) return;
    cont.append(h('h4', { class: 'subtitulo', text: 'Advertencias del modelo financiero' }));
    cont.append(h('ul', { class: 'lista-avisos' }, fin.advertencias.map((a) => h('li', { text: String(a) }))));
  }

  function renderUsoFondos(fin, cont) {
    if (!cont) return;
    const items = fin.uso_fondos || [];
    if (!items.length) {
      cont.append(p('vacio', 'Sin tabla de uso de fondos.'));
      return;
    }
    const moneda = fin.moneda || 'COP';
    const filas = items.map((u) => [u.categoria, `${formatearNumero(u.porcentaje, u.porcentaje % 1 ? 1 : 0)} %`, cifraMonetaria(u.monto, moneda)]);
    const total = items.reduce((acc, u) => acc + (Number(u.monto) || 0), 0);
    filas.push({ celdas: ['Total', '100 %', cifraMonetaria(total, moneda)], clase: 'fila-total' });
    cont.append(crearTabla({
      columnas: ['Categoría', 'Porcentaje', 'Monto'],
      filas,
      caption: `Distribución de ${fin.formato?.capital_solicitado || 'el capital solicitado'} según el uso de fondos.`,
      ariaLabel: 'Uso de fondos por categoría',
    }));
  }

  const ETIQUETAS_SUPUESTOS = {
    precio_promedio: 'Precio promedio',
    costo_unitario: 'Costo unitario',
    margen_contribucion_unitario: 'Margen de contribución unitario',
    margen_contribucion_pct: 'Margen de contribución (%)',
    clientes_iniciales: 'Clientes iniciales',
    crecimiento_mensual_pct: 'Crecimiento bruto mensual',
    churn_mensual_pct: 'Churn mensual',
    crecimiento_neto_mensual_pct: 'Crecimiento neto mensual',
    gastos_fijos_mensuales: 'Gastos fijos mensuales (año 1)',
    crecimiento_gastos_anual_pct: 'Crecimiento anual de gastos fijos',
    inversion_inicial: 'Inversión inicial (año 0)',
    capital_solicitado: 'Capital solicitado',
    cac: 'CAC',
    tasa_descuento_pct: 'Tasa de descuento',
    impuesto_pct: 'Impuesto de renta',
    crecimiento_terminal_pct: 'Crecimiento terminal (g)',
    horizonte_anios: 'Horizonte',
  };
  const SUPUESTOS_MONEDA = new Set(['precio_promedio', 'costo_unitario', 'margen_contribucion_unitario', 'gastos_fijos_mensuales', 'inversion_inicial', 'capital_solicitado', 'cac']);
  const SUPUESTOS_PORCENTAJE = new Set(['margen_contribucion_pct', 'crecimiento_mensual_pct', 'churn_mensual_pct', 'crecimiento_neto_mensual_pct', 'crecimiento_gastos_anual_pct', 'tasa_descuento_pct', 'impuesto_pct', 'crecimiento_terminal_pct']);

  function renderSupuestosFinancieros(fin, cont, moneda) {
    if (!cont) return;
    const sup = fin.supuestos || {};
    for (const [clave, etiqueta] of Object.entries(ETIQUETAS_SUPUESTOS)) {
      if (!(clave in sup)) continue;
      const valor = sup[clave];
      let texto;
      if (SUPUESTOS_MONEDA.has(clave)) texto = cifraMonetaria(valor, moneda);
      else if (SUPUESTOS_PORCENTAJE.has(clave)) texto = porcentaje(valor, 2);
      else if (clave === 'horizonte_anios') texto = `${valor} años`;
      else texto = formatearNumero(Number(valor), Number.isInteger(Number(valor)) ? 0 : 2);
      cont.append(h('div', { class: 'supuesto' }, h('span', { text: etiqueta }), h('strong', { text: texto })));
    }
  }
  // -------------------------------------------------------------------------
  //  Resultados: mercado y estrategia
  // -------------------------------------------------------------------------
  function renderMercado(mer) {
    const cont = limpiar($('#mercado-contenido'));
    if (!cont) return;
    if (!mer) {
      cont.append(p('vacio', 'Sin investigación de mercado disponible.'));
      return;
    }
    if (mer.resumen_ejecutivo) cont.append(p(mer.resumen_ejecutivo, 'mercado-resumen'));
    const confianza = mer.nivel_confianza || 'medio';
    cont.append(h('div', { class: 'res-meta', style: 'margin-bottom:16px' },
      pillTexto(`Confianza: ${confianza}`, confianza === 'alto' ? 'pill-ok' : confianza === 'bajo' ? 'pill-warn' : 'pill-info'),
      pillTexto(`Motor: ${mer.motor || 'plantilla local'}`, mer.modo_demo ? 'pill-warn' : 'pill-brand'),
      mer.modo_demo ? pillTexto('Sin búsqueda web', 'pill-warn') : pillTexto('Búsqueda con fuentes', 'pill-ok'),
    ));

    const cards = h('div', { class: 'mercado-cards' });
    const bloques = [
      ['tam', 'TAM', 'Mercado total direccionable', 'Tamaño total del mercado al que aspiras.'],
      ['sam', 'SAM', 'Mercado abordable', 'Segmento que puedes atender con tu modelo y cobertura actuales.'],
      ['som', 'SOM', 'Mercado obtenible', 'Porción realista que puedes capturar en el horizonte del plan.'],
    ];
    for (const [clave, tag, etiqueta, descripcionDefault] of bloques) {
      const bloque = mer[clave] || {};
      cards.append(h('article', { class: `mercado-card ${clave}` },
        h('p', { class: 'mercado-tag', text: `${tag} · ${etiqueta}` }),
        h('strong', { text: bloque.valor || 'Por estimar' }),
        h('p', { text: bloque.descripcion || descripcionDefault }),
        bloque.metodo ? h('small', { text: `Método: ${bloque.metodo}` }) : null,
      ));
    }
    cont.append(cards);

    if (mer.tendencias?.length) {
      cont.append(h('div', { class: 'seccion-sub' },
        h('h3', { text: 'Tendencias del sector' }),
        lista(mer.tendencias, 'lista-simple'),
      ));
    }

    if (mer.competidores?.length) {
      cont.append(h('div', { class: 'seccion-sub' },
        h('h3', { text: 'Competidores' }),
        crearTabla({
          columnas: ['Competidor', 'Descripción', 'Diferenciador'],
          clase: 'tabla-texto',
          filas: mer.competidores.map((c) => [c.nombre || '—', c.descripcion || '—', c.diferenciador || '—']),
          ariaLabel: 'Competidores identificados',
        }),
      ));
    }

    if (mer.marco_regulatorio?.length) {
      cont.append(h('div', { class: 'seccion-sub' },
        h('h3', { text: 'Marco regulatorio' }),
        lista(mer.marco_regulatorio, 'lista-simple'),
      ));
    }

    if (mer.supuestos?.length) {
      cont.append(h('div', { class: 'seccion-sub' },
        h('h3', { text: 'Supuestos de la investigación' }),
        lista(mer.supuestos, 'lista-simple'),
      ));
    }

    const fuentes = h('div', { class: 'seccion-sub' }, h('h3', { text: 'Fuentes' }));
    if (mer.fuentes?.length) {
      const ul = h('ul', { class: 'fuentes-lista' });
      mer.fuentes.forEach((f) => {
        const url = String(f.url || '').trim();
        const titulo = String(f.titulo || url || 'Fuente sin título').trim();
        const enlace = /^https?:\/\//i.test(url)
          ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer', text: titulo })
          : h('strong', { text: titulo });
        const li = h('li', {}, enlace);
        const meta = h('div', { class: 'fuente-meta' },
          h('span', { class: 'pill pill-info', text: f.tipo || 'web' }),
          url ? h('span', { text: url, style: 'overflow-wrap:anywhere' }) : null,
        );
        li.append(meta);
        ul.append(li);
      });
      fuentes.append(ul);
    } else {
      fuentes.append(p('vacio', 'La investigación no incluyó fuentes verificables. El contenido de mercado proviene de una plantilla local y debe validarse con fuentes primarias antes de citarlo.'));
    }
    cont.append(fuentes);
  }

  function renderEstrategia(estr) {
    const cont = limpiar($('#estrategia-contenido'));
    if (!cont) return;
    if (!estr) {
      cont.append(p('vacio', 'Sin análisis estratégico disponible.'));
      return;
    }
    cont.append(h('div', { class: 'res-meta', style: 'margin-bottom:8px' },
      pillTexto(`Motor: ${estr.motor || 'plantilla local'}`, estr.modo_demo ? 'pill-warn' : 'pill-brand'),
      estr.modo_demo ? pillTexto('Plantilla local de respaldo', 'pill-warn') : pillTexto('Estrategia generada con IA', 'pill-ok'),
    ));

    cont.append(h('div', { class: 'estrategia-bloque' },
      h('h3', { text: 'Tesis de inversión' }),
      parrafo(estr.tesis_inversion || 'Sin tesis registrada.'),
    ));
    cont.append(h('div', { class: 'estrategia-bloque' },
      h('h3', { text: 'Ventaja competitiva (moat)' }),
      parrafo(estr.ventaja_competitiva || 'Sin ventaja competitiva registrada.'),
    ));

    const foda = (estr.foda && typeof estr.foda === 'object') ? estr.foda : {};
    const cuadrantes = [
      ['fortalezas', 'Fortalezas', 'foda-f'],
      ['oportunidades', 'Oportunidades', 'foda-o'],
      ['debilidades', 'Debilidades', 'foda-d'],
      ['amenazas', 'Amenazas', 'foda-a'],
    ];
    const fodaGrid = h('div', { class: 'foda-grid' });
    let hayFoda = false;
    for (const [clave, titulo, clase] of cuadrantes) {
      const items = Array.isArray(foda[clave]) ? foda[clave].filter(Boolean) : [];
      if (items.length) hayFoda = true;
      const cuerpo = items.length
        ? h('ul', {}, items.map((t) => h('li', { text: String(t) })))
        : h('p', { class: 'vacio', text: 'Sin elementos.' });
      fodaGrid.append(h('section', { class: `foda-cuadrante ${clase}`, 'aria-label': titulo },
        h('h4', { text: titulo }), cuerpo));
    }
    cont.append(h('div', { class: 'estrategia-bloque' },
      h('h3', { text: 'Análisis FODA' }),
      hayFoda ? fodaGrid : p('vacio', 'Sin análisis FODA registrado.'),
    ));

    if (estr.analisis_riesgos?.length) {
      cont.append(h('div', { class: 'estrategia-bloque' },
        h('h3', { text: 'Riesgos y mitigación' }),
        crearTabla({
          columnas: ['Riesgo', 'Impacto', 'Mitigación'],
          clase: 'tabla-texto',
          filas: estr.analisis_riesgos.map((r) => [
            r.riesgo || '—',
            String(r.impacto || 'medio').charAt(0).toUpperCase() + String(r.impacto || 'medio').slice(1),
            r.mitigacion || '—',
          ]),
          ariaLabel: 'Riesgos identificados y estrategias de mitigación',
        }),
      ));
    }

    if (estr.hitos?.length) {
      cont.append(h('div', { class: 'estrategia-bloque' },
        h('h3', { text: 'Hitos y hoja de ruta' }),
        h('ol', { class: 'hitos-lista' }, estr.hitos.map((t) => h('li', { text: String(t) }))),
      ));
    }

    if (estr.justificacion_uso_fondos) {
      cont.append(h('div', { class: 'estrategia-bloque' },
        h('h3', { text: 'Justificación del uso de fondos' }),
        parrafo(estr.justificacion_uso_fondos),
      ));
    }
  }

  // -------------------------------------------------------------------------
  //  Resultados: auditoría, capítulos editables y pitch
  // -------------------------------------------------------------------------
  function renderAuditoria(aud) {
    const panel = limpiar($('#auditoria-panel'));
    if (!panel) return;
    if (!aud) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    const ok = Boolean(aud.consistente);
    panel.className = `auditoria-panel${ok ? '' : ' alerta'}`;
    panel.append(h('h3', {},
      h('span', { 'aria-hidden': 'true', text: ok ? '✓' : '!' }),
      ok ? 'Auditoría superada: las cifras coinciden con el motor financiero' : 'Auditoría con observaciones: revisa las cifras antes de exportar',
    ));
    if (aud.resumen) panel.append(h('p', { text: aud.resumen }));
    const detalles = [];
    if (aud.discrepancias?.length) detalles.push(['Cifras discrepantes', aud.discrepancias]);
    if (aud.placeholders_sin_resolver?.length) detalles.push(['Marcadores sin resolver', aud.placeholders_sin_resolver]);
    if (aud.notas?.length) detalles.push(['Notas de auditoría', aud.notas]);
    if (detalles.length) {
      const det = h('details', {},
        h('summary', { text: `Ver detalle (${aud.cifras_verificadas ?? 0} cifras verificadas)` }),
      );
      for (const [titulo, items] of detalles) {
        det.append(
          h('strong', { text: titulo, style: 'display:block;margin-top:8px' }),
          h('ul', {}, items.map((t) => h('li', { text: String(t) }))),
        );
      }
      panel.append(det);
    }
  }

  function marcarEditorialSucia() {
    state.editorialDirty = true;
    const descartar = $('#btn-descartar-editorial');
    if (descartar) descartar.hidden = false;
    const estado = $('#editorial-estado');
    if (estado) estado.textContent = 'Cambios sin guardar en los capítulos.';
  }

  function marcarEditorialLimpia() {
    state.editorialDirty = false;
    const descartar = $('#btn-descartar-editorial');
    if (descartar) descartar.hidden = true;
    const estado = $('#editorial-estado');
    if (estado) estado.textContent = '';
  }

  function renderEditorial(ed, { conservarAbiertos = true } = {}) {
    if (!ed) return;
    const inputTitulo = $('#titulo-plan');
    if (inputTitulo) inputTitulo.value = ed.titulo_plan || '';
    renderAuditoria(ed.auditoria);

    const listaCaps = limpiar($('#capitulos-lista'));
    const capitulos = ed.capitulos || [];
    if (!conservarAbiertos) {
      state.capitulosAbiertos = new Set(capitulos.length ? [capitulos[0].id] : []);
    }
    for (const [i, cap] of capitulos.entries()) {
      const idCorto = String(cap.id || `cap-${i + 1}`).replace(/[^a-zA-Z0-9_-]/g, '-');
      const details = h('details', { class: 'capitulo-card', dataset: { capId: cap.id || `cap-${i + 1}` } });
      if (state.capitulosAbiertos.has(cap.id)) details.open = true;
      const resumen = h('summary', {},
        h('span', { class: 'cap-num', text: String(i + 1).padStart(2, '0') }),
        h('span', { class: 'cap-titulo', text: cap.titulo || `Capítulo ${i + 1}` }),
        h('span', { class: 'pill', text: 'Editable' }),
      );
      const idTitulo = `cap-titulo-${idCorto}`;
      const idTexto = `cap-texto-${idCorto}`;
      const inputTituloCap = h('input', {
        type: 'text', id: idTitulo, class: 'capitulo-titulo-input', maxlength: '200',
        value: cap.titulo || '', dataset: { capTitulo: cap.id || `cap-${i + 1}` },
      });
      const area = h('textarea', {
        id: idTexto, class: 'capitulo-texto', rows: '10',
        dataset: { capContenido: cap.id || `cap-${i + 1}` },
      });
      area.value = cap.contenido || '';
      const contador = h('span', { class: 'cap-contador', text: `${(cap.contenido || '').length} caracteres` });
      const cuerpo = h('div', { class: 'capitulo-cuerpo' },
        h('label', { for: idTitulo, text: 'Título del capítulo' }),
        inputTituloCap,
        h('label', { for: idTexto, text: 'Contenido' }),
        area,
        h('div', { class: 'capitulo-meta' }, contador, h('span', { text: 'Markdown simple: ## subtítulos, - viñetas, {{MARCADOR}} para cifras canónicas.' })),
      );
      details.append(resumen, cuerpo);
      details.addEventListener('toggle', () => {
        const id = details.dataset.capId;
        if (details.open) state.capitulosAbiertos.add(id);
        else state.capitulosAbiertos.delete(id);
      });
      listaCaps.append(details);
    }
    marcarEditorialLimpia();
  }

  function recolectarEditorial() {
    const tituloPlan = ($('#titulo-plan')?.value || '').trim();
    const capitulos = [];
    let error = null;
    $$('#capitulos-lista .capitulo-card').forEach((card, i) => {
      const id = card.dataset.capId || `capitulo_${i + 1}`;
      const inputTitulo = card.querySelector('[data-cap-titulo]');
      const area = card.querySelector('[data-cap-contenido]');
      const titulo = (inputTitulo?.value || '').trim();
      const contenido = (area?.value || '').trim();
      if (!titulo && !error) error = { card, campo: inputTitulo, mensaje: 'El título del capítulo no puede estar vacío.' };
      if (!contenido && !error) error = { card, campo: area, mensaje: 'El contenido del capítulo no puede estar vacío.' };
      capitulos.push({ id, titulo, contenido, orden: i, editable: true });
    });
    return { tituloPlan, capitulos, error };
  }

  async function guardarEditorial() {
    if (state.editorialGuardando || !state.proyectoId) return;
    const { tituloPlan, capitulos, error } = recolectarEditorial();
    const estadoEl = $('#editorial-estado');
    if (error) {
      error.card.open = true;
      error.campo.setAttribute('aria-invalid', 'true');
      error.campo.focus();
      error.campo.scrollIntoView({ block: 'center', behavior: 'smooth' });
      if (estadoEl) estadoEl.textContent = error.mensaje;
      toast(error.mensaje, 'error');
      anunciar(error.mensaje);
      return;
    }
    state.editorialGuardando = true;
    const btn = $('#btn-guardar-editorial');
    const textoOriginal = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = 'Guardando…'; }
    if (estadoEl) estadoEl.textContent = 'Guardando cambios y re-auditando cifras…';
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(state.proyectoId)}/editorial`, {
        method: 'PUT',
        body: { titulo_plan: tituloPlan || undefined, capitulos },
      });
      state.proyecto = data.proyecto;
      const ed = data.resultado || data.proyecto?.estado_pipeline?.resultados?.editorial;
      renderEditorial(ed, { conservarAbiertos: true });
      const titulo = $('#res-titulo');
      if (titulo) titulo.textContent = ed.titulo_plan || state.proyecto.titulo;
      document.title = `${ed.titulo_plan || state.proyecto.titulo} · Progresio Engine`;
      const pillEstado = $('#res-estado');
      if (pillEstado) pillEstado.textContent = 'Plan completado · editado';
      const res = state.proyecto?.estado_pipeline?.resultados || {};
      renderBanners(res.extraccion, res.mercado, res.finanzas, res.estrategia, res.editorial);
      if (estadoEl) {
        estadoEl.textContent = ed.auditoria?.consistente
          ? 'Cambios guardados. Auditoría superada: las cifras coinciden con el motor financiero.'
          : 'Cambios guardados con observaciones de auditoría. Revisa el detalle antes de exportar.';
      }
      toast('Cambios guardados y auditados.', 'ok');
      anunciar(`Cambios guardados. ${ed.auditoria?.resumen || ''}`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'No se pudo guardar la edición.';
      if (estadoEl) estadoEl.textContent = msg;
      toast(msg, 'error');
      anunciar(msg);
    } finally {
      state.editorialGuardando = false;
      if (btn) { btn.disabled = false; btn.textContent = textoOriginal; }
    }
  }

  function descartarEditorial() {
    const ed = state.proyecto?.estado_pipeline?.resultados?.editorial;
    if (!ed) return;
    renderEditorial(ed, { conservarAbiertos: true });
    const estadoEl = $('#editorial-estado');
    if (estadoEl) estadoEl.textContent = 'Cambios descartados. Se muestra la última versión guardada.';
    toast('Cambios descartados.');
  }

  function renderPitch(slides) {
    const cont = limpiar($('#pitch-lista'));
    if (!cont) return;
    if (!slides?.length) {
      cont.append(p('vacio', 'Sin guion de pitch disponible.'));
      return;
    }
    slides.forEach((slide, i) => {
      const card = h('article', { class: 'slide-card' },
        h('span', { class: 'pill pill-brand', text: `Diapositiva ${slide.numero || i + 1}` }),
        h('h3', { text: slide.titulo || `Diapositiva ${i + 1}` }),
      );
      if (slide.puntos?.length) {
        card.append(h('ul', {}, slide.puntos.map((pt) => h('li', { text: String(pt) }))));
      }
      if (slide.notas) {
        card.append(h('details', {},
          h('summary', { text: 'Notas del expositor' }),
          h('p', { class: 'slide-notas', text: slide.notas }),
        ));
      }
      cont.append(card);
    });
  }
  // -------------------------------------------------------------------------
  //  Exportables (.docx, .xlsx, .pdf)
  // -------------------------------------------------------------------------
  const NOMBRES_FORMATO = { docx: 'Word', xlsx: 'Excel', pdf: 'PDF' };

  function nombreDesdeContentDisposition(cabecera, formato) {
    if (!cabecera) return `Progresio_plan.${formato}`;
    const extendido = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(cabecera);
    if (extendido) {
      try { return decodeURIComponent(extendido[1].trim().replace(/^"|"$/g, '')); } catch { /* usar nombre simple */ }
    }
    const simple = /filename\s*=\s*"([^"]+)"/i.exec(cabecera) || /filename\s*=\s*([^;]+)/i.exec(cabecera);
    if (simple) return simple[1].trim().replace(/^"|"$/g, '');
    return `Progresio_plan.${formato}`;
  }

  async function exportar(formato) {
    if (state.exportando) return;
    if (!state.proyectoId) return;
    const ed = state.proyecto?.estado_pipeline?.resultados?.editorial;
    if (!ed) {
      toast('Genera el plan antes de exportar.', 'error');
      return;
    }
    if (state.editorialDirty) {
      const msg = 'Tienes cambios sin guardar en los capítulos. Pulsa «Guardar y auditar» o descarta los cambios antes de exportar.';
      const estado = $('#export-estado');
      if (estado) estado.textContent = msg;
      toast(msg, 'error');
      const btn = $('#btn-guardar-editorial');
      if (btn) {
        btn.scrollIntoView({ block: 'center', behavior: 'smooth' });
        btn.focus({ preventScroll: true });
      }
      return;
    }
    const etiqueta = NOMBRES_FORMATO[formato] || formato.toUpperCase();
    state.exportando = formato;
    const botones = $$('.js-export');
    const textos = new Map();
    botones.forEach((b) => {
      textos.set(b, b.textContent);
      b.disabled = true;
      if (b.dataset.export === formato) b.textContent = 'Generando…';
    });
    const estado = $('#export-estado');
    if (estado) estado.textContent = `Generando archivo ${etiqueta}…`;
    anunciar(`Generando archivo ${etiqueta}.`);
    try {
      const url = `/api/proyectos/${encodeURIComponent(state.proyectoId)}/export?formato=${encodeURIComponent(formato)}`;
      const enlace = document.createElement('a');
      enlace.href = url;
      enlace.download = '';
      enlace.rel = 'noopener';
      enlace.style.display = 'none';
      document.body.append(enlace);
      enlace.click();
      enlace.remove();
      if (estado) estado.textContent = `Descarga iniciada: ${etiqueta}. Revisa la carpeta de descargas de tu navegador.`;
      toast(`Archivo ${etiqueta} generado.`, 'ok');
      anunciar(`Descarga de ${etiqueta} iniciada.`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'No se pudo generar el archivo. Intenta de nuevo.';
      if (estado) estado.textContent = msg;
      toast(msg, 'error');
      anunciar(msg);
    } finally {
      state.exportando = null;
      botones.forEach((b) => {
        b.disabled = false;
        const t = textos.get(b);
        if (t) b.textContent = t;
      });
    }
  }

  // -------------------------------------------------------------------------
  //  Carga de proyectos, banner de continuar y proyecto nuevo
  // -------------------------------------------------------------------------
  function calcularPasoFallido(proyecto) {
    const res = proyecto?.estado_pipeline?.resultados || {};
    if (res.editorial) return 1;
    if (res.finanzas) return 4;
    if (res.mercado) return 3;
    if (res.extraccion) return 2;
    return 1;
  }

  function proyectoConDatos(proyecto) {
    const entrada = proyecto?.estado_pipeline?.input;
    if (!entrada || typeof entrada !== 'object') return false;
    return Object.values(entrada).some((v) => {
      if (v === null || v === undefined) return false;
      if (Array.isArray(v)) return v.length > 0;
      if (typeof v === 'object') return Object.values(v).some((x) => x !== null && x !== undefined && String(x).trim() !== '');
      return String(v).trim() !== '';
    });
  }

  function actualizarBannerContinuar() {
    const banner = $('#banner-continuar');
    const tituloEl = $('#banner-continuar-titulo');
    if (!banner) return;
    if (!state.proyectoId || !state.proyecto || !proyectoConDatos(state.proyecto)) {
      banner.hidden = true;
      return;
    }
    const est = state.proyecto.estado_pipeline || {};
    const estadoTxt = est.resultados?.editorial
      ? 'plan generado'
      : `paso ${Math.min(5, Math.max(1, Number(state.proyecto.paso_actual) || 1))} de 5`;
    if (tituloEl) tituloEl.textContent = `${state.proyecto.titulo || 'Proyecto'} · ${estadoTxt}`;
    banner.hidden = false;
  }

  function aplicarProyecto(proyecto) {
    state.proyecto = proyecto;
    state.proyectoId = proyecto.id;
    try { localStorage.setItem(STORAGE_KEY, proyecto.id); } catch { /* almacenamiento no disponible */ }
    registrarProyecto(proyecto.id);
    const est = proyecto.estado_pipeline || {};
    state.pasoFallido = calcularPasoFallido(proyecto);
    state.editorialDirty = false;
    state.capitulosAbiertos = new Set();
    llenarFormulario(est.input || est.input_valido || {});
    const tituloWizard = $('#wizard-titulo');
    if (tituloWizard) tituloWizard.textContent = proyecto.titulo ? `Plan: ${proyecto.titulo}` : 'Nuevo plan de negocio';
    actualizarBannerContinuar();
  }

  async function cargarProyecto(proyectoId, { irAlWizard = false, pasoDestino = null } = {}) {
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(proyectoId)}`);
      const proyecto = data.proyecto;
      aplicarProyecto(proyecto);
      if (irAlWizard) {
        const destino = pasoDestino !== null && pasoDestino !== undefined
          ? Math.min(5, Math.max(1, Number(pasoDestino) || 1))
          : Math.min(5, Math.max(1, Number(proyecto.paso_actual) || 1));
        mostrarVista('wizard');
        irAPaso(destino);
        programarSimulacion(120);
      }
      return proyecto;
    } catch (err) {
      if (err instanceof ApiError && err.status !== 0) {
        try { localStorage.removeItem(STORAGE_KEY); } catch { /* sin almacenamiento */ }
        state.proyectoId = null;
        state.proyecto = null;
        actualizarBannerContinuar();
      }
      throw err;
    }
  }

  function nuevoProyecto() {
    window.clearTimeout(state.simTimer);
    window.clearTimeout(state.autosaveTimer);
    state.simSeq += 1;
    state.autosavePendiente = false;
    state.ejecutando = false;
    state.proyectoId = null;
    state.proyecto = null;
    state.simulacion = null;
    state.pasoFallido = 1;
    state.editorialDirty = false;
    state.capitulosAbiertos = new Set();
    try { localStorage.removeItem(STORAGE_KEY); } catch { /* sin almacenamiento */ }
    llenarFormulario({});
    const tituloWizard = $('#wizard-titulo');
    if (tituloWizard) tituloWizard.textContent = 'Nuevo plan de negocio';
    actualizarBannerContinuar();
    pintarSimulacion(null);
    const simEstado = $('#sim-estado');
    if (simEstado) simEstado.textContent = 'Completa los supuestos financieros del paso 3 para ver tu proyección.';
    const simErrores = $('#sim-errores');
    if (simErrores) { simErrores.hidden = true; simErrores.textContent = ''; }
    document.title = 'Progresio Engine · Planes de negocio listos para inversionistas';
    mostrarVista('wizard');
    irAPaso(1);
    anunciar('Nuevo proyecto iniciado en el paso 1.');
  }

  function confirmarNuevoProyecto() {
    if (state.ejecutando) {
      toast('Espera a que termine la generación antes de iniciar otro proyecto.', 'error');
      return;
    }
    if (state.proyectoId || state.editorialDirty) {
      const extra = state.editorialDirty ? ' Tienes cambios sin guardar en los capítulos.' : '';
      const ok = window.confirm(`¿Iniciar un proyecto nuevo? El proyecto actual quedará guardado en el servidor, pero dejarás de verlo en este navegador.${extra}`);
      if (!ok) return;
    }
    nuevoProyecto();
  }

  async function abrirWizard() {
    if (state.ejecutando) return;
    if (!state.cliente) {
      try {
        const data = await api('/api/clientes/me');
        state.cliente = data.cliente;
      } catch {
        mostrarRegistro(() => abrirWizard());
        return;
      }
    }
    if (state.proyectoId) {
      try {
        await cargarProyecto(state.proyectoId, { irAlWizard: true });
        return;
      } catch (err) {
        if (!(err instanceof ApiError) || err.status === 0) {
          toast(err instanceof ApiError ? err.message : 'No se pudo recuperar el proyecto guardado.', 'error');
          return;
        }
        // El proyecto guardado ya no existe en el servidor: empezamos de cero.
      }
    }
    nuevoProyecto();
  }

  function irAComoFunciona() {
    if (state.editorialDirty && state.vista === 'resultados' && !window.confirm('Tienes cambios sin guardar en los capítulos. ¿Quieres salir sin guardar?')) return;
    state.editorialDirty = false;
    mostrarVista('inicio');
    const destino = document.getElementById('como-funciona');
    if (destino) {
      const reducir = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      destino.scrollIntoView({ behavior: reducir ? 'auto' : 'smooth', block: 'start' });
      try { history.replaceState(null, '', '#como-funciona'); } catch { /* sin historial */ }
    }
  }

  function volverAlWizard() {
    if (state.editorialDirty && !window.confirm('Tienes cambios sin guardar en los capítulos. ¿Quieres volver sin guardar?')) return;
    state.editorialDirty = false;
    mostrarVista('wizard');
    irAPaso(5);
  }

  async function obtenerEjemplo() {
    if (state.ejemplo) return state.ejemplo;
    try {
      const data = await api('/api/ejemplo');
      state.ejemplo = data?.ejemplo || null;
      return state.ejemplo;
    } catch {
      return null;
    }
  }

  async function cargarEjemplo({ desdeWizard = false } = {}) {
    if (!state.cliente) {
      try {
        const data = await api('/api/clientes/me');
        state.cliente = data.cliente;
      } catch {
        mostrarRegistro(() => cargarEjemplo({ desdeWizard }));
        return;
      }
    }
    if (state.ejecutando) {
      toast('Espera a que termine la generación para cargar el ejemplo.', 'error');
      return;
    }
    if (state.editorialDirty && !window.confirm('Tienes cambios sin guardar en los capítulos. ¿Quieres descartarlos y cargar el ejemplo?')) return;
    const ej = await obtenerEjemplo();
    if (!ej) {
      toast('No se pudo cargar el ejemplo. Intenta de nuevo.', 'error');
      return;
    }
    state.proyectoId = null;
    state.proyecto = null;
    state.simulacion = null;
    state.simSeq += 1;
    state.pasoFallido = 1;
    state.editorialDirty = false;
    state.capitulosAbiertos = new Set();
    try { localStorage.removeItem(STORAGE_KEY); } catch { /* sin almacenamiento */ }
    llenarFormulario(ej);
    const tituloWizard = $('#wizard-titulo');
    if (tituloWizard) tituloWizard.textContent = 'Nuevo plan de negocio';
    actualizarBannerContinuar();
    if (!desdeWizard) {
      mostrarVista('wizard');
      irAPaso(1, { focus: true });
    } else {
      irAPaso(state.paso, { focus: false });
    }
    try {
      await asegurarProyecto();
      await guardarBorrador(true);
      const titulo = $('#wizard-titulo');
      if (titulo && state.proyecto?.titulo) titulo.textContent = `Plan: ${state.proyecto.titulo}`;
    } catch (err) {
      toast(err instanceof ApiError ? err.message : 'No se pudo guardar el ejemplo como proyecto.', 'error');
    }
    simularAhora();
    anunciar('Ejemplo CaféTrazable cargado en el formulario.');
    toast('Ejemplo cargado. Puedes revisar los pasos o generar el plan directamente.', 'ok');
  }

  // -------------------------------------------------------------------------
  //  Eventos
  // -------------------------------------------------------------------------
  function enlazarTooltips() {
    const tips = $$('.tip[popover]');
    const botonesDe = (id) => $$(`[popovertarget="${CSS.escape(id)}"]`);
    const sincronizar = (tip) => {
      const abierto = tip.matches(':popover-open');
      botonesDe(tip.id).forEach((b) => b.setAttribute('aria-expanded', abierto ? 'true' : 'false'));
    };
    tips.forEach((tip) => {
      sincronizar(tip);
      tip.addEventListener('toggle', () => sincronizar(tip));
      tip.addEventListener('beforetoggle', () => window.setTimeout(() => sincronizar(tip), 0));
    });
    // Cerrar tooltips abiertos con Escape (además del comportamiento nativo de popover)
    document.addEventListener('keydown', (ev) => {
      if (ev.key !== 'Escape') return;
      tips.forEach((tip) => {
        if (tip.matches(':popover-open') && typeof tip.hidePopover === 'function') {
          tip.hidePopover();
        }
      });
    });
  }

  function prepararListenersCampos() {
    for (const id of CAMPOS_TEXTO) {
      const el = document.getElementById(id);
      if (el) enlazarLimpiarError(el);
    }
  }

  function enlazarEventos() {
    document.addEventListener('click', (ev) => {
      const objetivo = ev.target instanceof Element ? ev.target : null;
      if (!objetivo) return;
      const accionEl = objetivo.closest('[data-accion]');
      if (accionEl) {
        const accion = accionEl.dataset.accion;
        if (accion === 'inicio') {
          ev.preventDefault();
          if (state.editorialDirty && !window.confirm('Tienes cambios sin guardar en los capítulos. ¿Quieres salir sin guardar?')) return;
          state.editorialDirty = false;
          abrirInicio();
        } else if (accion === 'nuevo-proyecto') {
          ev.preventDefault();
          abrirWizard();
        } else if (accion === 'mis-proyectos') {
          ev.preventDefault();
          abrirMisProyectos();
        } else if (accion === 'nuevo-proyecto-limpio') {
          ev.preventDefault();
          confirmarNuevoProyecto();
        } else if (accion === 'ejemplo') {
          ev.preventDefault();
          cargarEjemplo({ desdeWizard: state.vista === 'wizard' });
        } else if (accion === 'ir-como-funciona') {
          ev.preventDefault();
          irAComoFunciona();
        } else if (accion === 'volver-wizard') {
          ev.preventDefault();
          volverAlWizard();
        }
        return;
      }
      const pasoBtn = objetivo.closest('#stepper-wizard [data-ir-paso]');
      if (pasoBtn) {
        irAIndicePaso(Number(pasoBtn.dataset.irPaso));
        return;
      }
      const exportBtn = objetivo.closest('.js-export');
      if (exportBtn) {
        exportar(exportBtn.dataset.export);
        return;
      }
      const proyectoBtn = objetivo.closest('[data-proyecto-id]');
      if (proyectoBtn) {
        const id = proyectoBtn.dataset.proyectoId;
        if (!id) return;
        const completado = proyectoBtn.dataset.completado === 'true';
        const paid = proyectoBtn.dataset.paid === 'true';
        window.history.replaceState(null, '', `?proyecto=${encodeURIComponent(id)}`);
        cargarProyecto(id, { irAlWizard: false }).then((proyecto) => {
          state.proyectoId = id;
          if (completado && !paid) {
            mostrarPago();
          } else if (completado && paid) {
            verResultados();
          } else {
            cargarProyecto(id, { irAlWizard: true });
          }
        }).catch((err) => {
          toast(err instanceof ApiError ? err.message : 'No se pudo abrir el proyecto.', 'error');
        });
      }
    });

    const btnContinuar = $('#btn-continuar');
    if (btnContinuar) {
      btnContinuar.addEventListener('click', async () => {
        if (!state.proyectoId) return;
        btnContinuar.disabled = true;
        try {
          await cargarProyecto(state.proyectoId, { irAlWizard: true });
        } catch (err) {
          toast(err instanceof ApiError ? err.message : 'No se pudo recuperar el proyecto guardado.', 'error');
          actualizarBannerContinuar();
        } finally {
          btnContinuar.disabled = false;
        }
      });
    }

    const btnAnterior = $('#btn-anterior');
    if (btnAnterior) {
      btnAnterior.addEventListener('click', () => {
        if (state.ejecutando || state.paso <= 1) return;
        irAPaso(state.paso - 1);
      });
    }
    const btnSiguiente = $('#btn-siguiente');
    if (btnSiguiente) btnSiguiente.addEventListener('click', irSiguiente);
    const btnGenerar = $('#btn-generar');
    if (btnGenerar) btnGenerar.addEventListener('click', generarPlan);
    const btnVerResultados = $('#btn-ver-resultados');
    if (btnVerResultados) btnVerResultados.addEventListener('click', verResultados);
    $('#form-registro')?.addEventListener('submit', registrarCliente);
    $('#btn-cerrar-registro')?.addEventListener('click', () => $('#dialog-registro')?.close());
    $('#form-comprobante')?.addEventListener('submit', enviarComprobante);
    $('#btn-volver-wizard')?.addEventListener('click', () => { mostrarVista('wizard'); irAPaso(5); });

    const btnNuevoResultados = $('#btn-nuevo-proyecto');
    if (btnNuevoResultados) btnNuevoResultados.addEventListener('click', confirmarNuevoProyecto);

    const btnAgregar = $('#btn-agregar-fundador');
    if (btnAgregar) {
      btnAgregar.addEventListener('click', () => {
        const nodo = agregarFundador();
        actualizarBotonesFundadores();
        if (nodo) {
          const nombre = nodo.querySelector('[data-fundador="nombre"]');
          if (nombre) nombre.focus();
          programarAutosave();
        }
      });
    }

    const btnUsoDefault = $('#btn-uso-default');
    if (btnUsoDefault) {
      btnUsoDefault.addEventListener('click', () => {
        for (const cat of USO_CATEGORIAS) {
          const num = document.getElementById(`uso-${cat.clave}-num`);
          const range = document.getElementById(`uso-${cat.clave}-range`);
          if (num) { num.value = String(USO_DEFAULT[cat.clave]); limpiarErrorCampo(num); }
          if (range) range.value = String(USO_DEFAULT[cat.clave]);
        }
        actualizarUsoUI();
        programarAutosave();
        anunciar('Distribución sugerida de uso de fondos restablecida.');
      });
    }

    const form = $('#form-proyecto');
    if (form) {
      form.addEventListener('submit', (ev) => {
        ev.preventDefault();
        if (state.paso < 5) irSiguiente();
        else if (!state.ejecutando) generarPlan();
      });

      form.addEventListener('input', (ev) => {
        const t = ev.target;
        if (!(t instanceof HTMLElement)) return;
        void crearProyectoDesdeCambio();
        if (t.classList.contains('uso-range')) {
          const clave = t.dataset.usoRange;
          const num = document.getElementById(`uso-${clave}-num`);
          if (num) num.value = t.value;
          actualizarUsoUI();
          programarAutosave();
          return;
        }
        if (t.classList.contains('uso-num')) {
          const clave = t.dataset.uso;
          const range = document.getElementById(`uso-${clave}-range`);
          const valor = Math.max(0, Math.min(100, Number.isFinite(leerNumero(t.value)) ? leerNumero(t.value) : 0));
          if (range) range.value = String(Math.round(valor));
          actualizarUsoUI();
          programarAutosave();
          return;
        }
        if (t.closest('#fundadores-lista')) {
          programarAutosave();
          return;
        }
        if (t.id === 'moneda') {
          actualizarSimbolosMoneda();
          actualizarUsoUI();
          programarSimulacion();
          programarAutosave();
          return;
        }
        if (CAMPOS_FINANCIEROS.has(t.id)) {
          if (t.id === 'capital_solicitado') actualizarUsoUI();
          programarSimulacion();
        }
        programarAutosave();
      });

      form.addEventListener('change', (ev) => {
        const t = ev.target;
        if (!(t instanceof HTMLElement)) return;
        if (t.classList.contains('uso-num')) {
          const valor = Math.max(0, Math.min(100, Number.isFinite(leerNumero(t.value)) ? leerNumero(t.value) : 0));
          const redondeado = Math.round(valor * 10) / 10;
          t.value = String(redondeado);
          const range = document.getElementById(`uso-${t.dataset.uso}-range`);
          if (range) range.value = String(Math.round(redondeado));
          actualizarUsoUI();
          programarAutosave();
        }
        if (t.id === 'moneda' || CAMPOS_FINANCIEROS.has(t.id)) programarSimulacion();
      });
    }

    const caps = $('#capitulos-lista');
    if (caps) {
      caps.addEventListener('input', (ev) => {
        const t = ev.target;
        if (!(t instanceof HTMLElement)) return;
        if (t.hasAttribute('aria-invalid')) t.removeAttribute('aria-invalid');
        if (t.matches('[data-cap-contenido]')) {
          const contador = t.closest('.capitulo-cuerpo')?.querySelector('.cap-contador');
          if (contador) contador.textContent = `${t.value.length} caracteres`;
        }
        marcarEditorialSucia();
      });
    }
    const tituloPlan = $('#titulo-plan');
    if (tituloPlan) tituloPlan.addEventListener('input', () => marcarEditorialSucia());
    const btnGuardarEditorial = $('#btn-guardar-editorial');
    if (btnGuardarEditorial) btnGuardarEditorial.addEventListener('click', guardarEditorial);
    const btnDescartarEditorial = $('#btn-descartar-editorial');
    if (btnDescartarEditorial) btnDescartarEditorial.addEventListener('click', descartarEditorial);

    window.addEventListener('beforeunload', (ev) => {
      if (!state.editorialDirty) return;
      ev.preventDefault();
      ev.returnValue = '';
    });
  }

  // -------------------------------------------------------------------------
  //  Inicialización
  // -------------------------------------------------------------------------
  async function restaurarSesion() {
    const params = new URLSearchParams(window.location.search);
    const desdeUrl = params.get('proyecto');
    let guardado = desdeUrl;
    if (!guardado) {
      try { guardado = localStorage.getItem(STORAGE_KEY); } catch { /* sin almacenamiento */ }
    }
    if (!guardado) return;
    try {
      const data = await api(`/api/proyectos/${encodeURIComponent(guardado)}`);
      state.proyecto = data.proyecto;
      state.proyectoId = data.proyecto.id;
      registrarProyecto(data.proyecto.id);
      actualizarBannerContinuar();
      if (desdeUrl) {
        if (!data.proyecto.paid && data.proyecto.estado === 'completado') {
          mostrarPago();
          return;
        }
        const editorial = data.proyecto?.estado_pipeline?.resultados?.editorial;
        if (editorial) {
          await verResultados();
        } else {
          aplicarProyecto(data.proyecto);
          mostrarVista('wizard');
          irAPaso(Math.min(5, Math.max(1, Number(data.proyecto.paso_actual) || 1)));
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status !== 0) {
        try { localStorage.removeItem(STORAGE_KEY); } catch { /* sin almacenamiento */ }
      }
    }
  }

  function registrarProyecto(id) {
    if (!id) return;
    let historial = [];
    try { historial = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); } catch { historial = []; }
    if (!Array.isArray(historial)) historial = [];
    historial = [id, ...historial.filter((v) => v !== id)].slice(0, 20);
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(historial)); } catch { /* almacenamiento no disponible */ }
  }

  async function cargarListaProyectos() {
    const cont = $('#mis-proyectos-lista');
    if (!cont) return;
    cont.textContent = 'Cargando proyectos…';
    let proyectos = [];
    try {
      const data = await api('/api/proyectos?limite=50');
      proyectos = data.proyectos || [];
    } catch (err) {
      cont.textContent = err instanceof ApiError ? err.message : 'No se pudo cargar tus proyectos.';
      return;
    }
    cont.textContent = '';
    proyectos.forEach((proyecto) => {
      const completado = proyecto.estado === 'completado';
      const pagoPendiente = completado && !proyecto.paid && proyecto.payment_status === 'pending';
      const pagoRechazado = completado && !proyecto.paid && proyecto.payment_status === 'rejected';
      const accion = proyecto.paid ? 'Ver contenido desbloqueado' : completado ? (pagoRechazado ? 'Revisar pago rechazado' : 'Pagar COP $450.000') : 'Continuar';
      const estado = proyecto.paid ? 'Pago aprobado · contenido desbloqueado' : completado ? (pagoRechazado ? 'Pago rechazado · revisa el comprobante' : pagoPendiente ? 'Pago pendiente de aprobación' : 'Listo para pagar') : `Paso ${proyecto.paso_actual || 1} de 5`;
      const item = h('article', { class: 'proyecto-item' });
      item.append(
        h('div', {}, h('strong', { text: proyecto.titulo || 'Proyecto sin título' }),
          h('p', { class: 'ayuda', text: `${estado} · ${formatearFecha(proyecto.actualizado_en)}` })),
        h('button', {
          type: 'button',
          class: 'btn btn-secondary btn-sm',
          text: accion,
          'data-proyecto-id': proyecto.id,
          'data-completado': String(completado),
          'data-paid': String(proyecto.paid),
        }),
      );
      cont.append(item);
    });
    if (!proyectos.length) cont.textContent = 'Todavía no tienes proyectos asociados a tu registro.';
  }

  async function abrirMisProyectos() {
    if (!state.cliente) {
      try {
        const data = await api('/api/clientes/me');
        state.cliente = data.cliente;
      } catch {
        mostrarRegistro(() => abrirMisProyectos());
        return;
      }
    }
    mostrarVista('mis-proyectos');
    await cargarListaProyectos();
  }

  async function init() {
    llenarFormulario({});
    prepararListenersCampos();
    enlazarEventos();
    enlazarTooltips();
    actualizarBotonesFundadores();
    mostrarVista('inicio');
    irAPaso(1, { focus: false });
    pintarSimulacion(null);
    cargarSalud();
    obtenerEjemplo();
    await restaurarSesion();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
