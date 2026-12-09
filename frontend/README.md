# Fit Express · frontend

HTML, Bootstrap y JavaScript sin framework, servidos por Nginx en `http://localhost:5173` y construidos con Vite. Todas las llamadas van al API Gateway (`VITE_API_URL`, por defecto `http://localhost:8000/api`).

| Pantalla | Backend |
| --- | --- |
| `acceso.html`, `confirmar.html` | Login, logout, registro y verificación de correo (S01, S02, S04, S05) |
| `index.html` | Catálogo y precio del banner por GraphQL (G03) |
| `carrito.html` | Comunas (S06), pedido con `Idempotency-Key` (S20), pago simulado (S34, S35) y checkout del simulador por el gateway |
| `cuenta.html` | Perfil (G04), Mis pedidos (G01) y detalle (G02) con datos parciales, cancelación (S23), solicitud y seguimiento de devoluciones excepcionales (S37, S38) |
| `panel.html` | Según el rol: clientes y funcionarios (S07–S12), productos (G03 con stock, S17–S19), caja Web (S28, S29), anulación (S23), devoluciones (S38, S40), reporte (G06), caja del cajero (G05, S34, S33) y despacho (G05, G02, S24–S26) |

```sh
docker compose up -d --build
npm ci --prefix frontend
npm run dev --prefix frontend
npm run build --prefix frontend
```

| Situación | Comportamiento |
| --- | --- |
| Sin sesión o sesión expirada | Vuelve a `acceso.html` con «Ingresa para continuar.» o «Tu sesión expiró. Ingresa nuevamente.» |
| Rol sin permiso | Vuelve a la página del rol con «Tu perfil no tiene acceso a esa página.» |
| Dependencia caída o lenta | Un reintento en lecturas; luego mensaje comprensible con código de seguimiento |
| GraphQL con datos parciales | Muestra lo disponible y avisa qué parte falta, con código de seguimiento |
| Stock insuficiente o datos inválidos | Mensaje del error y sin pedido nuevo |

El token se guarda en `sessionStorage` y se descarta ante un 401. El carrito vive en `localStorage` (`fitexpress-carrito`). Bootstrap y las imágenes se cargan desde CDN.

La prueba `services/tests/test_frontend.py` ejecuta `api.js` y `sesion.js` en Node con `fetch` simulado.
