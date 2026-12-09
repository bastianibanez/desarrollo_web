import {
  crearCliente, crearProducto, crearUsuario, editarCliente, editarProducto,
  editarUsuario, eliminarProducto, getCategorias, getClientes, getComunas,
  getProductos, getUsuarios, getCajas, asignarCaja, cancelarPedido,
  getReporte, getPedidos, getDespacho, avanzarPedido, iniciarPagoPedido, urlPagoSimulado, enviarComprobante,
  getSolicitudes, decidirSolicitud,
} from './api.js';
import { formatearPrecio } from './formato.js';
import { validarRut } from './rut.js';
import { alerta, cerrarSesion, irAAcceso, mensajeError, mostrarMotivo, requerirSesion } from './sesion.js';

const $ = (id) => document.getElementById(id);
const aviso = (tipo, mensaje) => {
  alerta('panel-alert', tipo, mensaje);
  $('panel-alert').scrollIntoView({ behavior: 'smooth', block: 'center' });
};

// --- Helpers para armar tablas sin insertar HTML (los textos vienen de usuarios) ---
function celda(contenido, clase = '') {
  const td = document.createElement('td');
  if (clase) td.className = clase;
  td.append(contenido ?? '');
  return td;
}

function insignia(texto, tipo) {
  const span = document.createElement('span');
  span.className = `badge text-bg-${tipo}`;
  span.textContent = texto;
  return span;
}

function boton(texto, clase, alHacerClick) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = `btn btn-sm btn-${clase}`;
  b.textContent = texto;
  b.addEventListener('click', alHacerClick);
  return b;
}

function acciones(...botones) {
  const td = document.createElement('td');
  td.className = 'text-end';
  botones.forEach((b, i) => td.append(...(i ? [' ', b] : [b])));
  return td;
}

function llenarTabla(id, filas, columnas) {
  if (filas.length === 0) {
    const td = celda('Sin registros', 'text-body-secondary');
    td.colSpan = columnas;
    const tr = document.createElement('tr');
    tr.append(td);
    $(id).replaceChildren(tr);
    return;
  }
  $(id).replaceChildren(...filas);
}

const rotular = (tr, rotulos) => rotulos.forEach((rotulo, i) => { if (tr.cells[i]) tr.cells[i].dataset.label = rotulo; });

const fila = (...celdas) => {
  const tr = document.createElement('tr');
  tr.append(...celdas);
  return tr;
};

// Ejecuta una acción, muestra el mensaje de éxito o el error, y sale si la sesión venció
async function intentar(accion, exito) {
  try {
    await accion();
    if (exito) aviso('success', exito);
  } catch (err) {
    if (err.status === 401) irAAcceso();
    else aviso('danger', mensajeError(err));
  }
}

function rellenar(form, datos) {
  for (const [campo, valor] of Object.entries(datos)) {
    const el = form.elements.namedItem(campo);
    if (el) el.value = valor ?? '';
  }
  form.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

const cargarSelect = (id, items, texto) => {
  for (const item of items) $(id).add(new Option(texto(item), item.id));
};

// --- Clientes ---
async function cargarClientes() {
  const clientes = await getClientes();
  llenarTabla('admin-clientes', clientes.map(filaCliente), 7);
}

function filaCliente(c) {
  const activo = Boolean(c.activo);
  return fila(
    celda(c.id),
    celda(`${c.nombres} ${c.apellidos}`),
    celda(c.rut),
    celda(c.email),
    celda(c.email_verificado_at ? insignia('Sí', 'success') : insignia('Pendiente', 'warning')),
    celda(activo ? insignia('Activo', 'success') : insignia('Inactivo', 'secondary')),
    acciones(
      boton('Editar', 'outline-secondary', () => rellenar($('admin-cliente-form'), c)),
      boton(activo ? 'Desactivar' : 'Activar', activo ? 'outline-danger' : 'outline-success', () =>
        intentar(async () => {
          await editarCliente(c.id, { activo: !activo });
          await cargarClientes();
        }, activo ? 'Cliente desactivado' : 'Cliente activado')),
    ),
  );
}

$('ac-rut').addEventListener('input', (e) => {
  e.target.setCustomValidity(validarRut(e.target.value) ? '' : 'RUT inválido');
});

$('admin-cliente-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const { id, ...datos } = Object.fromEntries(new FormData(e.target));
  datos.comuna_id = Number(datos.comuna_id);
  intentar(async () => {
    if (id) await editarCliente(id, datos);
    else await crearCliente(datos);
    e.target.reset();
    await cargarClientes();
  }, id ? 'Cliente actualizado' : 'Cliente registrado: se envió el enlace de confirmación a su correo');
});

// --- Usuarios (funcionarios) ---
async function cargarUsuarios() {
  const usuarios = await getUsuarios();
  llenarTabla('admin-usuarios', usuarios.map(filaUsuario), 5);
}

function filaUsuario(u) {
  const activo = Boolean(u.activo);
  return fila(
    celda(u.id),
    celda(u.identificador),
    celda(u.rol),
    celda(activo ? insignia('Activo', 'success') : insignia('Inactivo', 'secondary')),
    acciones(
      boton('Editar', 'outline-secondary', () =>
        rellenar($('admin-usuario-form'), { id: u.id, identificador: u.identificador, rol: u.rol, password: '' })),
      boton(activo ? 'Desactivar' : 'Activar', activo ? 'outline-danger' : 'outline-success', () =>
        intentar(async () => {
          await editarUsuario(u.id, { activo: !activo });
          await cargarUsuarios();
        }, activo ? 'Usuario desactivado' : 'Usuario activado')),
    ),
  );
}

$('admin-usuario-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const { id, password, ...datos } = Object.fromEntries(new FormData(e.target));
  if (!id && !password) {
    aviso('danger', 'La contraseña inicial es obligatoria al crear un usuario');
    return;
  }
  if (password) datos.password = password;
  intentar(async () => {
    if (id) await editarUsuario(id, datos);
    else await crearUsuario(datos);
    e.target.reset();
    await cargarUsuarios();
  }, id ? 'Usuario actualizado' : 'Usuario creado');
});

// --- Productos ---
async function cargarProductos() {
  const productos = await getProductos(true);
  llenarTabla('admin-productos', productos.map(filaProducto), 7);
}

function filaProducto(p) {
  return fila(
    celda(p.id),
    celda(p.nombre),
    celda(p.categoria),
    celda(formatearPrecio(p.precio), 'text-end'),
    celda(p.precio_oferta != null ? formatearPrecio(p.precio_oferta) : '—', 'text-end'),
    celda(p.activo === false ? insignia('Retirado', 'secondary') : p.stock > 0 ? String(p.stock) : insignia('Agotado', 'danger'), 'text-end'),
    acciones(
      boton('Editar', 'outline-secondary', () => rellenar($('producto-form'), p)),
      boton('Eliminar', 'outline-danger', () => {
        if (!confirm(`¿Eliminar "${p.nombre}"?`)) return;
        intentar(async () => {
          await eliminarProducto(p.id);
          await cargarProductos();
        }, 'Producto eliminado');
      }),
    ),
  );
}

$('producto-form').addEventListener('submit', (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  const datos = {
    nombre: f.nombre,
    descripcion: f.descripcion || null,
    precio: Number(f.precio),
    precio_oferta: f.precio_oferta === '' ? null : Number(f.precio_oferta),
    stock: Number(f.stock),
    categoria_id: Number(f.categoria_id),
  };
  intentar(async () => {
    if (f.id) await editarProducto(f.id, datos);
    else await crearProducto(datos);
    e.target.reset();
    await cargarProductos();
  }, f.id ? 'Producto actualizado' : 'Producto creado');
});

// --- Caja, reportes y despacho ---
let cajaId;
let seleccionado;
const fecha = value => value ? new Date(value).toLocaleString('es-CL') : '—';
const dinero = valor => (valor == null ? 'No disponible' : formatearPrecio(valor));
const ENVIO = { simulado: 'Envío simulado registrado.', pendiente: 'Envío por correo en curso.', enviado: 'Enviado por correo.', fallido: 'El envío por correo falló.' };
async function cargarCaja() {
  const [cajas, usuarios] = await Promise.all([getCajas(), getUsuarios()]);
  const caja = cajas.find(c => c.nombre === 'Web');
  cajaId = caja?.id;
  $('caja-actual').textContent = usuarios.find(u => u.id === caja?.cajero_id)?.identificador || 'Sin asignar';
  $('caja-cajero').replaceChildren(new Option('Elige un cajero', ''));
  cargarSelect('caja-cajero', usuarios.filter(u => u.rol === 'cajero' && u.activo), u => u.identificador);
}
$('caja-form').addEventListener('submit', e => {
  e.preventDefault();
  intentar(async () => {
    if (!cajaId) throw new Error('Caja Web no disponible');
    await asignarCaja(cajaId, $('caja-cajero').value);
    await cargarCaja();
  }, 'Cajero asignado');
});
$('admin-anular-form').addEventListener('submit', e => {
  e.preventDefault();
  intentar(async () => {
    await cancelarPedido($('an-orden').value, $('an-motivo').value.trim(), crypto.randomUUID());
    e.target.reset();
  }, 'Pedido anulado');
});
$('reporte-form').addEventListener('submit', e => {
  e.preventDefault();
  intentar(async () => {
    const reporte = await getReporte($('rep-desde').value, $('rep-hasta').value);
    llenarTabla('reporte-ventas', reporte.ventas.map(v => fila(celda(v.id), celda(fecha(v.fecha)),
      celda(v.pedidoId), celda(v.estadoPedido), celda(formatearPrecio(v.total), 'text-end'))), 5);
    $('reporte-cantidad').textContent = reporte.cantidad ?? 'No disponible';
    $('reporte-cobrado').textContent = dinero(reporte.cobrado);
    $('reporte-devuelto').textContent = dinero(reporte.devuelto);
    $('reporte-total').textContent = dinero(reporte.neto);
    if (reporte.incompleto) {
      aviso('warning', `Parte del reporte no está disponible en este momento. Código de seguimiento: ${reporte.requestId}`);
    }
  });
});
async function cargarPagos() {
  const { pedidos, incompleto, requestId } = await getPedidos('cajero');
  if (incompleto) aviso('warning', `El estado de pago de algunos pedidos no está disponible. Código de seguimiento: ${requestId}`);
  llenarTabla('caja-pendientes', pedidos.map(p => {
    const botones = [];
    if (p.estado === 'pendiente') {
      botones.push(boton('Iniciar pago', 'success', () => intentar(async () => {
        const pago = await iniciarPagoPedido(p.id, crypto.randomUUID());
        const enlace = document.createElement('a');
        enlace.href = urlPagoSimulado(pago.checkout_url);
        enlace.target = '_blank';
        enlace.rel = 'noopener noreferrer';
        enlace.textContent = ' Abrir pago simulado';
        aviso('info', 'Abre el simulador y actualiza la lista al terminar.');
        $('panel-alert').append(enlace);
      })));
    }
    if (p.ventaId) {
      botones.push(boton('Reenviar comprobante', 'outline-success', () => intentar(async () => {
        const comprobante = await enviarComprobante(p.ventaId);
        aviso('success', `Comprobante ${comprobante.numero} reenviado. ${ENVIO[comprobante.estado_envio] ?? ''}`);
      })));
    }
    const tr = fila(celda(p.id), celda(p.estado), celda(fecha(p.creadoEn)),
      celda(p.total == null ? '—' : formatearPrecio(p.total), 'text-end'),
      celda(p.pago?.estado || (p.pagoNoDisponible ? 'No disponible' : 'Sin pago')), acciones(...botones));
    tr.dataset.pedido = p.id;
    rotular(tr, ['N°', 'Estado', 'Fecha', 'Total', 'Pago']);
    return tr;
  }), 6);
}
$('comprobante-form').addEventListener('submit', e => {
  e.preventDefault();
  intentar(async () => {
    const comprobante = await enviarComprobante($('comp-venta').value);
    aviso('success', `Comprobante ${comprobante.numero} emitido. ${ENVIO[comprobante.estado_envio] ?? ''}`);
  });
});
async function cargarDespachos() {
  const { pedidos } = await getPedidos('despacho');
  llenarTabla('despacho-cola', pedidos.filter(p => p.estado !== 'entregado').map(p => {
    const tr = fila(celda(p.id), celda(fecha(p.pagadoEn)), celda(p.estado),
      acciones(boton('Ver', 'outline-success', () => intentar(() => seleccionarPedido(p.id)))));
    tr.dataset.pedido = p.id;
    return tr;
  }), 4);
}
async function seleccionarPedido(id) {
  seleccionado = await getDespacho(id);
  const p = seleccionado;
  $('oi-numero').textContent = p.id;
  $('oi-pagado').textContent = fecha(p.pagadoEn);
  $('oi-cliente').textContent = p.cliente ? `${p.cliente.nombres} ${p.cliente.apellidos}` : '—';
  $('oi-direccion').textContent = p.direccion
    ? [p.direccion.calle, p.direccion.numero, p.direccion.departamento, p.direccion.comuna].filter(Boolean).join(' ')
    : '—';
  $('oi-estado').textContent = p.estado;
  llenarTabla('oi-items', p.lineas.map(l => fila(celda(l.nombre), celda(l.cantidad, 'text-end'))), 2);
  $('btn-imprimir').disabled = false;
  $('btn-preparando').disabled = !['pagado', 'preparando', 'enviado'].includes(p.estado);
  $('btn-preparando').textContent = { pagado: 'Marcar preparando', preparando: 'Marcar enviado', enviado: 'Marcar entregado' }[p.estado] || 'Entregado';
}
$('btn-imprimir').addEventListener('click', () => { if (seleccionado) window.print(); });
$('btn-preparando').addEventListener('click', () => intentar(async () => {
  if (!seleccionado) return;
  const p = seleccionado;
  const accion = { pagado: 'preparacion', preparando: 'envios', enviado: 'entregas' }[p.estado];
  if (!accion) return;
  const nuevo = await avanzarPedido(p.id, accion, p.version);
  await seleccionarPedido(p.id);
  await cargarDespachos();
  aviso('success', `Pedido N° ${p.id} quedó ${nuevo.estado}.`);
}));
$('actualizar-pagos').addEventListener('click', () => intentar(cargarPagos));
$('actualizar-despachos').addEventListener('click', () => intentar(cargarDespachos));

async function cargarSolicitudes() {
  const solicitudes = await getSolicitudes();
  llenarTabla('admin-solicitudes', solicitudes.map(s => {
    const motivo = document.createElement('input');
    motivo.className = 'form-control form-control-sm';
    motivo.placeholder = 'Motivo de la decisión';
    motivo.setAttribute('aria-label', `Motivo de la decisión de la solicitud ${s.id}`);
    motivo.maxLength = 1000;
    const decidir = decision => () => intentar(async () => {
      if (!motivo.value.trim()) throw new Error('Indica el motivo de la decisión.');
      await decidirSolicitud(s.id, decision, motivo.value.trim());
      await cargarSolicitudes();
    }, decision === 'aprobar' ? `Solicitud ${s.id} aprobada` : `Solicitud ${s.id} rechazada`);
    const pendiente = s.estado === 'pendiente';
    const tr = fila(celda(s.id), celda(s.pedido_id), celda(fecha(s.creado_en)), celda(s.motivo), celda(s.estado),
      celda(s.reembolso ? `${s.reembolso.estado} · ${formatearPrecio(s.reembolso.monto_devuelto ?? 0)}` : '—'),
      pendiente ? celda(motivo) : celda(s.decision?.motivo ?? '—'),
      pendiente ? acciones(boton('Aprobar', 'success', decidir('aprobar')), boton('Rechazar', 'outline-danger', decidir('rechazar'))) : celda(''));
    tr.dataset.solicitud = s.id;
    rotular(tr, ['N°', 'Pedido', 'Fecha', 'Motivo del cliente', 'Estado', 'Devolución', 'Motivo de la decisión']);
    return tr;
  }), 8);
}
$('actualizar-solicitudes').addEventListener('click', () => intentar(cargarSolicitudes));

// --- Pestañas según el rol ---
function mostrarSegunRol(rol) {
  document.querySelectorAll('[data-roles]').forEach((el) => {
    el.hidden = !el.dataset.roles.split(' ').includes(rol);
  });
  const primera = document.querySelector('li[data-roles]:not([hidden]) button');
  if (primera) bootstrap.Tab.getOrCreateInstance(primera).show();
}

$('btn-logout').addEventListener('click', cerrarSesion);
mostrarMotivo('panel-alert');

try {
  const usuario = await requerirSesion(['administrador', 'cajero', 'despacho', 'dueno']);
  $('panel-usuario').textContent = `${usuario.identificador} · ${usuario.rol}`;
  mostrarSegunRol(usuario.rol);

  if (usuario.rol === 'administrador') {
    cargarSelect('ac-comuna', await getComunas(), (c) => c.nombre);
    await intentar(cargarClientes);
    await intentar(cargarUsuarios);
    await intentar(cargarCaja);
    await intentar(cargarSolicitudes);
  }
  if (usuario.rol === 'administrador' || usuario.rol === 'dueno') {
    const hoy = new Date();
    const dia = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    $('rep-desde').value = dia(new Date(hoy.getFullYear(), hoy.getMonth(), 1));
    $('rep-hasta').value = dia(hoy);
    $('reporte-form').dispatchEvent(new Event('submit', { cancelable: true }));
  }
  if (usuario.rol === 'cajero') await intentar(cargarPagos);
  if (usuario.rol === 'despacho') await intentar(cargarDespachos);
  if (usuario.rol === 'administrador' || usuario.rol === 'dueno') {
    cargarSelect('pr-categoria', await getCategorias(), (c) => c.nombre);
    await intentar(cargarProductos);
  }
} catch (err) {
  aviso('danger', mensajeError(err));
}
