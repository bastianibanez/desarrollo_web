import { categorias, productos } from './demo-datos.js';
import './demo.js';

const base = import.meta.env?.VITE_API_URL || 'http://localhost:8000/api';
export const API_BASE = base.endsWith('/') ? base.slice(0, -1) : base;
export const TOKEN_KEY = 'access_token';
export const ROL_KEY = 'rol';
const TIMEOUT_MS = 10000;
const REINTENTABLE = new Set([0, 503, 504]);

export class ApiError extends Error {
  constructor({ status, codigo, mensaje, requestId, retryAfter = null }) {
    super(mensaje || 'No se pudo completar la operación.');
    Object.assign(this, { status, codigo, requestId, retryAfter });
  }
}

async function enviar(path, options, requestId) {
  const headers = { 'Content-Type': 'application/json', 'X-Request-ID': requestId, ...options.headers };
  const token = sessionStorage.getItem(TOKEN_KEY);
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(API_BASE + path, { ...options, headers, signal: AbortSignal.timeout(TIMEOUT_MS) });
  } catch (err) {
    throw new ApiError({ status: 0, codigo: err.name === 'TimeoutError' ? 'TIMEOUT_CLIENTE' : 'RED', requestId });
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401) sessionStorage.removeItem(TOKEN_KEY);
    throw new ApiError({
      status: res.status,
      codigo: data?.codigo || `HTTP_${res.status}`,
      mensaje: typeof data?.detail === 'string' ? data.detail : null,
      requestId: res.headers.get('X-Request-ID') || requestId,
      retryAfter: Number(res.headers.get('Retry-After')) || null,
    });
  }
  return data;
}

async function request(path, options = {}, { lectura = !options.method || options.method === 'GET', requestId = crypto.randomUUID() } = {}) {
  try {
    return await enviar(path, options, requestId);
  } catch (err) {
    if (!lectura || !REINTENTABLE.has(err.status)) throw err;
    await new Promise(r => setTimeout(r, 500));
    return enviar(path, options, requestId);
  }
}

const CODIGO_A_STATUS = { UNAUTHENTICATED: 401, FORBIDDEN: 403, NOT_FOUND: 404, TIMEOUT: 504, DEPENDENCY_UNAVAILABLE: 503 };

function errorGraphql(errors, requestId) {
  const issue = errors.find(e => e.extensions?.code === 'UNAUTHENTICATED') || errors[0];
  const codigo = issue.extensions?.code || 'FIELD_ERROR';
  if (codigo === 'UNAUTHENTICATED') sessionStorage.removeItem(TOKEN_KEY);
  return new ApiError({ status: CODIGO_A_STATUS[codigo] || 400, codigo, mensaje: issue.message, requestId });
}

async function enviarGraphql(query, variables) {
  const requestId = crypto.randomUUID();
  const result = await request('/graphql', { method: 'POST', body: JSON.stringify({ query, variables }) }, { lectura: true, requestId });
  return { data: result.data ?? null, errores: result.errors ?? [], requestId };
}

// Todo o nada: cualquier error rechaza la operación.
async function graphql(query, variables = {}) {
  const { data, errores, requestId } = await enviarGraphql(query, variables);
  if (errores.length) throw errorGraphql(errores, requestId);
  return data;
}

// Admite datos parciales: solo rechaza si falta la raíz pedida o si la sesión no es válida.
// Devuelve los errores de campo para que la pantalla avise qué parte no está disponible.
async function graphqlParcial(query, variables, raiz) {
  const { data, errores, requestId } = await enviarGraphql(query, variables);
  const sinSesion = errores.some(e => e.extensions?.code === 'UNAUTHENTICATED');
  if (sinSesion || data?.[raiz] == null) {
    if (errores.length) throw errorGraphql(errores, requestId);
    return { valor: null, errores, requestId };
  }
  return { valor: data[raiz], errores, requestId };
}

// true si algún error apunta exactamente a esta ruta (por ejemplo misPedidos.items.0.pago).
const errorEn = (errores, ruta) => errores.some(e =>
  Array.isArray(e.path) && e.path.length === ruta.length && e.path.every((parte, i) => parte === ruta[i]));

const copia = value => structuredClone(value);
const cliente = {
  id: 1, nombres: 'Camila', apellidos: 'Soto', rut: '12.345.678-5',
  email: 'camila@example.com', telefono: '+56 9 1234 5678',
  direccion: 'Av. Providencia 1234', comuna: 'Providencia', comuna_id: 1,
  activo: true, email_verificado_at: '2026-11-01T12:00:00-03:00',
};
const usuarios = [
  { id: 1, identificador: cliente.email, rol: 'cliente', activo: true },
  { id: 2, identificador: 'admin@example.com', rol: 'administrador', activo: true },
  { id: 3, identificador: 'caja@example.com', rol: 'cajero', activo: true },
  { id: 4, identificador: 'despacho@example.com', rol: 'despacho', activo: true },
];
const pedidos = [
  { id: '1003', estado: 'pagado', total: 9480, creadoEn: '2026-11-09T12:00:00-03:00', pagadoEn: '2026-11-09T12:05:00-03:00', ventaId: '503', pago: { id: '703', estado: 'aprobado' } },
  { id: '1002', estado: 'enviado', total: 10480, creadoEn: '2026-11-08T13:00:00-03:00', pagadoEn: '2026-11-08T13:05:00-03:00', ventaId: '502', pago: { id: '702', estado: 'aprobado' } },
  { id: '1001', estado: 'entregado', total: 9980, creadoEn: '2026-11-07T12:00:00-03:00', pagadoEn: '2026-11-07T12:05:00-03:00', ventaId: '501', pago: { id: '701', estado: 'aprobado' } },
];
// Catálogo real (G03). El contrato usa ID como texto, camelCase y categoría como objeto;
// se adapta a la forma que ya usan las tarjetas y el carrito.
const CATALOGO = `query Catalogo {
  catalogo(limite: 50) {
    productos { items { id nombre descripcion categoria { nombre } precio precioFinal disponible } }
    combos { items { id nombre descripcion precio precioFinal disponible } }
  }
}`;
const aItemCatalogo = item => ({
  id: Number(item.id),
  nombre: item.nombre,
  descripcion: item.descripcion ?? '',
  categoria: item.categoria?.nombre ?? null,
  precio: item.precio,
  precio_oferta: item.precioFinal < item.precio ? item.precioFinal : null,
  disponible: item.disponible,
});
export async function getCatalogo() {
  const { catalogo } = await graphql(CATALOGO);
  return {
    productos: catalogo.productos.items.map(aItemCatalogo),
    combos: catalogo.combos.items.map(aItemCatalogo),
  };
}

// Mis pedidos (G01): orders entrega el pedido y payments el estado de pago.
// pago null sin error = sin intento de pago; pago null con error = dato no disponible.
const MIS_PEDIDOS = `query MisPedidos {
  misPedidos(limite: 50) { items { id estado creadoEn total pago { estado monto } } }
}`;
export async function getMisPedidos() {
  const { valor, errores, requestId } = await graphqlParcial(MIS_PEDIDOS, {}, 'misPedidos');
  const pedidos = (valor?.items ?? []).map((p, i) => ({
    ...p,
    pagoNoDisponible: p.pago === null && errorEn(errores, ['misPedidos', 'items', i, 'pago']),
  }));
  return { pedidos, incompleto: errores.length > 0, requestId };
}

// Detalle de un pedido (G02). Un pedido ajeno o inexistente responde NOT_FOUND (404).
const PEDIDO = `query Pedido($id: ID!) {
  pedido(id: $id) {
    id estado creadoEn pagadoEn venceEn subtotal descuento costoEnvio total
    direccion { calle numero departamento comuna }
    lineas { tipo nombre cantidad precioUnitario subtotal }
    pago { estado monto }
    comprobante { numero }
    historial { items { estado fecha } }
  }
}`;
export async function getPedidoDetalle(id) {
  const { valor, errores, requestId } = await graphqlParcial(PEDIDO, { id: String(id) }, 'pedido');
  const faltantes = ['pago', 'comprobante', 'historial', 'lineas']
    .filter(campo => errores.some(e => Array.isArray(e.path) && e.path[0] === 'pedido' && e.path[1] === campo));
  return { pedido: valor, faltantes, requestId };
}

// Datos locales que todavía usa panel.html (F07 fuera de la integración de esta versión).
export const getProductos = async () => copia(productos);
export const getCategorias = async () => copia(categorias);
export const getClientes = async () => [copia(cliente)];
export const getUsuarios = async () => copia(usuarios);
export const getCajas = async () => [{ id: 1, nombre: 'Web', cajero_id: 3 }];
export const getPedidos = async (_rol, filtros = {}) => copia(pedidos.filter(p => !filtros.estado || p.estado === filtros.estado));
export const getPedido = async id => {
  const pedido = pedidos.find(p => p.id === String(id));
  if (!pedido) throw new Error('Este pedido no está incluido en la demo.');
  return copia(pedido);
};
export const getDespacho = async id => ({
  ...await getPedido(id), version: 1, cliente: copia(cliente),
  direccion: { calle: 'Av. Providencia', numero: '1234', departamento: '501', comuna: 'Providencia' },
  lineas: [{ nombre: 'Bowl Pollo Teriyaki', cantidad: 1 }],
});
export const getReporte = async (desde, hasta) => {
  const ventas = pedidos.filter(p => (!desde || p.pagadoEn.slice(0, 10) >= desde) && (!hasta || p.pagadoEn.slice(0, 10) <= hasta))
    .map(p => ({ id: p.ventaId, pedidoId: p.id, fecha: p.pagadoEn, total: p.total }));
  return { ventas, total: ventas.reduce((total, v) => total + v.total, 0) };
};
const soloLectura = async () => { throw new Error('Demo estática: esta acción no guarda cambios ni realiza cobros.'); };

export const login = datos => request('/login', { method: 'POST', body: JSON.stringify(datos) });
export const logout = () => request('/logout', { method: 'POST' });
export const obtenerPerfil = async () => {
  const { perfil } = await graphql(`{ perfil { id identificador rol clienteId correoVerificado datosCliente { nombres apellidos rut email telefono direccion comuna } } }`);
  return { ...perfil, perfil: perfil.datosCliente };
};

const enviarConClave = (path, body, clave) =>
  request(path, { method: 'POST', body: JSON.stringify(body), headers: { 'Idempotency-Key': clave } });

export const getComunas = () => request('/comunas');
export const registro = (datos, clave) => enviarConClave('/registro', datos, clave);
export const verificarCorreo = (datos, clave) => enviarConClave('/clientes/verificar-correo', datos, clave);
export const crearPedido = (datos, clave) => enviarConClave('/ordenes', datos, clave);
export const iniciarPagoPedido = (ordenId, clave) => enviarConClave('/pagos', { orden_id: Number(ordenId) }, clave);
export const consultarPago = id => request(`/pagos/${encodeURIComponent(id)}`);
export const cancelarMiPedido = (ordenId, motivo, clave) =>
  enviarConClave(`/ordenes/${encodeURIComponent(ordenId)}/cancelaciones`, { motivo }, clave);

const RUTA_PAGO_SIMULADO = '/simulador/pagos/checkout/';
export function urlPagoSimulado(checkoutUrl) {
  if (typeof checkoutUrl !== 'string' || !checkoutUrl.startsWith(RUTA_PAGO_SIMULADO)
    || checkoutUrl.length === RUTA_PAGO_SIMULADO.length || checkoutUrl.includes('..')) {
    throw new ApiError({ status: 0, codigo: 'ENLACE_PAGO_INVALIDO', mensaje: 'El enlace de pago recibido no es válido.' });
  }
  return new URL(checkoutUrl, API_BASE).href;
}

export const crearOrden = soloLectura;
export const iniciarPago = soloLectura;
export const crearCliente = soloLectura;
export const editarCliente = soloLectura;
export const crearUsuario = soloLectura;
export const editarUsuario = soloLectura;
export const crearProducto = soloLectura;
export const editarProducto = soloLectura;
export const eliminarProducto = soloLectura;
export const asignarCaja = soloLectura;
export const cancelarPedido = soloLectura;
export const avanzarPedido = soloLectura;
export const enviarComprobante = soloLectura;
