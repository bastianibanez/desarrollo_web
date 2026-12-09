import { getMisPedidos, getPedidoDetalle, cancelarMiPedido, getSolicitudes, solicitarDevolucion } from './api.js';
import { formatearPrecio } from './formato.js';
import { alerta, cerrarSesion, irAAcceso, mensajeError, mostrarMotivo, requerirSesion } from './sesion.js';

const $ = (id) => document.getElementById(id);
const fecha = (iso) => (iso ? new Date(iso).toLocaleString('es-CL') : '—');
const ESTADO_PAGO = { aprobado: 'Aprobado', rechazado: 'Rechazado', pendiente: 'Pendiente' };

$('btn-logout').addEventListener('click', cerrarSesion);

function textoPago(p) {
  if (p.pago) return ESTADO_PAGO[p.pago.estado] ?? p.pago.estado;
  return p.pagoNoDisponible ? 'No disponible' : 'Sin pago';
}

function celda(texto, clase, rotulo) {
  const td = document.createElement('td');
  td.textContent = texto;
  if (clase) td.className = clase;
  if (rotulo) td.dataset.label = rotulo;
  return td;
}

async function cargarPedidos() {
  const { pedidos, incompleto, requestId } = await getMisPedidos();
  // Si payments no respondió, se avisa en vez de mostrar «Sin pago».
  if (incompleto) {
    alerta('pedidos-alert', 'warning',
      `El estado de pago de algunos pedidos no está disponible en este momento. Código de seguimiento: ${requestId}`);
  } else {
    $('pedidos-alert').replaceChildren();
    $('pedidos-alert').className = '';
  }
  const filas = pedidos.map(p => {
    const tr = document.createElement('tr');
    tr.dataset.pedido = p.id;
    tr.append(
      celda(p.id, '', 'N°'), celda(fecha(p.creadoEn), '', 'Fecha'), celda(p.estado, '', 'Estado'),
      celda(textoPago(p), p.pagoNoDisponible ? 'text-warning-emphasis' : '', 'Pago'),
      celda(p.total == null ? '—' : formatearPrecio(p.total), 'text-end', 'Total'),
    );
    const acciones = document.createElement('td');
    acciones.className = 'acciones';
    const ver = document.createElement('a');
    ver.className = 'btn btn-sm btn-outline-secondary me-2 mb-1';
    ver.href = `cuenta.html?pedido=${encodeURIComponent(p.id)}`;
    ver.textContent = 'Ver detalle';
    acciones.append(ver);
    if (p.estado === 'pendiente' || p.estado === 'pagado') {
      const input = document.createElement('input');
      input.className = 'form-control form-control-sm d-inline-block w-auto me-2 mb-1';
      input.placeholder = 'Motivo de anulación';
      input.setAttribute('aria-label', `Motivo de anulación del pedido ${p.id}`);
      input.maxLength = 1000;
      const opciones = [
        ['Pagar', async () => {
          sessionStorage.setItem('compra-pendiente', JSON.stringify({ pedidoId: p.id, total: p.total }));
          location.href = 'carrito.html';
        }],
        ['Anular', async () => {
          const texto = input.value.trim();
          if (!texto) throw new Error('Indica el motivo de anulación.');
          await cancelarMiPedido(p.id, texto, `anular-${p.id}-${texto.length}-${encodeURIComponent(texto).slice(0, 60)}`);
          alerta('cuenta-alert', 'success', `Pedido N° ${p.id} anulado.`);
          await cargarPedidos();
        }],
      ].filter(([titulo]) => titulo === 'Anular' || p.estado === 'pendiente');
      for (const [titulo, accion] of opciones) {
        const boton = document.createElement('button');
        boton.type = 'button';
        boton.className = 'btn btn-sm btn-outline-success me-2 mb-1';
        boton.textContent = titulo;
        boton.addEventListener('click', async () => {
          boton.disabled = true;
          try { await accion(); } catch (err) {
            if (err.status === 401) irAAcceso();
            else alerta('cuenta-alert', 'danger', mensajeError(err));
          } finally { boton.disabled = false; }
        });
        if (titulo === 'Anular') acciones.append(input);
        acciones.append(boton);
      }
    }
    if (['preparando', 'enviado', 'entregado'].includes(p.estado)) {
      const motivo = document.createElement('input');
      motivo.className = 'form-control form-control-sm d-inline-block w-auto me-2 mb-1';
      motivo.placeholder = 'Motivo de la devolución';
      motivo.setAttribute('aria-label', `Motivo de la devolución del pedido ${p.id}`);
      motivo.maxLength = 1000;
      const boton = document.createElement('button');
      boton.type = 'button';
      boton.className = 'btn btn-sm btn-outline-success me-2 mb-1';
      boton.textContent = 'Solicitar devolución';
      boton.addEventListener('click', async () => {
        boton.disabled = true;
        try {
          const texto = motivo.value.trim();
          if (!texto) throw new Error('Indica el motivo de la devolución.');
          await solicitarDevolucion(p.id, texto);
          alerta('cuenta-alert', 'success', `Solicitud de devolución del pedido N° ${p.id} enviada.`);
          await cargarSolicitudes();
        } catch (err) {
          if (err.status === 401) irAAcceso();
          else alerta('cuenta-alert', 'danger', mensajeError(err));
        } finally { boton.disabled = false; }
      });
      acciones.append(motivo, boton);
    }
    tr.append(acciones);
    return tr;
  });
  if (!filas.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 6;
    td.textContent = 'Aún no tienes pedidos.';
    tr.append(td);
    filas.push(tr);
  }
  $('mis-ordenes').replaceChildren(...filas);
}
$('actualizar-pedidos').addEventListener('click', async () => {
  try { await cargarPedidos(); } catch (err) {
    if (err.status === 401) irAAcceso();
    else alerta('cuenta-alert', 'danger', mensajeError(err));
  }
});

async function cargarSolicitudes() {
  const solicitudes = await getSolicitudes();
  const filas = solicitudes.map(sol => {
    const tr = document.createElement('tr');
    tr.dataset.solicitud = sol.id;
    tr.append(
      celda(sol.id, '', 'N°'), celda(sol.pedido_id, '', 'Pedido'), celda(fecha(sol.creado_en), '', 'Fecha'),
      celda(sol.motivo, '', 'Motivo'), celda(sol.estado, '', 'Estado'),
      celda(sol.reembolso ? `${sol.reembolso.estado} · ${formatearPrecio(sol.reembolso.monto_devuelto ?? 0)}` : '—', '', 'Devolución'),
    );
    return tr;
  });
  if (!filas.length) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 6;
    td.textContent = 'No tienes solicitudes de devolución.';
    tr.append(td);
    filas.push(tr);
  }
  $('mis-solicitudes').replaceChildren(...filas);
}

function fila(dl, termino, valor) {
  const dt = document.createElement('dt');
  dt.className = 'col-sm-4 fw-normal text-body-secondary';
  dt.textContent = termino;
  const dd = document.createElement('dd');
  dd.className = 'col-sm-8';
  dd.textContent = valor;
  dl.append(dt, dd);
}

function tablaLineas(lineas) {
  const tabla = document.createElement('table');
  tabla.className = 'table table-sm mb-3';
  tabla.innerHTML = '<thead><tr><th>Producto</th><th class="text-end">Cantidad</th><th class="text-end">Precio</th><th class="text-end">Subtotal</th></tr></thead><tbody></tbody>';
  for (const l of lineas) {
    const tr = document.createElement('tr');
    tr.append(
      celda(l.nombre), celda(String(l.cantidad), 'text-end'),
      celda(l.precioUnitario == null ? '—' : formatearPrecio(l.precioUnitario), 'text-end'),
      celda(l.subtotal == null ? '—' : formatearPrecio(l.subtotal), 'text-end'),
    );
    tabla.tBodies[0].append(tr);
  }
  const envoltorio = document.createElement('div');
  envoltorio.className = 'table-responsive';
  envoltorio.append(tabla);
  return envoltorio;
}

async function cargarDetalle(id) {
  $('detalle-pedido').hidden = false;
  $('detalle-titulo').textContent = `Detalle del pedido N° ${id}`;
  $('detalle-contenido').textContent = 'Cargando detalle…';
  try {
    const { pedido, faltantes, requestId } = await getPedidoDetalle(id);
    const contenido = $('detalle-contenido');
    contenido.replaceChildren();
    if (faltantes.length) {
      alerta('detalle-alert', 'warning',
        `Parte del detalle no está disponible en este momento (${faltantes.join(', ')}). Código de seguimiento: ${requestId}`);
    }
    const dl = document.createElement('dl');
    dl.className = 'row mb-3';
    const d = pedido.direccion;
    fila(dl, 'Estado', pedido.estado);
    fila(dl, 'Creado', fecha(pedido.creadoEn));
    fila(dl, 'Pagado', fecha(pedido.pagadoEn));
    fila(dl, 'Pago', pedido.pago ? (ESTADO_PAGO[pedido.pago.estado] ?? pedido.pago.estado)
      : (faltantes.includes('pago') ? 'No disponible' : 'Sin pago'));
    fila(dl, 'Comprobante', pedido.comprobante?.numero ?? (faltantes.includes('comprobante') ? 'No disponible' : '—'));
    fila(dl, 'Dirección', d ? [`${d.calle} ${d.numero}`, d.departamento, d.comuna].filter(Boolean).join(', ') : '—');
    fila(dl, 'Subtotal', pedido.subtotal == null ? '—' : formatearPrecio(pedido.subtotal));
    fila(dl, 'Envío', pedido.costoEnvio == null ? '—' : formatearPrecio(pedido.costoEnvio));
    fila(dl, 'Total', pedido.total == null ? '—' : formatearPrecio(pedido.total));
    const historial = (pedido.historial?.items ?? []).map(e => `${e.estado} (${fecha(e.fecha)})`).join(' → ');
    fila(dl, 'Historial', historial || '—');
    contenido.append(dl, tablaLineas(pedido.lineas ?? []));
  } catch (err) {
    $('detalle-contenido').replaceChildren();
    if (err.status === 401) return irAAcceso('expirada');
    // Ajeno o inexistente: mismo mensaje, sin datos del pedido.
    alerta('detalle-alert', 'danger', err.status === 404
      ? `Pedido no encontrado. Código de seguimiento: ${err.requestId}`
      : mensajeError(err));
  }
}

mostrarMotivo('cuenta-alert');

try {
  const usuario = await requerirSesion(['cliente']);
  const p = usuario.perfil;
  $('dato-nombre').textContent = `${p.nombres} ${p.apellidos}`;
  $('dato-rut').textContent = p.rut;
  $('dato-email').textContent = p.email;
  $('dato-telefono').textContent = p.telefono;
  $('dato-direccion').textContent = [p.direccion, p.comuna].filter(Boolean).join(', ');
  const pedidoId = new URLSearchParams(location.search).get('pedido');
  if (pedidoId) await cargarDetalle(pedidoId);
  await cargarPedidos();
  await cargarSolicitudes();
} catch (err) {
  if (err.status === 401) irAAcceso('expirada');
  else alerta('cuenta-alert', 'danger', mensajeError(err));
}
