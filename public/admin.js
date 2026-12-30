(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const key = () => $('#admin-key').value.trim();
  const estado = (t) => { $('#admin-estado').textContent = t; };
  let projects = [];
  let activeProjectId = null;

  async function cargar() {
    estado('Cargando…');
    try {
      const res = await fetch('/api/admin/pagos', { headers: { 'X-Admin-Key': key() } });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'No autorizado.');
      render(data.pagos || []);
      estado(`${data.pagos?.length || 0} pagos.`);
    } catch (err) {
      estado(err.message || 'No se pudo cargar.');
    }
  }

  async function cambiar(pagoId, nuevoEstado) {
    estado('Actualizando…');
    try {
      const res = await fetch(`/api/admin/pagos/${encodeURIComponent(pagoId)}/estado`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Admin-Key': key() },
        body: JSON.stringify({ estado: nuevoEstado }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'No se pudo actualizar.');
      await cargar();
    } catch (err) {
      estado(err.message || 'No se pudo actualizar.');
    }
  }

  function render(pagos) {
    const cont = $('#admin-pagos');
    cont.textContent = '';
    if (!pagos.length) {
      cont.textContent = 'No hay pagos.';
      return;
    }
    const table = document.createElement('table');
    const head = document.createElement('thead');
    const hr = document.createElement('tr');
    ['Cliente', 'Proyecto', 'WhatsApp', 'Referencia', 'Estado', 'Acción'].forEach((label) => {
      const th = document.createElement('th');
      th.textContent = label;
      hr.append(th);
    });
    head.append(hr);
    table.append(head);
    const body = document.createElement('tbody');
    pagos.forEach((p) => {
      const tr = document.createElement('tr');
      const ref = p.referencia || 'Sin referencia';
      const cliente = document.createElement('td');
      cliente.textContent = `${p.customer_name}\n${p.email}`;
      const proyecto = document.createElement('td');
      proyecto.textContent = p.project_title;
      const whatsapp = document.createElement('td');
      whatsapp.textContent = p.whatsapp;
      const referencia = document.createElement('td');
      referencia.textContent = `${ref}\n${p.nota || ''}`;
      const estadoTd = document.createElement('td');
      estadoTd.textContent = p.estado;
      tr.append(cliente, proyecto, whatsapp, referencia, estadoTd);
      const td = document.createElement('td');
      const approve = document.createElement('button');
      approve.textContent = 'Aprobar';
      approve.className = 'btn btn-primary btn-sm';
      approve.addEventListener('click', () => cambiar(p.id, 'approved'));
      const reject = document.createElement('button');
      reject.textContent = 'Rechazar';
      reject.className = 'btn btn-secondary btn-sm';
      reject.addEventListener('click', () => cambiar(p.id, 'rejected'));
      td.append(approve, reject);
      tr.append(td);
      body.append(tr);
    });
    table.append(body);
    cont.append(table);
  }

  $('#btn-cargar').addEventListener('click', cargar);
  async function cargarProyectos() {
    $('#projects-estado').textContent = 'Cargando proyectos…';
    try {
      const res = await fetch('/api/admin/proyectos', { headers: { 'X-Admin-Key': key() } });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'No autorizado.');
      projects = data.proyectos || [];
      renderProjects();
      $('#projects-estado').textContent = `${projects.length} proyectos registrados.`;
    } catch (err) {
      $('#projects-estado').textContent = err.message || 'No se pudo cargar.';
    }
  }

  function renderProjects() {
    const query = ($('#project-search').value || '').trim().toLowerCase();
    const filter = $('#project-filter').value;
    const filtered = projects.filter((p) => {
      const customer = p.customer || {};
      const haystack = [p.id, p.titulo, customer.nombre, customer.email, customer.whatsapp].join(' ').toLowerCase();
      if (query && !haystack.includes(query)) return false;
      if (filter === 'completed' && p.estado !== 'completado') return false;
      if (filter === 'draft' && p.estado === 'completado') return false;
      if (filter === 'paid' && !p.paid) return false;
      if (filter === 'pending' && (p.estado !== 'completado' || p.paid || p.payment_status !== 'pending')) return false;
      if (filter === 'rejected' && (p.estado !== 'completado' || p.payment_status !== 'rejected')) return false;
      if (filter === 'unassigned' && p.association) return false;
      return true;
    });
    const cont = $('#admin-proyectos');
    cont.textContent = '';
    if (!filtered.length) {
      cont.textContent = 'No hay proyectos con ese filtro.';
      return;
    }
    const table = document.createElement('table');
    const head = document.createElement('thead');
    const hr = document.createElement('tr');
    ['Proyecto', 'Cliente', 'Estado proyecto', 'Pago', 'Actualizado', 'Acción'].forEach((label) => {
      const th = document.createElement('th');
      th.textContent = label;
      hr.append(th);
    });
    head.append(hr);
    table.append(head);
    const body = document.createElement('tbody');
    filtered.forEach((p) => {
      const tr = document.createElement('tr');
      const customer = p.customer || {};
      const values = [
        `${p.titulo}\n${p.id}`,
        p.association ? `${customer.nombre}\n${customer.email}\n${customer.whatsapp}` : 'Sin cliente asociado',
        `${p.estado} · paso ${p.paso_actual}`,
        p.paid ? 'Aprobado' : p.payment_status,
        p.actualizado_en ? new Date(p.actualizado_en).toLocaleString('es-CO') : '',
      ];
      values.forEach((value) => {
        const td = document.createElement('td');
        td.textContent = value;
        tr.append(td);
      });
      const td = document.createElement('td');
      const open = document.createElement('button');
      open.textContent = 'Abrir proyecto';
      open.className = 'btn btn-primary btn-sm';
      open.addEventListener('click', () => abrirProyecto(p.id));
      td.append(open);
      tr.append(td);
      body.append(tr);
    });
    table.append(body);
    cont.append(table);
  }

  async function abrirProyecto(projectId) {
    activeProjectId = projectId;
    $('#projects-estado').textContent = 'Cargando proyecto…';
    try {
      const res = await fetch(`/api/admin/proyectos/${encodeURIComponent(projectId)}`, {
        headers: { 'X-Admin-Key': key() },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'No se pudo abrir.');
      const p = data.proyecto;
      const customer = data.customer;
      $('#admin-project-title').textContent = p.titulo || 'Proyecto';
      $('#admin-project-meta').textContent =
        `ID: ${p.id} · Estado: ${p.estado} · Paso: ${p.paso_actual} · Pago: ${p.payment_status} · Cliente: ${customer ? `${customer.nombre} · ${customer.email} · ${customer.whatsapp}` : 'Sin cliente asociado'}`;
      $('#admin-project-json').textContent = JSON.stringify(data, null, 2);
      $('#admin-project-detail').hidden = false;
      $('#admin-project-detail').scrollIntoView({ behavior: 'smooth', block: 'start' });
      $('#projects-estado').textContent = 'Proyecto cargado.';
    } catch (err) {
      $('#projects-estado').textContent = err.message || 'No se pudo abrir.';
    }
  }

  document.querySelectorAll('[data-admin-export]').forEach((button) => {
    button.addEventListener('click', async () => {
      if (!activeProjectId) return;
      const format = button.dataset.adminExport;
      $('#projects-estado').textContent = `Generando ${format.toUpperCase()}…`;
      try {
        const res = await fetch(
          `/api/admin/proyectos/${encodeURIComponent(activeProjectId)}/export?formato=${encodeURIComponent(format)}`,
          { headers: { 'X-Admin-Key': key() } },
        );
        if (!res.ok) {
          const data = await res.json();
          throw new Error(data.detail || 'No se pudo descargar.');
        }
        const blob = await res.blob();
        const disposition = res.headers.get('content-disposition') || '';
        const match = /filename\*?=(?:UTF-8''|")?([^";]+)/i.exec(disposition);
        const filename = match ? decodeURIComponent(match[1].replace(/^"|"$/g, '')) : `proyecto.${format}`;
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.append(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        $('#projects-estado').textContent = 'Descarga iniciada.';
      } catch (err) {
        $('#projects-estado').textContent = err.message || 'No se pudo descargar.';
      }
    });
  });
  $('#project-search').addEventListener('input', renderProjects);
  $('#project-filter').addEventListener('change', renderProjects);
  $('#btn-cargar-proyectos').addEventListener('click', cargarProyectos);
  $('#btn-asociar').addEventListener('click', async () => {
    const projectId = $('#claim-project').value.trim();
    const email = $('#claim-email').value.trim();
    if (!projectId || !email) {
      estado('Completa ID y correo.');
      return;
    }
    estado('Asociando…');
    try {
      const res = await fetch(`/api/admin/proyectos/${encodeURIComponent(projectId)}/asociar`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Admin-Key': key() },
        body: JSON.stringify({ email }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'No se pudo asociar.');
      estado('Proyecto asociado.');
    } catch (err) {
      estado(err.message || 'No se pudo asociar.');
    }
  });
})();
