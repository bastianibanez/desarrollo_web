import { getCatalogo } from './api.js';
import { formatearPrecio } from './formato.js';
import { agregarAlCarrito } from './carrito.js';
import { imagenDeItem, imagenHero } from './imagenes.js';
import { mensajeError } from './sesion.js';
import './navbar.js';

document.getElementById('hero-image').src = imagenHero();

const main = document.querySelector('main');
const aviso = document.createElement('p');
aviso.id = 'catalogo-estado';
aviso.className = 'alert alert-info';
aviso.setAttribute('role', 'status');
aviso.textContent = 'Cargando catálogo…';
main.prepend(aviso);
main.setAttribute('aria-busy', 'true');

let combos = [], productos = [], cargado = false;
try {
  try {
    ({ combos, productos } = await getCatalogo());
  } catch (err) {
    // Un token vencido se descarta en api.js; se reintenta como visitante.
    if (err.status !== 401) throw err;
    ({ combos, productos } = await getCatalogo());
  }
  cargado = true;
  aviso.remove();
} catch (err) {
  // No se muestran datos locales ni un catálogo vacío: el error queda a la vista.
  aviso.className = 'alert alert-danger';
  aviso.setAttribute('role', 'alert');
  aviso.textContent = `No se pudo cargar el catálogo. ${mensajeError(err)}`;
} finally {
  main.removeAttribute('aria-busy');
}

// row-cols-2 bajo 768px, row-cols-md-4 desde ahí: cada slide trae una fila completa
const desktop = window.matchMedia('(min-width: 768px)');

function renderCatalogo() {
  if (!cargado) return;
  renderSeccion('combos', combos, 'combo');
  for (const seccion of ['bowls', 'bebestibles', 'snacks']) {
    const items = productos.filter((p) => p.categoria?.toLowerCase() === seccion);
    renderSeccion(seccion, items, 'producto');
  }
}

renderCatalogo();
renderHero();
desktop.addEventListener('change', renderCatalogo);

function renderHero() {
  const power = combos.find((c) => c.nombre === 'Combo Power');
  if (!cargado || !power) return;
  document.getElementById('hero-precio').textContent = formatearPrecio(power.precio);
  const oferta = document.getElementById('hero-oferta');
  const texto = document.getElementById('hero-oferta-texto');
  if (power.precio_oferta != null) {
    oferta.textContent = formatearPrecio(power.precio_oferta);
    texto.textContent = 'tu precio de cliente';
  } else {
    oferta.textContent = 'Ingresa';
    texto.textContent = 'y obtén precio de cliente';
  }
  document.getElementById('hero-precios').hidden = false;
}

function renderSeccion(seccion, items, tipo) {
  const carousel = document.getElementById(`carousel-${seccion}`);
  const inner = carousel.querySelector('.carousel-inner');
  const porSlide = desktop.matches ? 4 : 2;
  inner.replaceChildren();
  if (!items.length) {
    const vacio = document.createElement('p');
    vacio.className = 'text-body-secondary';
    vacio.textContent = 'No hay productos en esta sección.';
    inner.append(vacio);
    return;
  }

  for (let i = 0; i < items.length; i += porSlide) {
    const slide = document.createElement('div');
    slide.className = i === 0 ? 'carousel-item active' : 'carousel-item';
    slide.innerHTML = '<div class="row row-cols-2 row-cols-md-4 g-3 g-lg-4"></div>'
    for (const item of items.slice(i, i + porSlide)) {
      slide.firstElementChild.append(crearCard(item, tipo));
    }
    inner.append(slide);
  }

  bootstrap.Carousel.getOrCreateInstance(carousel, { interval: false });
}

function crearCard(item, tipo) {
  const col = document.createElement('div');
  col.className = 'col';
  col.innerHTML = `
    <div class="card h-100 position-relative">
      <span class="badge text-bg-success position-absolute top-0 start-0 m-2 d-none oferta-badge">Oferta</span>
      <div class="product-media"></div>
      <div class="card-body d-flex flex-column">
        <h3 class="h6 card-title"></h3>
        <p class="small text-body-secondary flex-grow-1"></p>
        <div class="d-flex flex-wrap justify-content-between align-items-center gap-2">
          <div class="lh-sm precio-bloque">
            <del class="d-none small text-body-secondary precio-antes"></del>
            <span class="d-block fw-semibold precio"></span>
          </div>
          <button class="btn btn-sm btn-success" type="button">Agregar</button>
        </div>
      </div>
    </div>`;
  col.querySelector('h3').textContent = item.nombre;
  const media = col.querySelector('.product-media');
  const foto = imagenDeItem(tipo, item.nombre);
  if (foto) {
    const imagen = document.createElement('img');
    imagen.className = 'product-image rounded-top';
    imagen.src = foto;
    imagen.alt = item.nombre;
    imagen.loading = 'lazy';
    imagen.width = 400;
    imagen.height = 400;
    media.replaceWith(imagen);
  } else {
    media.className = 'product-placeholder rounded-top d-flex align-items-center justify-content-center';
    media.textContent = 'Imagen no disponible';
  }
  col.querySelector('p').textContent = item.descripcion;
  // precio_oferta solo llega para clientes registrados; si no viene, se muestra el precio normal
  const oferta = item.precio_oferta != null;
  const precioFinal = oferta ? item.precio_oferta : item.precio;
  col.querySelector('.precio').textContent = formatearPrecio(precioFinal);
  if (oferta) {
    col.querySelector('.precio').classList.add('text-success');
    col.querySelector('.oferta-badge').classList.remove('d-none');
    const antes = col.querySelector('.precio-antes');
    antes.textContent = formatearPrecio(item.precio);
    antes.classList.replace('d-none', 'd-block');
  }
  const disponible = item.disponible;
  const boton = col.querySelector('button');
  if (!disponible) {
    boton.disabled = true;
    boton.textContent = 'Agotado';
  } else {
    boton.addEventListener('click', () => {
      agregarAlCarrito(tipo, { ...item, precio: precioFinal });
    });
  }
  return col;
}
