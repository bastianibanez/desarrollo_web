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

export const login = datos => request('/login', { method: 'POST', body: JSON.stringify(datos) });
export const logout = () => request('/logout', { method: 'POST' });
export const obtenerPerfil = async () => {
  const { perfil } = await graphql(`{ perfil { id identificador rol clienteId correoVerificado datosCliente { nombres apellidos rut email telefono direccion comuna } } }`);
  return { ...perfil, perfil: perfil.datosCliente };
};

const enviarConClave = (path, body, clave) =>
  request(path, { method: 'POST', body: JSON.stringify(body), headers: { 'Idempotency-Key': clave } });

export async function getComunas() {
  const comunas = await request('/comunas');
  const orden = new Intl.Collator('es-CL');
  return comunas.sort((a, b) => orden.compare(a.nombre, b.nombre) || a.id - b.id);
}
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

export const cancelarPedido = cancelarMiPedido;
const nuevaClave = () => crypto.randomUUID();
const conClave = (metodo, path, body) =>
  request(path, { method: metodo, body: body === undefined ? undefined : JSON.stringify(body), headers: { 'Idempotency-Key': nuevaClave() } });
const items = pagina => pagina?.items ?? [];

export const getClientes = async () => items(await request('/admin/clientes?limite=50'));
export const crearCliente = datos => conClave('POST', '/admin/clientes', datos);
export const editarCliente = (id, cambios) => conClave('PATCH', `/admin/clientes/${encodeURIComponent(id)}`, cambios);
export const getUsuarios = async () => items(await request('/admin/usuarios?limite=50'));
export const crearUsuario = datos => conClave('POST', '/admin/usuarios', datos);
export const editarUsuario = (id, cambios) => conClave('PATCH', `/admin/usuarios/${encodeURIComponent(id)}`, cambios);
export const getCajas = () => request('/cajas');
export const asignarCaja = (cajaId, cajeroId) => conClave('PATCH', `/cajas/${encodeURIComponent(cajaId)}`, { cajero_id: Number(cajeroId) });
export const crearProducto = datos => conClave('POST', '/productos', datos);
export const editarProducto = (id, datos) => conClave('PUT', `/productos/${encodeURIComponent(id)}`, datos);
export const eliminarProducto = id => conClave('DELETE', `/productos/${encodeURIComponent(id)}`);
export const avanzarPedido = (id, accion, version) =>
  conClave('POST', `/ordenes/${encodeURIComponent(id)}/${accion}`, version ? { version } : {});
export const enviarComprobante = ventaId => conClave('POST', `/ventas/${encodeURIComponent(ventaId)}/comprobante/envios`);
export const solicitarDevolucion = (pedidoId, motivo) => conClave('POST', '/solicitudes-reembolso', { pedido_id: Number(pedidoId), motivo });
export const getSolicitudes = async (estado = '') =>
  items(await request(`/solicitudes-reembolso?limite=50${estado ? `&estado=${encodeURIComponent(estado)}` : ''}`));
export const decidirSolicitud = (id, decision, motivo) =>
  conClave('POST', `/solicitudes-reembolso/${encodeURIComponent(id)}/decisiones`, { decision, motivo });

const PRODUCTOS_ADMIN = `query ProductosAdmin {
  catalogo(filtros: { productos: { incluirInactivos: true } }, limite: 50) {
    categorias { id nombre }
    productos { items { id nombre descripcion categoria { id nombre } precio precioOferta stock activo } }
  }
}`;
async function catalogoAdmin() {
  const { catalogo } = await graphql(PRODUCTOS_ADMIN);
  return catalogo;
}
export async function getProductos() {
  const catalogo = await catalogoAdmin();
  return catalogo.productos.items.map(p => ({
    id: Number(p.id),
    nombre: p.nombre,
    descripcion: p.descripcion ?? '',
    categoria: p.categoria.nombre,
    categoria_id: Number(p.categoria.id),
    precio: p.precio,
    precio_oferta: p.precioOferta,
    stock: p.stock,
    activo: p.activo,
  }));
}
export async function getCategorias() {
  const catalogo = await catalogoAdmin();
  return (catalogo.categorias ?? []).map(c => ({ id: Number(c.id), nombre: c.nombre }));
}

const CAMPOS_PEDIDOS = {
  despacho: 'id estado creadoEn pagadoEn',
  cajero: 'id estado creadoEn pagadoEn total ventaId pago { estado }',
  administrador: 'id estado creadoEn pagadoEn total ventaId pago { estado }',
};
export async function getPedidos(rol, filtros = {}) {
  const query = `query Pedidos($filtros: FiltrosPedidos) { pedidos(filtros: $filtros, limite: 50) { items { ${CAMPOS_PEDIDOS[rol] ?? CAMPOS_PEDIDOS.despacho} } } }`;
  const { valor, errores, requestId } = await graphqlParcial(query, { filtros }, 'pedidos');
  const pedidos = (valor?.items ?? []).map((p, i) => ({
    ...p,
    pagoNoDisponible: p.pago === null && errorEn(errores, ['pedidos', 'items', i, 'pago']),
  }));
  return { pedidos, incompleto: errores.length > 0, requestId };
}

const DESPACHO = `query Despacho($id: ID!) {
  pedido(id: $id) {
    id estado version pagadoEn
    cliente { nombres apellidos telefono }
    direccion { calle numero departamento comuna }
    lineas { nombre cantidad }
    historial { items { estado fecha } }
  }
}`;
export async function getDespacho(id) {
  const { pedido } = await graphql(DESPACHO, { id: String(id) });
  return pedido;
}

const REPORTE = `query Reporte($desde: String!, $hasta: String!) {
  reporteVentas(desde: $desde, hasta: $hasta, limite: 50) {
    cantidadVentas totalCobrado totalDevuelto netoCobrado
    ventas { items { id pedidoId fecha estadoPedido total } }
  }
}`;
export async function getReporte(desde, hasta) {
  const { valor, errores, requestId } = await graphqlParcial(REPORTE, { desde, hasta }, 'reporteVentas');
  const reporte = valor ?? {};
  const aNumero = v => (v == null ? null : Number(v));
  return {
    cantidad: reporte.cantidadVentas ?? null,
    ventas: reporte.ventas?.items ?? [],
    cobrado: aNumero(reporte.totalCobrado),
    devuelto: aNumero(reporte.totalDevuelto),
    neto: aNumero(reporte.netoCobrado),
    totalesNoDisponibles: ['totalCobrado', 'totalDevuelto', 'netoCobrado']
      .some(campo => errorEn(errores, ['reporteVentas', campo])),
    incompleto: errores.length > 0,
    requestId,
  };
}
