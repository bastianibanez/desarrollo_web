import { consultarPago, crearPedido, getComunas, iniciarPagoPedido, urlPagoSimulado } from './api.js';
import { formatearPrecio } from './formato.js';
import { leerCarrito, cambiarCantidad, quitarDelCarrito, vaciarCarrito } from './carrito.js';
import { imagenDeItem } from './imagenes.js';
import { irAAcceso, mensajeError, requerirSesion } from './sesion.js';

const $ = (id) => document.getElementById(id);
const COMPRA = 'compra-pendiente';
const INTENTO = 'checkout-intento';

const leer = (clave) => JSON.parse(sessionStorage.getItem(clave) || 'null');
const guardar = (clave, valor) => sessionStorage.setItem(clave, JSON.stringify(valor));

let comunas = [];
try { comunas = await getComunas(); } catch (err) { alerta('danger', mensajeError(err)); }
for (const c of comunas) {
  $('comuna').add(new Option(`${c.nombre}`, c.id));
}

// Los datos del comprador vienen del perfil autenticado.
try {
  const usuario = await requerirSesion(['cliente']);
  const p = usuario.perfil;
  $('comprador-nombre').textContent = `${p.nombres} ${p.apellidos}`;
  $('comprador-rut').textContent = p.rut;
  $('comprador-email').textContent = p.email;
  $('comprador-telefono').textContent = p.telefono;
} catch (err) {
  alerta('danger', mensajeError(err));
}
render();
mostrarCompra();

$('comuna').addEventListener('change', render);
$('carrito-lista').addEventListener('click', onClickLista);
$('checkout-form').addEventListener('submit', confirmar);
$('continuar-pago').addEventListener('click', pagar);
$('revisar-pago').addEventListener('click', () => revisarPago());
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && leer(COMPRA)?.pagoId) revisarPago({ silencioso: true });
});

function render() {
  const items = leerCarrito();
  $('carrito-lista').replaceChildren(...items.map(crearLinea));
  if (!items.length) {
    const vacio = document.createElement('li');
    vacio.className = 'list-group-item px-0 py-4 text-body-secondary';
    vacio.textContent = 'Tu carrito está vacío.';
    $('carrito-lista').append(vacio);
  }

  const subtotal = items.reduce((s, i) => s + i.precio * i.cantidad, 0);
  const comuna = comunas.find((c) => c.id === Number($('comuna').value));
  const faltaComuna = items.length > 0 && !comuna;
  const envio = items.length && comuna ? comuna.costo_envio : 0;
  $('subtotal').textContent = formatearPrecio(subtotal);
  $('despacho').textContent = faltaComuna ? 'Elige una comuna' : formatearPrecio(envio);
  $('total').textContent = faltaComuna ? 'Por calcular' : formatearPrecio(subtotal + envio);

  $('btn-pagar').disabled = !items.length || Boolean(leer(COMPRA));
  $('btn-pagar').textContent = 'Crear pedido';
}

function cuerpoPedido() {
  const departamento = $('departamento').value.trim();
  return {
    direccion: {
      calle: $('calle').value.trim(),
      numero: $('numero').value.trim(),
      ...(departamento ? { departamento } : {}),
      comuna_id: Number($('comuna').value),
    },
    items: leerCarrito().map((i) => ({
      [i.tipo === 'combo' ? 'combo_id' : 'producto_id']: i.id,
      cantidad: i.cantidad,
    })),
  };
}

function claveDelIntento(cuerpo) {
  const texto = JSON.stringify(cuerpo);
  const previo = leer(INTENTO);
  if (previo?.cuerpo === texto) return previo.clave;
  const clave = crypto.randomUUID();
  guardar(INTENTO, { clave, cuerpo: texto });
  return clave;
}

async function confirmar(e) {
  e.preventDefault();
  const form = $('checkout-form');
  form.classList.add('was-validated');
  if (!form.checkValidity()) {
    alerta('warning', 'Completa la calle, el número y la comuna de despacho.');
    form.reportValidity();
    return;
  }
  if (!leerCarrito().length) return alerta('warning', 'Tu carrito está vacío.');

  const cuerpo = cuerpoPedido();
  const clave = claveDelIntento(cuerpo);
  const boton = $('btn-pagar');
  boton.disabled = true;
  boton.textContent = 'Creando pedido…';
  try {
    const pedido = await crearPedido(cuerpo, clave);
    guardar(COMPRA, { pedidoId: pedido.id, total: pedido.total, venceEn: pedido.vence_en });
    sessionStorage.removeItem(INTENTO);
    vaciarCarrito();
    form.classList.remove('was-validated');
    render();
    mostrarCompra();
    alerta('success', `Pedido N° ${pedido.id} creado por ${formatearPrecio(pedido.total)}. Ahora inicia el pago.`);
  } catch (err) {
    if (err.status === 401) return irAAcceso('expirada');
    alerta('danger', mensajeError(err));
    render();
  }
}

function mostrarCompra() {
  const compra = leer(COMPRA);
  $('pago-pendiente').hidden = !compra;
  if (!compra) return;
  $('pago-resumen').textContent = `Pedido N° ${compra.pedidoId} · Total ${formatearPrecio(compra.total)}`
    + (compra.venceEn ? ` · Reserva hasta ${new Date(compra.venceEn).toLocaleTimeString('es-CL')}` : '');
  $('ver-pedido').href = `cuenta.html?pedido=${encodeURIComponent(compra.pedidoId)}`;
  $('revisar-pago').hidden = !compra.pagoId;
  if (compra.checkoutUrl) {
    $('abrir-pago').href = compra.checkoutUrl;
    $('abrir-pago').hidden = false;
  }
  render();
}

async function pagar() {
  const compra = leer(COMPRA);
  if (!compra) return;
  const boton = $('continuar-pago');
  boton.disabled = true;
  try {
    const pago = await iniciarPagoPedido(compra.pedidoId, crypto.randomUUID());
    guardar(COMPRA, { ...compra, pagoId: pago.id, checkoutUrl: urlPagoSimulado(pago.checkout_url) });
    mostrarCompra();
    alerta('info', 'Abre el pago simulado. Cuando termines, vuelve a esta pestaña para ver el resultado.');
  } catch (err) {
    if (err.status === 401) return irAAcceso('expirada');
    alerta('danger', mensajeError(err));
  } finally {
    boton.disabled = false;
  }
}

async function revisarPago({ silencioso = false } = {}) {
  const compra = leer(COMPRA);
  if (!compra?.pagoId) return;
  try {
    const pago = await consultarPago(compra.pagoId);
    if (pago.estado === 'aprobado') {
      sessionStorage.removeItem(COMPRA);
      $('pago-pendiente').hidden = true;
      render();
      alertaConEnlace('success', `Pago aprobado. Tu pedido N° ${compra.pedidoId} quedó pagado.`,
        `cuenta.html?pedido=${encodeURIComponent(compra.pedidoId)}`, 'Ver pedido');
    } else if (pago.estado === 'rechazado') {
      guardar(COMPRA, { pedidoId: compra.pedidoId, total: compra.total, venceEn: compra.venceEn });
      $('abrir-pago').hidden = true;
      mostrarCompra();
      alerta('warning', 'El pago fue rechazado. Puedes reintentarlo con «Iniciar o reintentar pago».');
    } else if (!silencioso) {
      alerta('info', 'El pago sigue pendiente. Complétalo en la pestaña del pago simulado.');
    }
  } catch (err) {
    if (err.status === 401) return irAAcceso('expirada');
    alerta('danger', mensajeError(err));
  }
}

function crearLinea(item) {
  const li = document.createElement('li');
  li.className = 'list-group-item px-0 py-4 d-flex align-items-center gap-3';
  li.dataset.tipo = item.tipo;
  li.dataset.id = item.id;
  li.innerHTML = `
    <div class="product-media"></div>
    <div class="flex-grow-1">
      <h3 class="h6 mb-1"></h3>
      <p class="small text-body-secondary mb-2"></p>
      <div class="d-flex justify-content-between align-items-center small">
        <span class="fw-semibold precio"></span>
        <div class="d-flex align-items-center gap-2">
          <div class="btn-group btn-group-sm">
            <button type="button" class="btn btn-outline-success" data-accion="menos">−</button>
            <span class="btn btn-outline-success disabled cantidad"></span>
            <button type="button" class="btn btn-outline-success" data-accion="mas">+</button>
          </div>
          <button type="button" class="btn btn-link btn-sm link-secondary" data-accion="quitar">Quitar</button>
        </div>
      </div>
    </div>`;
  li.querySelector('h3').textContent = item.nombre;
  const media = li.querySelector('.product-media');
  const foto = imagenDeItem(item.tipo, item.nombre);
  if (foto) {
    const imagen = document.createElement('img');
    imagen.className = 'product-image rounded-3';
    imagen.src = foto;
    imagen.alt = item.nombre;
    imagen.loading = 'lazy';
    imagen.width = 88;
    imagen.height = 88;
    media.replaceWith(imagen);
  } else {
    media.className = 'product-placeholder rounded-3 d-flex align-items-center justify-content-center p-2';
    media.textContent = 'Imagen no disponible';
  }
  li.querySelector('p').textContent = item.descripcion;
  li.querySelector('.cantidad').textContent = item.cantidad;
  li.querySelector('.precio').textContent = formatearPrecio(item.precio * item.cantidad);
  return li;
}

// Un solo listener para toda la lista: sigue funcionando aunque render() recree las líneas
function onClickLista(e) {
  const accion = e.target.dataset.accion;
  if (!accion) return;
  const { tipo, id } = e.target.closest('li').dataset;
  if (accion === 'mas') cambiarCantidad(tipo, Number(id), 1);
  if (accion === 'menos') cambiarCantidad(tipo, Number(id), -1);
  if (accion === 'quitar') quitarDelCarrito(tipo, Number(id));
  render();
}

function alerta(tipo, mensaje) {
  $('checkout-alert').className = `alert alert-${tipo}`;
  $('checkout-alert').textContent = mensaje;
}

function alertaConEnlace(tipo, mensaje, href, texto) {
  alerta(tipo, `${mensaje} `);
  const enlace = document.createElement('a');
  enlace.href = href;
  enlace.className = 'alert-link';
  enlace.textContent = texto;
  $('checkout-alert').append(enlace);
}
