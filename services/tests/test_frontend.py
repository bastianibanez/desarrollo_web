"""El front habla con el gateway: Bearer, X-Request-ID, reintentos, mensajes y guardia de sesión."""

import shutil
import subprocess
from pathlib import Path

PRELUDIO = r"""
import assert from 'node:assert/strict';
const store = new Map();
globalThis.sessionStorage = { getItem: k => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k) };
let destino = null;
globalThis.location = { pathname: '/panel.html', search: '', replace: url => { destino = url; } };
const calls = [];
let next;
globalThis.fetch = async (url, opts) => { calls.push({ url, opts }); return next(); };
const json = (status, body, headers = {}) => new Response(JSON.stringify(body),
  { status, headers: { 'Content-Type': 'application/json', ...headers } });
const pendiente = p => Promise.race([p, new Promise(r => setTimeout(() => r('pendiente'), 50))]);
const nav = ['anonimo', 'cliente', 'interno'].map(n => ({ dataset: { nav: n }, hidden: true }));
const visibles = () => nav.filter(i => !i.hidden).map(i => i.dataset.nav).join(',');
globalThis.document = { querySelectorAll: selector => (selector === '[data-nav]' ? nav : []) };
"""

API = r"""
const api = await import('./api.js');

next = () => json(200, { access_token: 't1', token_type: 'bearer', expires_in: 60 });
await api.login({ username: 'a@example.com', password: 'clave' });
assert.equal(calls[0].url, 'http://localhost:8000/api/login');
assert.equal(calls[0].opts.method, 'POST');
assert.ok(calls[0].opts.headers['X-Request-ID']);
assert.equal(calls[0].opts.headers.Authorization, undefined);

store.set(api.TOKEN_KEY, 't1');
next = () => json(401, { detail: 'Token inválido o expirado', codigo: 'HTTP_401' }, { 'X-Request-ID': 'R9' });
await assert.rejects(api.logout(), e => e.status === 401 && e.requestId === 'R9'
  && e.message === 'Token inválido o expirado');
assert.equal(calls[1].opts.headers.Authorization, 'Bearer t1');
assert.equal(store.has(api.TOKEN_KEY), false);

next = () => json(429, { detail: 'Límite de solicitudes excedido', codigo: 'HTTP_429' }, { 'Retry-After': '60' });
await assert.rejects(api.login({}), e => e.status === 429 && e.retryAfter === 60);

next = () => { throw new TypeError('Failed to fetch'); };
await assert.rejects(api.login({}), e => e.status === 0 && e.codigo === 'RED' && Boolean(e.requestId));

store.set(api.TOKEN_KEY, 't2');
next = () => json(200, { data: { perfil: { id: '5', identificador: 'c@example.com', rol: 'cliente',
  datosCliente: { nombres: 'Ana', apellidos: 'Soto' } } } });
const perfil = await api.obtenerPerfil();
assert.equal(perfil.rol, 'cliente');
assert.equal(perfil.perfil.nombres, 'Ana');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/graphql');

next = () => json(200, { errors: [{ message: 'Sesión requerida', extensions: { code: 'UNAUTHENTICATED' } }] });
await assert.rejects(api.obtenerPerfil(), e => e.status === 401 && e.codigo === 'UNAUTHENTICATED');
assert.equal(store.has(api.TOKEN_KEY), false);

next = () => json(201, { cliente_id: 7 });
await api.registro({ email: 'x@example.com' }, 'clave-1');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/registro');
assert.equal(calls.at(-1).opts.method, 'POST');
assert.equal(calls.at(-1).opts.headers['Idempotency-Key'], 'clave-1');

next = () => json(200, { message: 'Correo verificado' });
await api.verificarCorreo({ cliente_id: 7, codigo: '123456', password: 'Clave-segura-1' }, 'clave-2');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/clientes/verificar-correo');
assert.equal(calls.at(-1).opts.headers['Idempotency-Key'], 'clave-2');

next = () => json(200, [{ id: 1, nombre: 'Providencia', ciudad: 'Santiago', region: 'Metropolitana', costo_envio: 1990 }]);
assert.equal((await api.getComunas())[0].costo_envio, 1990);
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/comunas');

let intentos = 0;
next = () => ++intentos === 1 ? json(503, { codigo: 'DEPENDENCY_UNAVAILABLE' }) : json(200, []);
assert.deepEqual(await api.getComunas(), []);
assert.equal(intentos, 2);
assert.equal(calls.at(-1).opts.headers['X-Request-ID'], calls.at(-2).opts.headers['X-Request-ID']);

intentos = 0;
next = () => { intentos++; return json(503, { detail: 'Servicio no disponible', codigo: 'DEPENDENCY_UNAVAILABLE' }); };
await assert.rejects(api.registro({}, 'clave-3'), e => e.codigo === 'DEPENDENCY_UNAVAILABLE');
assert.equal(intentos, 1);

intentos = 0;
next = () => { intentos++; throw new DOMException('Plazo agotado', 'TimeoutError'); };
await assert.rejects(api.login({}), e => e.status === 0 && e.codigo === 'TIMEOUT_CLIENTE');
assert.equal(intentos, 1);
assert.ok(calls.at(-1).opts.signal);

store.set(api.TOKEN_KEY, 't3');
next = () => json(200, { errors: [{ message: 'Plazo de consulta agotado', extensions: { code: 'TIMEOUT' } }] });
await assert.rejects(api.obtenerPerfil(), e => e.status === 504
  && e.requestId === calls.at(-1).opts.headers['X-Request-ID']);

store.delete(api.TOKEN_KEY);
next = () => json(200, { data: { catalogo: {
  productos: { items: [
    { id: '3', nombre: 'Bowl', descripcion: null, categoria: { nombre: 'Bowls' }, precio: 7000, precioFinal: 5500, disponible: true },
    { id: '21', nombre: 'Límite', descripcion: 'x', categoria: { nombre: 'Snacks' }, precio: 1990, precioFinal: 1990, disponible: false },
  ] },
  combos: { items: [{ id: '1', nombre: 'Combo', descripcion: 'c', precio: 8490, precioFinal: 8490, disponible: true }] },
} } });
const catalogo = await api.getCatalogo();
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/graphql');
assert.equal(calls.at(-1).opts.headers.Authorization, undefined);
assert.deepEqual(catalogo.productos[0], { id: 3, nombre: 'Bowl', descripcion: '', categoria: 'Bowls',
  precio: 7000, precio_oferta: 5500, disponible: true });
assert.equal(catalogo.productos[1].precio_oferta, null);
assert.equal(catalogo.productos[1].disponible, false);
assert.equal(catalogo.combos[0].id, 1);
assert.equal(catalogo.combos[0].categoria, null);

next = () => json(200, { data: { catalogo: null },
  errors: [{ message: 'inventory no disponible', extensions: { code: 'DEPENDENCY_UNAVAILABLE' } }] });
await assert.rejects(api.getCatalogo(), e => e.status === 503 && e.codigo === 'DEPENDENCY_UNAVAILABLE'
  && Boolean(e.requestId));

store.set(api.TOKEN_KEY, 't4');
next = () => json(200, { data: { misPedidos: { items: [
  { id: '2', estado: 'pendiente', creadoEn: 'x', total: 10480, pago: null },
  { id: '1', estado: 'pagado', creadoEn: 'x', total: 7480, pago: { estado: 'aprobado', monto: 7480 } },
] } } });
let mis = await api.getMisPedidos();
assert.equal(mis.incompleto, false);
assert.equal(mis.pedidos[0].pagoNoDisponible, false);
assert.equal(mis.pedidos[1].pago.estado, 'aprobado');
assert.equal(calls.at(-1).opts.headers.Authorization, 'Bearer t4');

next = () => json(200, { data: { misPedidos: { items: [
  { id: '2', estado: 'pendiente', creadoEn: 'x', total: 10480, pago: null },
  { id: '1', estado: 'pagado', creadoEn: 'x', total: 7480, pago: null },
] } }, errors: [{ message: 'no disponible', path: ['misPedidos', 'items', 1, 'pago'],
  extensions: { code: 'DEPENDENCY_UNAVAILABLE' } }] });
mis = await api.getMisPedidos();
assert.equal(mis.incompleto, true);
assert.equal(mis.pedidos[0].pagoNoDisponible, false);
assert.equal(mis.pedidos[1].pagoNoDisponible, true);
assert.equal(mis.requestId, calls.at(-1).opts.headers['X-Request-ID']);

next = () => json(200, { data: { pedido: null }, errors: [{ message: 'Recurso no disponible',
  path: ['pedido'], extensions: { code: 'NOT_FOUND' } }] });
await assert.rejects(api.getPedidoDetalle(99), e => e.status === 404 && e.codigo === 'NOT_FOUND');
assert.deepEqual(JSON.parse(calls.at(-1).opts.body).variables, { id: '99' });
assert.equal(store.get(api.TOKEN_KEY), 't4');

next = () => json(200, { data: { pedido: { id: '1', pago: null, comprobante: { numero: 'FE-1' }, lineas: [] } },
  errors: [{ message: 'no disponible', path: ['pedido', 'pago'], extensions: { code: 'DEPENDENCY_UNAVAILABLE' } }] });
const detalle = await api.getPedidoDetalle('1');
assert.deepEqual(detalle.faltantes, ['pago']);
assert.equal(detalle.pedido.comprobante.numero, 'FE-1');

next = () => json(200, { data: null, errors: [{ message: 'Sesión requerida', extensions: { code: 'UNAUTHENTICATED' } }] });
await assert.rejects(api.getMisPedidos(), e => e.status === 401);
assert.equal(store.has(api.TOKEN_KEY), false);

store.set(api.TOKEN_KEY, 't5');
next = () => json(201, { id: 4, estado: 'pendiente', total: 9480 });
const cuerpo = { direccion: { calle: 'P', numero: '1', comuna_id: 1 }, items: [{ combo_id: 3, cantidad: 1 }] };
assert.equal((await api.crearPedido(cuerpo, 'clave-pedido')).id, 4);
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/ordenes');
assert.equal(calls.at(-1).opts.headers['Idempotency-Key'], 'clave-pedido');
assert.deepEqual(JSON.parse(calls.at(-1).opts.body), cuerpo);

intentos = 0;
next = () => { intentos++; return json(409, { detail: 'Stock insuficiente', codigo: 'INSUFFICIENT_STOCK' }); };
await assert.rejects(api.crearPedido(cuerpo, 'clave-pedido'), e => e.status === 409 && e.codigo === 'INSUFFICIENT_STOCK');
assert.equal(intentos, 1);

next = () => json(201, { id: 2, estado: 'pendiente', checkout_url: '/simulador/pagos/checkout/abc123' });
const pago = await api.iniciarPagoPedido('4', 'clave-pago');
assert.deepEqual(JSON.parse(calls.at(-1).opts.body), { orden_id: 4 });
assert.equal(api.urlPagoSimulado(pago.checkout_url), 'http://localhost:8000/simulador/pagos/checkout/abc123');
for (const malo of ['https://otro.example/simulador/pagos/checkout/x', '/simulador/pagos/checkout/',
  '/simulador/pagos/checkout/../../api', null]) {
  assert.throws(() => api.urlPagoSimulado(malo), e => e.codigo === 'ENLACE_PAGO_INVALIDO');
}

next = () => json(200, { id: 2, estado: 'aprobado' });
assert.equal((await api.consultarPago(2)).estado, 'aprobado');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/pagos/2');
assert.equal(calls.at(-1).opts.method, undefined);

next = () => json(200, { id: 4, estado: 'cancelado' });
await api.cancelarMiPedido(4, 'No podré recibirlo', 'clave-anular');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/ordenes/4/cancelaciones');
assert.equal(calls.at(-1).opts.headers['Idempotency-Key'], 'clave-anular');

next = () => json(200, { data: { pedidos: { items: [{ id: '7', estado: 'pagado', creadoEn: 'x', pagadoEn: 'y' }] } } });
const cola = await api.getPedidos('despacho');
assert.equal(cola.pedidos[0].id, '7');
const pedidaCola = JSON.parse(calls.at(-1).opts.body).query;
assert.ok(!pedidaCola.includes('total') && !pedidaCola.includes('pago'));

next = () => json(200, {
  data: { pedidos: { items: [{ id: '8', estado: 'pagado', creadoEn: 'x', pagadoEn: 'y', total: 9480, ventaId: '3', pago: null }] } },
  errors: [{ message: 'No disponible', path: ['pedidos', 'items', 0, 'pago'], extensions: { code: 'DEPENDENCY_UNAVAILABLE' } }],
});
const caja = await api.getPedidos('cajero');
assert.equal(caja.pedidos[0].pagoNoDisponible, true);
assert.equal(caja.incompleto, true);

next = () => json(200, { id: 7, estado: 'preparando', version: 3 });
await api.avanzarPedido(7, 'preparacion', 2);
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/ordenes/7/preparacion');
assert.deepEqual(JSON.parse(calls.at(-1).opts.body), { version: 2 });
assert.ok(calls.at(-1).opts.headers['Idempotency-Key']);

next = () => json(200, { data: { reporteVentas: { cantidadVentas: 2, totalCobrado: null, totalDevuelto: null, netoCobrado: null, ventas: { items: [] } } },
  errors: ['totalCobrado', 'totalDevuelto', 'netoCobrado'].map(campo => ({ message: 'No disponible', path: ['reporteVentas', campo], extensions: { code: 'DEPENDENCY_UNAVAILABLE' } })) });
const reporte = await api.getReporte('2026-12-01', '2026-12-08');
assert.equal(reporte.cantidad, 2);
assert.equal(reporte.cobrado, null);
assert.equal(reporte.totalesNoDisponibles, true);

next = () => json(200, { data: { reporteVentas: { cantidadVentas: 1, totalCobrado: '9480', totalDevuelto: '0', netoCobrado: '9480', ventas: { items: [] } } } });
const completo = await api.getReporte('2026-12-01', '2026-12-08');
assert.equal(completo.neto, 9480);
assert.equal(completo.totalesNoDisponibles, false);

next = () => json(200, { numero: 'FE-00000001', estado_envio: 'simulado' });
await api.enviarComprobante(5);
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/ventas/5/comprobante/envios');
assert.ok(calls.at(-1).opts.headers['Idempotency-Key']);

next = () => json(201, { id: 1, estado: 'pendiente' });
await api.solicitarDevolucion('9', 'Llegó dañado');
assert.deepEqual(JSON.parse(calls.at(-1).opts.body), { pedido_id: 9, motivo: 'Llegó dañado' });

next = () => json(202, { id: 1, estado: 'aprobada' });
await api.decidirSolicitud(1, 'aprobar', 'Verificado');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/solicitudes-reembolso/1/decisiones');
assert.deepEqual(JSON.parse(calls.at(-1).opts.body), { decision: 'aprobar', motivo: 'Verificado' });

next = () => json(200, { items: [{ id: 1, nombres: 'Ana' }], paginacion: { pagina: 1, limite: 50, total: 1 } });
assert.equal((await api.getClientes())[0].nombres, 'Ana');
assert.equal(calls.at(-1).url, 'http://localhost:8000/api/admin/clientes?limite=50');
"""

GUARDIA = r"""
const s = await import('./sesion.js');
const perfil = rol => () => json(200, { data: { perfil: { id: '1', rol, datosCliente: null } } });
assert.equal(visibles(), 'anonimo');

assert.equal(await pendiente(s.requerirSesion(['administrador'])), 'pendiente');
assert.equal(destino, 'acceso.html?motivo=sin-sesion&volver=panel.html');
assert.equal(calls.length, 0);

store.set('access_token', 'vencido');
next = () => json(401, { detail: 'Token inválido o expirado', codigo: 'HTTP_401' });
assert.equal(await pendiente(s.requerirSesion(['administrador'])), 'pendiente');
assert.equal(destino, 'acceso.html?motivo=expirada&volver=panel.html');
assert.equal(store.has('access_token'), false);

store.set('access_token', 't');
next = perfil('cliente');
assert.equal(await pendiente(s.requerirSesion(['administrador'])), 'pendiente');
assert.equal(destino, 'cuenta.html?motivo=sin-permiso');
assert.equal(visibles(), 'cliente');

next = perfil('administrador');
assert.equal((await s.requerirSesion(['administrador'])).rol, 'administrador');
assert.equal(store.get('rol'), 'administrador');
assert.equal(visibles(), 'interno');

next = () => json(503, { detail: 'Servicio no disponible', codigo: 'HTTP_503' });
await assert.rejects(s.requerirSesion(['administrador']), e => e.status === 503);
assert.equal(store.get('access_token'), 't');

next = () => json(200, { message: 'Sesión finalizada' });
await s.cerrarSesion();
assert.equal(destino, 'acceso.html?motivo=cerrada');
assert.equal(store.has('access_token'), false);
assert.equal(store.has('rol'), false);

const { ApiError } = await import('./api.js');
assert.equal(s.mensajeError(new ApiError({ status: 504, codigo: 'DEPENDENCY_TIMEOUT', requestId: 'R1' })),
  'Un servicio interno tardó demasiado en responder. Inténtalo en unos minutos. Código de seguimiento: R1');
assert.equal(s.mensajeError(new ApiError({ status: 429, codigo: 'HTTP_429', retryAfter: 30 })),
  'Demasiados intentos. Espera 30 segundos.');
assert.equal(s.mensajeError(new ApiError({ status: 401, codigo: 'HTTP_401', mensaje: 'Credenciales inválidas' })),
  'Credenciales inválidas');

const caja = {};
globalThis.document = { getElementById: () => caja };
location.search = '?motivo=expirada';
s.mostrarMotivo('acceso-alert');
assert.equal(caja.className, 'alert alert-warning');
assert.equal(caja.textContent, 'Tu sesión expiró. Ingresa nuevamente.');
"""


def run_node(tmp_path, script):
    src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    for name in ("api.js", "sesion.js", "navbar.js"):
        shutil.copyfile(src / name, tmp_path / name)
    (tmp_path / "package.json").write_text('{"type":"module"}')
    result = subprocess.run(
        ["node", "--input-type=module", "-e", PRELUDIO + script],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_api_habla_con_gateway(tmp_path):
    run_node(tmp_path, API)


def test_guardia_de_sesion(tmp_path):
    run_node(tmp_path, GUARDIA)
