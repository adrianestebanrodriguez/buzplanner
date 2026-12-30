(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const key = () => $('#admin-key').value.trim();
  const estado = (t) => { $('#admin-estado').textContent = t; };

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
