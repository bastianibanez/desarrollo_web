import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from comun import GATEWAY, consultar_base
from evidencia import Bloqueada

NAVEGADOR = ("escritorio", "movil")
API = ("api",)
PRODUCTO = "Bowl Frutas"
PEDIDO_API = {
    "direccion": {"calle": "Prueba", "numero": "1", "comuna_id": 1},
    "items": [{"producto_id": 2, "cantidad": 1}],
}


@dataclass
class Prueba:
    id: str
    flujo: str
    requisitos: str
    criterio: str
    escenario: str
    esperado: str
    funcion: object
    viewports: tuple = NAVEGADOR
    bloqueo: str = ""
    extra: dict = field(default_factory=dict)


def uno(filas, campo="n"):
    return filas[0][campo] if filas else 0


def utc():
    return datetime.now(UTC).isoformat()


def sesiones_activas(ev, cuenta, nombre):
    return uno(
        ev.persistencia(
            nombre,
            "auth",
            "SELECT COUNT(*) AS n FROM sesiones WHERE usuario_id=? AND expira_at>?",
            [ev.cuentas[cuenta]["id"], utc()],
        )
    )


def pedidos_de(ev, cuenta, nombre):
    return uno(
        ev.persistencia(
            nombre,
            "orders",
            "SELECT COUNT(*) AS n FROM ordenes WHERE cliente_id=? AND checkout_completo=1",
            [ev.cuentas[cuenta]["cliente_id"]],
        )
    )


def producto(ev, nombre, etiqueta):
    filas = ev.persistencia(
        etiqueta,
        "inventory",
        "SELECT id, nombre, stock, precio FROM productos WHERE nombre=?",
        [nombre],
    )
    return filas[0]


def alerta(ev, selector, contiene, timeout=20000):
    ev.page.locator(selector).filter(has_text=contiene).wait_for(timeout=timeout)
    return ev.texto(selector)


def agregar(ev, nombre):
    ev.ir("index.html")
    tarjeta = ev.page.locator(".card").filter(
        has=ev.page.locator("h3", has_text=nombre)
    )
    tarjeta.get_by_role("button").first.click()


def completar_direccion(ev):
    ev.page.fill("#calle", "Av. Providencia")
    ev.page.fill("#numero", "1234")
    ev.page.select_option("#comuna", "1")


def crear_pedido(ev):
    ev.page.click("#btn-pagar")
    alerta(ev, "#checkout-alert", "Pedido N°")
    return ev.page.evaluate(
        "JSON.parse(sessionStorage.getItem('compra-pendiente')).pedidoId"
    )


def pagar(ev, resultado):
    ev.page.click("#continuar-pago")
    ev.page.locator("#abrir-pago").wait_for(state="visible")
    enlace = ev.page.get_attribute("#abrir-pago", "href")
    ev.page.goto(enlace)
    ev.captura(f"simulador-{resultado}")
    ev.page.get_by_role(
        "button", name="Aprobar" if resultado == "aprobado" else "Rechazar"
    ).click()
    ev.page.locator("#estado").filter(has_text=resultado).wait_for()
    ev.ir("carrito.html")
    ev.page.click("#revisar-pago")
    return alerta(
        ev,
        "#checkout-alert",
        "Pago aprobado" if resultado == "aprobado" else "rechazado",
    )


def estado_pedido(ev, pedido_id, nombre):
    return ev.persistencia(
        nombre,
        "orders",
        "SELECT o.id, o.estado, o.total, o.subtotal, o.costo_envio, "
        "(SELECT COUNT(*) FROM ventas v WHERE v.orden_id=o.id) AS ventas, "
        "(SELECT COUNT(*) FROM comprobantes c JOIN ventas v ON v.id=c.venta_id WHERE v.orden_id=o.id) AS comprobantes "
        "FROM ordenes o WHERE o.id=?",
        [pedido_id],
    )[0]


def pagos_de(ev, pedido_id, nombre):
    return [
        f["estado"]
        for f in ev.persistencia(
            nombre,
            "payments",
            "SELECT id, estado, monto FROM pagos WHERE pedido_id=? ORDER BY id",
            [pedido_id],
        )
    ]


def p01(ev):
    antes = sesiones_activas(ev, "cliente-a", "sesiones activas de A antes")
    ev.ir("acceso.html")
    ev.captura("formulario")
    ev.ingresar("cliente-a")
    ev.captura("cuenta")
    red = ev.preparar_red()
    ev.verificar("Llega a cuenta.html", "cuenta.html" in ev.page.url, ev.page.url)
    ev.verificar(
        "Muestra el nombre del perfil",
        ev.texto("#dato-nombre") == "Ana Prueba",
        ev.texto("#dato-nombre"),
    )
    ev.verificar(
        "POST /api/login 200",
        any(f["ruta"] == "/api/login" and f["estado"] == 200 for f in red),
        [f["estado"] for f in ev.solicitudes("POST", "/api/login")],
    )
    ev.verificar(
        "POST /api/graphql 200 con perfil",
        any(f["ruta"] == "/api/graphql" and f["estado"] == 200 for f in red),
        len(ev.solicitudes("POST", "/api/graphql")),
    )
    despues = sesiones_activas(ev, "cliente-a", "sesiones activas de A después")
    ev.verificar(
        "Auth registra una sesión nueva", despues == antes + 1, f"{antes} → {despues}"
    )


def p02(ev):
    antes = sesiones_activas(ev, "cliente-a", "sesiones activas de A antes")
    ev.ingresar("cliente-a", password="incorrecta-e3", esperar=False)
    texto = alerta(ev, "#acceso-alert", "Credenciales")
    ev.captura("credenciales-invalidas")
    ev.preparar_red()
    ev.verificar(
        "Mensaje de credenciales inválidas", "Credenciales inválidas" in texto, texto
    )
    ev.verificar("Sigue en acceso.html", "acceso.html" in ev.page.url, ev.page.url)
    ev.verificar(
        "POST /api/login 401",
        [f["estado"] for f in ev.solicitudes("POST", "/api/login")] == [401],
        [f["estado"] for f in ev.solicitudes("POST", "/api/login")],
    )
    despues = sesiones_activas(ev, "cliente-a", "sesiones activas de A después")
    ev.verificar("No se crea sesión", despues == antes, f"{antes} → {despues}")


def p03(ev):
    resultados = {}
    for pagina in ("cuenta.html", "panel.html"):
        ev.ir(pagina)
        ev.page.wait_for_url("**/acceso.html?motivo=sin-sesion*")
        texto = alerta(ev, "#acceso-alert", "Ingresa para continuar")
        ev.captura(f"sin-sesion-{pagina.split('.')[0]}")
        resultados[pagina] = (ev.page.url, texto)
    ev.preparar_red()
    for pagina, (url, texto) in resultados.items():
        ev.verificar(
            f"{pagina} lleva a acceso con motivo sin-sesion",
            "motivo=sin-sesion" in url and f"volver={pagina}" in url,
            url,
        )
        ev.verificar(
            f"{pagina} muestra «Ingresa para continuar.»",
            "Ingresa para continuar." in texto,
            texto,
        )
    ev.verificar(
        "Sin llamadas de datos protegidos",
        not ev.solicitudes("POST", "/api/graphql"),
        len(ev.solicitudes("POST", "/api/graphql")),
    )


def p04(ev):
    for _ in range(6):
        with ev.page.expect_response(lambda r: r.url.endswith("/api/login")):
            ev.ingresar("cliente-b", password="incorrecta-e3", esperar=False)
    texto = alerta(ev, "#acceso-alert", "Demasiados intentos")
    ev.captura("demasiados-intentos")
    ev.preparar_red()
    estados = [f["estado"] for f in ev.solicitudes("POST", "/api/login")]
    ev.verificar("El sexto intento responde 429", estados[-1:] == [429], estados)
    ev.verificar("Mensaje con la espera", "Demasiados intentos. Espera" in texto, texto)
    ev.abrir()
    ev.ingresar("cliente-a")
    ev.captura("otro-usuario-ingresa")
    ev.verificar(
        "Otro usuario desde la misma IP ingresa",
        "cuenta.html" in ev.page.url,
        ev.page.url,
    )
    ev.comandos.append(
        {
            "hora": "",
            "comando": "espera de 61 s para reiniciar el contador por minuto",
            "salida": "",
            "codigo": 0,
        }
    )
    time.sleep(61)


def p05(ev):
    ev.ingresar("cliente-a")
    ev.ir("panel.html")
    ev.page.wait_for_url("**/cuenta.html?motivo=sin-permiso*")
    texto = alerta(ev, "#cuenta-alert", "no tiene acceso")
    ev.captura("cliente-en-panel")
    estado, _ = ev.api("GET", "/api/admin/clientes", cuenta="cliente-a")
    ev.preparar_red()
    ev.verificar(
        "Vuelve a cuenta.html con motivo sin-permiso",
        "motivo=sin-permiso" in ev.page.url,
        ev.page.url,
    )
    ev.verificar(
        "Mensaje de perfil sin acceso",
        "Tu perfil no tiene acceso a esa página." in texto,
        texto,
    )
    ev.verificar(
        "La API de administración responde 403 al cliente", estado == 403, estado
    )


def p06(ev):
    ev.ingresar("cliente-a")
    ev.captura("sesion-vigente")
    r = ev.comando(
        "exec",
        "-T",
        "auth",
        "python",
        "-m",
        "services.manage",
        "expirar-sesiones",
        "--usuario-id",
        str(ev.cuentas["cliente-a"]["id"]),
    )
    activas = sesiones_activas(ev, "cliente-a", "sesiones activas de A tras expirar")
    ev.recargar()
    ev.page.wait_for_url("**/acceso.html?motivo=expirada*")
    texto = alerta(ev, "#acceso-alert", "expiró")
    ev.captura("sesion-expirada")
    ev.preparar_red()
    estados = [f["estado"] for f in ev.solicitudes("POST", "/api/graphql")]
    ev.verificar("Comando del operador sin error", r.returncode == 0, r.stdout.strip())
    ev.verificar("Auth no deja sesiones activas de A", activas == 0, activas)
    ev.verificar("El gateway responde 401 al recargar", 401 in estados, estados)
    ev.verificar("Mensaje de sesión expirada", "Tu sesión expiró" in texto, texto)
    ev.ingresar("cliente-a")
    ev.verificar("Puede ingresar de nuevo", "cuenta.html" in ev.page.url, ev.page.url)


def p07(ev):
    ev.ingresar("cliente-a")
    try:
        ev.comando("stop", "auth")
        ev.recargar()
        caida = alerta(ev, "#cuenta-alert", "Código de seguimiento")
        ev.captura("auth-detenido")
    finally:
        ev.comando("start", "auth")
        ev.saludables()
    ev.recargar()
    ev.page.locator("#dato-nombre").filter(has_text="Ana").wait_for()
    ev.captura("auth-recuperado")
    try:
        ev.comando("pause", "auth")
        ev.recargar()
        lenta = alerta(ev, "#cuenta-alert", "Código de seguimiento", timeout=30000)
        ev.captura("auth-congelado")
    finally:
        ev.comando("unpause", "auth")
        ev.saludables()
    ev.recargar()
    ev.page.locator("#dato-nombre").filter(has_text="Ana").wait_for()
    ev.captura("auth-reanudado")
    red = ev.preparar_red()
    estados = [f["estado"] for f in red if f["ruta"] == "/api/graphql"]
    ev.verificar("Auth detenido: 503 con reintento", estados.count(503) >= 2, estados)
    ev.verificar(
        "Auth detenido: mensaje comprensible", "no está disponible" in caida, caida
    )
    ev.verificar("Auth congelado: 504 con reintento", estados.count(504) >= 2, estados)
    ev.verificar(
        "Auth congelado: mensaje comprensible", "tardó demasiado" in lenta, lenta
    )
    ev.verificar(
        "La misma sesión funciona al recuperar",
        ev.texto("#dato-nombre") == "Ana Prueba",
        ev.texto("#dato-nombre"),
    )


def p08(ev):
    ev.ingresar("cliente-a")
    token = ev.page.evaluate("sessionStorage.getItem('access_token')")
    antes = sesiones_activas(ev, "cliente-a", "sesiones activas de A antes de salir")
    ev.page.click("#btn-logout")
    ev.page.wait_for_url("**/acceso.html?motivo=cerrada*")
    texto = alerta(ev, "#acceso-alert", "Cerraste")
    ev.captura("sesion-cerrada")
    estado, respuesta = ev.api(
        "POST", "/api/graphql", {"query": "{ perfil { id } }"}, token=token
    )
    despues = sesiones_activas(
        ev, "cliente-a", "sesiones activas de A después de salir"
    )
    ev.preparar_red()
    codigo = (
        (respuesta.get("errors") or [{}])[0].get("extensions", {}).get("code")
        if isinstance(respuesta, dict)
        else None
    )
    ev.verificar("Mensaje «Cerraste sesión.»", "Cerraste sesión." in texto, texto)
    ev.verificar(
        "El token anterior ya no sirve",
        estado == 401 or codigo == "UNAUTHENTICATED",
        f"{estado} {codigo}",
    )
    ev.verificar("Auth borra la sesión", despues == antes - 1, f"{antes} → {despues}")


def p09(ev):
    r = ev.comando(
        "run", "--rm", "vault-init", "python", "-m", "services.bootstrap", "verificar"
    )
    filas = [ln.split() for ln in r.stdout.splitlines()[1:] if ln.strip()]
    ev.verificar("El comando termina sin error", r.returncode == 0, r.returncode)
    ev.verificar("Ocho identidades verificadas", len(filas) == 8, len(filas))
    ev.verificar(
        "Todas: lectura propia 200, ajena 403, lookup-self 403, no renovable",
        all(f[3:8] == ["False", "200", "403", "403", "OK"] for f in filas),
        [" ".join(f) for f in filas],
    )
    ev.verificar("La salida no contiene tokens", "hvs." not in r.stdout, "sin valores")


def p10(ev):
    estado, api = ev.api(
        "POST",
        "/api/graphql",
        {
            "query": "{ catalogo(limite: 50) { productos { items { nombre precioFinal disponible } } combos { items { nombre precioFinal disponible } } } }"
        },
    )
    ev.ir("index.html")
    ev.page.locator(".card").first.wait_for()
    ev.captura("catalogo")
    tarjetas = ev.page.evaluate(
        "[...document.querySelectorAll('.card')].map(c => [c.querySelector('h3').textContent, c.querySelector('.precio').textContent, !c.querySelector('button').disabled])"
    )
    ev.preparar_red()
    items = (
        api["data"]["catalogo"]["productos"]["items"]
        + api["data"]["catalogo"]["combos"]["items"]
    )
    esperado = sorted((i["nombre"], i["precioFinal"], i["disponible"]) for i in items)
    observado = sorted(
        (n, int("".join(c for c in p if c.isdigit())), d) for n, p, d in tarjetas
    )
    ev.verificar("Consulta independiente G03 responde 200", estado == 200, estado)
    ev.verificar(
        "Pantalla y API muestran los mismos ítems, precios y disponibilidad",
        esperado == observado,
        {
            "api": len(esperado),
            "pantalla": len(observado),
            "diferencias": sorted(set(esperado) ^ set(observado)),
        },
    )
    ev.verificar(
        "El catálogo sale de /api/graphql",
        len(ev.solicitudes("POST", "/api/graphql")) >= 1,
        len(ev.solicitudes("POST", "/api/graphql")),
    )


def p11(ev):
    estado, pedido = ev.api(
        "POST",
        "/api/ordenes",
        {**PEDIDO_API, "items": [{"producto_id": ev.limite_id, "cantidad": 1}]},
        cuenta="cliente-b",
        clave=f"{ev.run_id}-reserva",
    )
    try:
        ev.ir("index.html")
        ev.page.locator(".card").first.wait_for()
        boton = (
            ev.page.locator(".card")
            .filter(has=ev.page.locator("h3", has_text="Producto límite"))
            .locator("button")
        )
        ev.page.locator("#snacks, [id*='snacks']").first.scroll_into_view_if_needed()
        ev.captura("snacks")
        texto, deshabilitado = boton.text_content(), boton.is_disabled()
        consulta = {
            "query": "{ catalogo(limite: 50) { productos { items { nombre stock } } } }"
        }
        _, anonimo = ev.api("POST", "/api/graphql", consulta)
        _, cliente = ev.api("POST", "/api/graphql", consulta, cuenta="cliente-a")

        def codigos(r):
            return sorted(
                {e.get("extensions", {}).get("code") for e in r.get("errors") or []}
            )

        def stocks(r):
            return {
                i["stock"]
                for i in ((r.get("data") or {}).get("catalogo") or {})
                .get("productos", {})
                .get("items", [])
            }

        ev.preparar_red()
        ev.verificar("Precondición: B reserva la única unidad", estado == 201, estado)
        ev.verificar(
            "«Producto límite» aparece agotado y sin poder agregar",
            texto.strip() == "Agotado" and deshabilitado,
            f"{texto} deshabilitado={deshabilitado}",
        )
        ev.verificar(
            "Sin sesión, stock responde UNAUTHENTICATED sin cantidades",
            codigos(anonimo) == ["UNAUTHENTICATED"] and stocks(anonimo) == {None},
            {"codigos": codigos(anonimo), "stocks": sorted(map(str, stocks(anonimo)))},
        )
        ev.verificar(
            "Con sesión de cliente, stock responde FORBIDDEN sin cantidades",
            codigos(cliente) == ["FORBIDDEN"] and stocks(cliente) == {None},
            {"codigos": codigos(cliente), "stocks": sorted(map(str, stocks(cliente)))},
        )
    finally:
        if estado == 201:
            ev.api(
                "POST",
                f"/api/ordenes/{pedido['id']}/cancelaciones",
                {"motivo": "Restauración de P11"},
                cuenta="cliente-b",
                clave=f"{ev.run_id}-rest",
            )


def p12(ev):
    try:
        ev.comando("stop", "inventory")
        ev.ir("index.html")
        texto = alerta(ev, "#catalogo-estado", "Código de seguimiento")
        tarjetas = ev.page.locator(".card").count()
        ev.captura("inventory-detenido")
    finally:
        ev.comando("start", "inventory")
        ev.saludables()
    ev.recargar()
    ev.page.locator(".card").first.wait_for()
    ev.captura("inventory-recuperado")
    ev.preparar_red()
    ev.verificar(
        "Mensaje de error con código de seguimiento",
        "No se pudo cargar el catálogo" in texto and "Código de seguimiento" in texto,
        texto,
    )
    ev.verificar("Sin catálogo local ni tarjetas falsas", tarjetas == 0, tarjetas)
    ev.verificar(
        "Al reanudar se muestra el catálogo",
        ev.page.locator(".card").count() > 0,
        ev.page.locator(".card").count(),
    )


def p13(ev):
    prod = producto(ev, PRODUCTO, "stock antes")
    comuna = next(c for c in ev.api("GET", "/api/comunas")[1] if c["id"] == 1)
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    completar_direccion(ev)
    ev.captura("checkout")
    pedido_id = crear_pedido(ev)
    ev.captura("pedido-creado")
    texto = pagar(ev, "aprobado")
    ev.captura("pago-aprobado")
    ev.ir(f"cuenta.html?pedido={pedido_id}")
    ev.page.locator("#detalle-contenido dl").wait_for()
    detalle = ev.texto("#detalle-contenido")
    ev.recargar()
    ev.page.locator("#detalle-contenido dl").wait_for()
    ev.abrir(ev.page.viewport_size, ev.viewport == "movil")
    ev.ingresar("cliente-a")
    ev.ir(f"cuenta.html?pedido={pedido_id}")
    ev.page.locator("#detalle-contenido dl").wait_for()
    ev.captura("detalle-sesion-nueva")
    detalle_nueva = ev.texto("#detalle-contenido")
    fila = estado_pedido(ev, pedido_id, "pedido en orders")
    despues = producto(ev, PRODUCTO, "stock después")
    pagos = pagos_de(ev, pedido_id, "pagos en payments")
    ev.preparar_red()
    ev.verificar("Mensaje de pago aprobado", "Pago aprobado" in texto, texto)
    ev.verificar(
        "Total = precio + envío de la comuna",
        fila["total"] == prod["precio"] + comuna["costo_envio"],
        f"{fila['total']} = {prod['precio']} + {comuna['costo_envio']}",
    )
    ev.verificar("Pedido pagado en orders", fila["estado"] == "pagado", fila["estado"])
    ev.verificar(
        "Una venta y un comprobante",
        fila["ventas"] == 1 and fila["comprobantes"] == 1,
        f"ventas={fila['ventas']} comprobantes={fila['comprobantes']}",
    )
    ev.verificar(
        "Stock físico baja en 1",
        despues["stock"] == prod["stock"] - 1,
        f"{prod['stock']} → {despues['stock']}",
    )
    ev.verificar("Un cobro aprobado", pagos == ["aprobado"], pagos)
    ev.verificar(
        "Detalle muestra pagado tras recargar y en sesión nueva",
        "pagado" in detalle and "pagado" in detalle_nueva,
        "pagado" in detalle_nueva,
    )


def p33(ev):
    """Carrito de prueba con un solo Bowl Frutas y despacho a Providencia."""
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    ev.page.locator("#comuna option[value='1']").wait_for(state="attached")
    selector = ev.page.locator("#comuna")
    nombres = selector.locator("option:not([disabled])").all_text_contents()
    ev.verificar(
        "H01 · Orden de comunas según el catálogo de prueba",
        nombres
        == [
            "La Florida",
            "Las Condes",
            "Maipú",
            "Ñuñoa",
            "Osorno",
            "Providencia",
            "Puente Alto",
            "Santiago",
            "Valparaíso",
            "Viña del Mar",
        ],
        nombres,
    )
    # Mostrar la lista nativa completa sin alterar el orden de sus opciones.
    selector.evaluate(
        "s => {s.size=s.length;s.style.height='auto';s.scrollIntoView({block:'center'})}"
    )
    ev.captura("comunas")
    selector.evaluate("s => {s.removeAttribute('size');s.style.height=''}")

    def resumen():
        return [ev.texto("#" + campo) for campo in ("subtotal", "despacho", "total")]

    ev.page.locator("#total").scroll_into_view_if_needed()
    ev.captura("sin-comuna")
    ev.verificar(
        "H02 · El total espera la tarifa",
        resumen() == ["$4.790", "Elige una comuna", "Por calcular"],
        resumen(),
    )
    completar_direccion(ev)
    ev.captura("con-comuna")
    ev.verificar(
        "Total con despacho a Providencia",
        resumen() == ["$4.790", "$1.990", "$6.780"],
        resumen(),
    )
    ev.page.locator('[data-accion="quitar"]').click()
    ev.captura("vacio")
    ev.verificar(
        "H03 · Sin cobro al vaciar el carrito",
        resumen() == ["$0", "$0", "$0"],
        resumen(),
    )
    ev.verificar(
        "Crear pedido deshabilitado",
        ev.page.locator("#btn-pagar").is_disabled(),
        ev.page.locator("#btn-pagar").is_disabled(),
    )
    ev.preparar_red()
    envios = ev.solicitudes("POST", "/api/ordenes")
    ev.verificar("No se envían pedidos", not envios, len(envios))


def p14(ev):
    a_estado, a_pedido = ev.api(
        "POST",
        "/api/ordenes",
        {**PEDIDO_API, "items": [{"producto_id": ev.limite_id, "cantidad": 1}]},
        cuenta="cliente-a",
        clave=f"{ev.run_id}-a",
    )
    try:

        def contar_filas(etapa):
            return uno(
                ev.persistencia(
                    etapa,
                    "orders",
                    "SELECT COUNT(*) AS n FROM ordenes WHERE cliente_id=?",
                    [ev.cuentas["cliente-b"]["cliente_id"]],
                )
            )

        inicial = contar_filas("Todas las filas de B antes")
        antes = pedidos_de(ev, "cliente-b", "pedidos de B antes")
        ev.ingresar("cliente-b")
        ev.page.evaluate(
            "id => localStorage.setItem('fitexpress-carrito', JSON.stringify([{tipo: 'producto', id, nombre: 'Producto límite', descripcion: '', precio: 1990, cantidad: 1}]))",
            ev.limite_id,
        )
        ev.ir("carrito.html")
        completar_direccion(ev)
        ev.page.click("#btn-pagar")
        texto = alerta(ev, "#checkout-alert", "stock")
        ev.captura("sin-stock")
        despues = pedidos_de(ev, "cliente-b", "pedidos de B después")
        final = contar_filas("Todas las filas de B después")
        ev.verificar(
            "H04 · Sin nuevas filas, incluidas incompletas",
            final == inicial,
            f"{inicial} → {final}",
        )
        reservas = ev.persistencia(
            "reservas activas del producto límite",
            "inventory",
            "SELECT COUNT(*) AS n FROM reservas r JOIN detalles_reserva d ON d.reserva_id=r.id WHERE d.producto_id=? AND r.estado='activa'",
            [ev.limite_id],
        )
        red = ev.preparar_red()
        respuesta = next((f for f in red if f["ruta"] == "/api/ordenes"), {})
        ev.verificar(
            "Precondición: A reserva la única unidad", a_estado == 201, a_estado
        )
        ev.verificar(
            "B recibe 409 INSUFFICIENT_STOCK",
            respuesta.get("estado") == 409
            and (respuesta.get("respuesta") or {}).get("codigo")
            == "INSUFFICIENT_STOCK",
            {k: respuesta.get(k) for k in ("estado", "respuesta")},
        )
        ev.verificar("Mensaje comprensible", "No hay stock suficiente" in texto, texto)
        ev.verificar(
            "Sin pedido nuevo para B", despues == antes, f"{antes} → {despues}"
        )
        ev.verificar(
            "Una sola reserva activa del producto", uno(reservas) == 1, uno(reservas)
        )
        _, mis = ev.api(
            "POST",
            "/api/graphql",
            {"query": "{ misPedidos(limite: 50) { items { id } } }"},
            cuenta="cliente-b",
        )
        visibles = len(
            ((mis.get("data") or {}).get("misPedidos") or {}).get("items", [])
        )
        ev.verificar(
            "Mis pedidos de B no muestra un pedido nuevo",
            visibles == despues,
            f"G01={visibles} completos={despues}",
        )
    finally:
        if a_estado == 201:
            ev.api(
                "POST",
                f"/api/ordenes/{a_pedido['id']}/cancelaciones",
                {"motivo": "Restauración de P14"},
                cuenta="cliente-a",
                clave=f"{ev.run_id}-rest",
            )


def p15(ev):
    prod = producto(ev, PRODUCTO, "stock antes")
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    completar_direccion(ev)
    pedido_id = crear_pedido(ev)
    rechazo = pagar(ev, "rechazado")
    ev.captura("pago-rechazado")
    tras_rechazo = estado_pedido(ev, pedido_id, "pedido tras el rechazo")
    stock_rechazo = producto(ev, PRODUCTO, "stock tras el rechazo")
    aprobado = pagar(ev, "aprobado")
    ev.captura("pago-aprobado")
    final = estado_pedido(ev, pedido_id, "pedido tras el reintento")
    pagos = pagos_de(ev, pedido_id, "pagos del pedido")
    ev.preparar_red()
    ev.verificar("Aviso de rechazo con reintento", "rechazado" in rechazo, rechazo)
    ev.verificar(
        "Tras el rechazo: pendiente, sin venta y stock igual",
        tras_rechazo["estado"] == "pendiente"
        and tras_rechazo["ventas"] == 0
        and stock_rechazo["stock"] == prod["stock"],
        f"{tras_rechazo['estado']} ventas={tras_rechazo['ventas']} stock={stock_rechazo['stock']}",
    )
    ev.verificar(
        "Tras reintentar: pagado con una venta",
        final["estado"] == "pagado" and final["ventas"] == 1,
        f"{final['estado']} ventas={final['ventas']}",
    )
    ev.verificar(
        "Un rechazo y un solo cobro aprobado", pagos == ["rechazado", "aprobado"], pagos
    )
    ev.verificar(
        "Mensaje final de pago aprobado", "Pago aprobado" in aprobado, aprobado
    )


def p16(ev):
    antes = pedidos_de(ev, "cliente-a", "pedidos de A antes")
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    completar_direccion(ev)
    ev.page.evaluate(
        "() => { const b = document.getElementById('btn-pagar'); b.click(); b.click(); }"
    )
    alerta(ev, "#checkout-alert", "Pedido N°")
    ev.captura("doble-clic")
    tras_ui = pedidos_de(ev, "cliente-a", "pedidos de A tras doble clic")
    clave = f"{ev.run_id}-idem"
    e1, r1 = ev.api("POST", "/api/ordenes", PEDIDO_API, cuenta="cliente-a", clave=clave)
    e2, r2 = ev.api("POST", "/api/ordenes", PEDIDO_API, cuenta="cliente-a", clave=clave)
    e3, r3 = ev.api(
        "POST",
        "/api/ordenes",
        {**PEDIDO_API, "items": [{"producto_id": 2, "cantidad": 2}]},
        cuenta="cliente-a",
        clave=clave,
    )
    final = pedidos_de(ev, "cliente-a", "pedidos de A al final")
    ev.preparar_red()
    ev.verificar(
        "Doble clic crea un solo pedido", tras_ui == antes + 1, f"{antes} → {tras_ui}"
    )
    ev.verificar(
        "Una sola solicitud POST /api/ordenes desde la interfaz",
        len(ev.solicitudes("POST", "/api/ordenes")) == 1,
        len(ev.solicitudes("POST", "/api/ordenes")),
    )
    ev.verificar(
        "Reenvío con la misma clave devuelve el mismo pedido",
        e1 == 201 and e2 == 201 and r1.get("id") == r2.get("id"),
        f"{e1}/{r1.get('id')} {e2}/{r2.get('id')}",
    )
    ev.verificar(
        "Misma clave con otro contenido responde 409 IDEMPOTENCY_CONFLICT",
        e3 == 409 and r3.get("codigo") == "IDEMPOTENCY_CONFLICT",
        f"{e3} {r3.get('codigo')}",
    )
    ev.verificar(
        "Por API se suma un solo pedido", final == tras_ui + 1, f"{tras_ui} → {final}"
    )


def p17(ev):
    antes = pedidos_de(ev, "cliente-a", "pedidos de A antes")
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    ev.page.click("#btn-pagar")
    texto = alerta(ev, "#checkout-alert", "Completa")
    invalidos = ev.page.evaluate(
        "[...document.querySelectorAll('#checkout-form :invalid')].map(e => e.id)"
    )
    ev.captura("validacion")
    estado, r = ev.api(
        "POST",
        "/api/ordenes",
        {**PEDIDO_API, "items": [{"producto_id": 2, "cantidad": 0}]},
        cuenta="cliente-a",
        clave=f"{ev.run_id}-cero",
    )
    despues = pedidos_de(ev, "cliente-a", "pedidos de A después")
    ev.preparar_red()
    ev.verificar(
        "La interfaz pide completar la dirección", "Completa la calle" in texto, texto
    )
    ev.verificar(
        "Campos marcados", set(invalidos) >= {"calle", "numero", "comuna"}, invalidos
    )
    ev.verificar(
        "La interfaz no envía el pedido",
        not ev.solicitudes("POST", "/api/ordenes"),
        len(ev.solicitudes("POST", "/api/ordenes")),
    )
    ev.verificar(
        "Cantidad 0 por API responde 422",
        estado == 422 and r.get("codigo") == "VALIDATION_ERROR",
        f"{estado} {r.get('codigo')}",
    )
    ev.verificar("No hay pedido nuevo", despues == antes, f"{antes} → {despues}")


def p18(ev):
    antes = pedidos_de(ev, "cliente-a", "pedidos de A antes")
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    completar_direccion(ev)
    try:
        ev.comando("stop", "orders")
        ev.page.click("#btn-pagar")
        error = alerta(ev, "#checkout-alert", "Código de seguimiento")
        ev.captura("orders-detenido")
    finally:
        ev.comando("start", "orders")
        ev.saludables()
    ev.page.click("#btn-pagar")
    alerta(ev, "#checkout-alert", "Pedido N°")
    ev.captura("pedido-tras-recuperar")
    despues = pedidos_de(ev, "cliente-a", "pedidos de A después")
    ev.preparar_red()
    envios = ev.solicitudes("POST", "/api/ordenes")
    claves = {f["idempotency_key"] for f in envios}
    ev.verificar(
        "Primer intento: error con código, sin éxito",
        "Código de seguimiento" in error and "creado" not in error,
        error,
    )
    ev.verificar(
        "Ambos intentos usan la misma Idempotency-Key",
        len(envios) == 2 and len(claves) == 1,
        [f["estado"] for f in envios],
    )
    ev.verificar("Se crea un solo pedido", despues == antes + 1, f"{antes} → {despues}")


def p19(ev):
    ev.ingresar("cliente-a")
    ev.page.locator("#mis-ordenes tr[data-pedido]").first.wait_for()
    ev.captura("mis-pedidos")
    pantalla = ev.page.evaluate(
        "[...document.querySelectorAll('#mis-ordenes tr[data-pedido]')].map(r => [r.dataset.pedido, r.cells[2].textContent, r.cells[3].textContent])"
    )
    estado, api = ev.api(
        "POST",
        "/api/graphql",
        {"query": "{ misPedidos(limite: 50) { items { id estado pago { estado } } } }"},
        cuenta="cliente-a",
    )
    base = ev.persistencia(
        "pedidos de A en orders",
        "orders",
        "SELECT id, estado FROM ordenes WHERE cliente_id=? AND checkout_completo=1 ORDER BY id DESC",
        [ev.cuentas["cliente-a"]["cliente_id"]],
    )
    pagado = next((f["id"] for f in base if f["estado"] == "pagado"), None)
    if pagado is None:
        raise Bloqueada("Cliente A no tiene pedidos pagados en esta serie")
    ev.ir(f"cuenta.html?pedido={pagado}")
    ev.page.locator("#detalle-contenido dl").wait_for()
    ev.captura("detalle")
    detalle = ev.texto("#detalle-contenido")
    ev.preparar_red()
    items = api["data"]["misPedidos"]["items"] if estado == 200 else []
    nombres = {
        "aprobado": "Aprobado",
        "rechazado": "Rechazado",
        "pendiente": "Pendiente",
    }
    desde_api = sorted(
        (
            i["id"],
            i["estado"],
            nombres[i["pago"]["estado"]] if i["pago"] else "Sin pago",
        )
        for i in items
    )
    ev.verificar(
        "La lista coincide con G01 en otra sesión",
        sorted(map(tuple, pantalla)) == desde_api,
        {"pantalla": pantalla, "api": desde_api},
    )
    ev.verificar(
        "La lista coincide con orders",
        sorted((str(f["id"]), f["estado"]) for f in base)
        == sorted((p[0], p[1]) for p in pantalla),
        len(base),
    )
    ev.verificar(
        "El detalle muestra pago, comprobante y líneas",
        "Aprobado" in detalle and "FE-" in detalle and PRODUCTO in detalle,
        detalle[:200],
    )


def p20(ev):
    base = ev.persistencia(
        "pedido de A",
        "orders",
        "SELECT id FROM ordenes WHERE cliente_id=? ORDER BY id LIMIT 1",
        [ev.cuentas["cliente-a"]["cliente_id"]],
    )
    if not base:
        raise Bloqueada("Cliente A no tiene pedidos en esta serie")
    pedido_id = base[0]["id"]
    ev.ingresar("cliente-b")
    ev.ir(f"cuenta.html?pedido={pedido_id}")
    texto = alerta(ev, "#detalle-alert", "no encontrado")
    contenido = ev.texto("#detalle-contenido")
    ev.captura("pedido-ajeno")
    _estado, r = ev.api(
        "POST",
        "/api/graphql",
        {
            "query": "query($id: ID!) { pedido(id: $id) { id total direccion { calle } } }",
            "variables": {"id": str(pedido_id)},
        },
        cuenta="cliente-b",
    )
    ev.preparar_red()
    codigo = (r.get("errors") or [{}])[0].get("extensions", {}).get("code")
    ev.verificar(
        "La interfaz muestra «Pedido no encontrado» sin datos",
        "Pedido no encontrado" in texto and contenido == "",
        f"{texto} | contenido={contenido!r}",
    )
    ev.verificar(
        "La API responde NOT_FOUND y pedido null",
        codigo == "NOT_FOUND" and r.get("data", {}).get("pedido") is None,
        f"{codigo} {r.get('data')}",
    )


def p21(ev):
    ev.ingresar("cliente-a")
    try:
        ev.comando("stop", "payments")
        ev.recargar()
        aviso = alerta(ev, "#pedidos-alert", "no está disponible")
        pagos = ev.page.evaluate(
            "[...document.querySelectorAll('#mis-ordenes tr[data-pedido]')].map(r => r.cells[3].textContent)"
        )
        ev.captura("payments-detenido")
        ev.preparar_red()
    finally:
        ev.comando("start", "payments")
        ev.saludables()
    ev.recargar()
    ev.page.locator("#mis-ordenes tr[data-pedido]").first.wait_for()
    ev.captura("payments-recuperado")
    recuperado = ev.page.evaluate(
        "[...document.querySelectorAll('#mis-ordenes tr[data-pedido]')].map(r => r.cells[3].textContent)"
    )
    red = ev.preparar_red()
    parciales = [
        f
        for f in red
        if f["ruta"] == "/api/graphql"
        and isinstance(f["respuesta"], dict)
        and f["respuesta"].get("errors")
        and f["respuesta"].get("data")
    ]
    ev.verificar(
        "Aviso de estado de pago no disponible con código",
        "Código de seguimiento" in aviso,
        aviso,
    )
    ev.verificar(
        "Los pedidos se muestran y el pago figura «No disponible»",
        pagos and all(p == "No disponible" for p in pagos),
        pagos,
    )
    ev.verificar("La respuesta trae data y errors", bool(parciales), len(parciales))
    ev.verificar(
        "Al reanudar vuelve el estado de pago",
        "No disponible" not in recuperado and not ev.texto("#pedidos-alert"),
        recuperado,
    )


def p22(ev):
    alias = " ".join(
        f"a{i}: catalogo(limite: 50) {{ productos {{ items {{ id nombre descripcion precio precioFinal disponible }} }} }}"
        for i in range(8)
    )
    resultados = {}
    for nombre, consulta in (
        (
            "profundidad 7",
            "{ __schema { types { fields { type { ofType { ofType { name } } } } } } }",
        ),
        ("costo mayor a 2000", "{ " + alias + " }"),
    ):
        estado, r = ev.api(
            "POST", "/api/graphql", {"query": consulta}, cuenta="cliente-a"
        )
        resultados[nombre] = (
            estado,
            [e.get("extensions", {}).get("code") for e in r.get("errors") or []],
            r.get("data"),
        )
    for nombre, (estado, codigos, data) in resultados.items():
        ev.verificar(
            f"Consulta de {nombre} rechazada con QUERY_LIMIT y sin datos",
            codigos == ["QUERY_LIMIT"] and not data,
            f"{estado} {codigos}",
        )


def p25(ev):
    base = producto(ev, "Bowl Pollo Teriyaki", "stock antes")
    e1, pendiente = ev.api(
        "POST",
        "/api/ordenes",
        PEDIDO_API,
        cuenta="cliente-a",
        clave=f"{ev.run_id}-pendiente",
    )
    e2, pagado = ev.api(
        "POST",
        "/api/ordenes",
        PEDIDO_API,
        cuenta="cliente-a",
        clave=f"{ev.run_id}-pagado",
    )
    e3, pago = ev.api(
        "POST",
        "/api/pagos",
        {"orden_id": pagado["id"]},
        cuenta="cliente-a",
        clave=f"{ev.run_id}-pago",
    )
    e4, _ = ev.api("POST", pago["checkout_url"] + "/resultado", {"estado": "aprobado"})
    if (e1, e2, e3, e4) != (201, 201, 201, 200):
        raise Bloqueada(f"Precondición incompleta: {(e1, e2, e3, e4)}")
    consumido = producto(ev, "Bowl Pollo Teriyaki", "stock tras el pago")
    ev.ingresar("cliente-a")
    mensajes = {}
    for pedido_id, motivo in (
        (pendiente["id"], "Ya no lo necesito"),
        (pagado["id"], "No podré recibirlo"),
    ):
        fila = ev.page.locator(f"#mis-ordenes tr[data-pedido='{pedido_id}']")
        fila.locator("input").fill(motivo)
        fila.get_by_role("button", name="Anular").click()
        mensajes[pedido_id] = alerta(
            ev, "#cuenta-alert", f"Pedido N° {pedido_id} anulado"
        )
        ev.page.locator(f"#mis-ordenes tr[data-pedido='{pedido_id}'] td").nth(2).filter(
            has_text="cancelado"
        ).wait_for()
        ev.captura(f"anulado-{pedido_id}")
    ordenes = {
        f["id"]: f
        for f in ev.persistencia(
            "pedidos anulados",
            "orders",
            "SELECT id, estado, reserva_id FROM ordenes WHERE id IN (?, ?)",
            [pendiente["id"], pagado["id"]],
        )
    }
    reservas = {
        f["id"]: f["estado"]
        for f in ev.persistencia(
            "reservas de los pedidos",
            "inventory",
            "SELECT id, estado FROM reservas WHERE id IN (?, ?)",
            [
                ordenes[pendiente["id"]]["reserva_id"],
                ordenes[pagado["id"]]["reserva_id"],
            ],
        )
    }
    final = producto(ev, "Bowl Pollo Teriyaki", "stock final")
    reembolsos = ev.persistencia(
        "reembolsos del pedido pagado",
        "payments",
        "SELECT r.estado, r.causa, r.monto_devuelto FROM reembolsos r JOIN pagos p ON p.id=r.pago_id WHERE p.pedido_id=?",
        [pagado["id"]],
    )
    ev.preparar_red()
    ev.verificar(
        "Ambos pedidos quedan cancelados",
        all(o["estado"] == "cancelado" for o in ordenes.values()),
        {k: v["estado"] for k, v in ordenes.items()},
    )
    ev.verificar(
        "La interfaz confirma cada anulación",
        len(mensajes) == 2,
        list(mensajes.values()),
    )
    ev.verificar(
        "Pendiente: reserva liberada",
        reservas.get(ordenes[pendiente["id"]]["reserva_id"]) == "liberada",
        reservas,
    )
    ev.verificar(
        "Pagado: stock consumido y luego restituido",
        consumido["stock"] == base["stock"] - 1 and final["stock"] == base["stock"],
        f"{base['stock']} → {consumido['stock']} → {final['stock']}",
    )
    ev.verificar(
        "Pagado: una devolución por cancelación, por el total",
        len(reembolsos) == 1
        and reembolsos[0]["causa"] == "cancelacion_pagada"
        and reembolsos[0]["monto_devuelto"] == pago["monto"],
        reembolsos,
    )


def a_entero(texto):
    digitos = "".join(c for c in texto if c.isdigit())
    if not digitos:
        return None
    return -int(digitos) if "-" in texto else int(digitos)


def cambiar_cuenta(ev, cuenta):
    ev.page.evaluate("sessionStorage.clear()")
    ev.ingresar(cuenta)


def pedido_pagado(ev, etiqueta):
    e1, pedido = ev.api(
        "POST",
        "/api/ordenes",
        PEDIDO_API,
        cuenta="cliente-a",
        clave=f"{ev.run_id}-{etiqueta}",
    )
    e2, pago = (0, {})
    e3 = 0
    if e1 == 201:
        e2, pago = ev.api(
            "POST",
            "/api/pagos",
            {"orden_id": pedido["id"]},
            cuenta="cliente-a",
            clave=f"{ev.run_id}-{etiqueta}-pago",
        )
    if e2 == 201:
        e3, _ = ev.api(
            "POST", pago["checkout_url"] + "/resultado", {"estado": "aprobado"}
        )
    if (e1, e2, e3) != (201, 201, 200):
        raise Bloqueada(f"Precondición incompleta: {(e1, e2, e3)}")
    return pedido, pago


def p24(ev):
    pedido, _ = pedido_pagado(ev, "despacho")
    pid = pedido["id"]
    ev.ingresar("despacho")
    fila = ev.page.locator(f"#despacho-cola tr[data-pedido='{pid}']")
    fila.wait_for()
    ev.captura("cola")
    fila.get_by_role("button", name="Ver").click()
    ev.page.locator("#oi-numero").filter(has_text=str(pid)).wait_for()
    mensajes = []
    for esperado in ("preparando", "enviado", "entregado"):
        ev.page.click("#btn-preparando")
        mensajes.append(alerta(ev, "#panel-alert", f"quedó {esperado}"))
        ev.page.locator("#oi-estado").filter(has_text=esperado).wait_for()
        ev.captura(esperado)
    orden = estado_pedido(ev, pid, "pedido tras la entrega")
    eventos = ev.persistencia(
        "transiciones del pedido",
        "orders",
        "SELECT estado_anterior, estado FROM eventos_pedido WHERE orden_id=? AND tipo='transicion' ORDER BY id",
        [pid],
    )
    _, g02 = ev.api(
        "POST",
        "/api/graphql",
        {
            "query": "query($id: ID!) { pedido(id: $id) { estado historial { items { estado } } } }",
            "variables": {"id": str(pid)},
        },
        cuenta="cliente-a",
    )
    _, cola = ev.api(
        "POST",
        "/api/graphql",
        {"query": "{ pedidos(limite: 50) { items { id estado total } } }"},
        cuenta="despacho",
    )
    ev.preparar_red()
    historial = [
        e["estado"]
        for e in (
            (((g02.get("data") or {}).get("pedido") or {}).get("historial") or {}).get(
                "items"
            )
            or []
        )
    ]
    items = (((cola.get("data") or {}).get("pedidos") or {}).get("items")) or []
    codigos = {
        (e.get("extensions") or {}).get("code") for e in cola.get("errors") or []
    }
    ev.verificar(
        "La interfaz confirma cada transición",
        len(mensajes) == 3,
        mensajes,
    )
    ev.verificar(
        "Pedido entregado en orders", orden["estado"] == "entregado", orden["estado"]
    )
    ev.verificar(
        "Tres transiciones registradas en orden",
        [(e["estado_anterior"], e["estado"]) for e in eventos]
        == [
            ("pagado", "preparando"),
            ("preparando", "enviado"),
            ("enviado", "entregado"),
        ],
        eventos,
    )
    ev.verificar(
        "El cliente ve cada estado en el historial (G02)",
        {"preparando", "enviado", "entregado"} <= set(historial),
        historial,
    )
    ev.verificar(
        "La cola de despacho solo trae pedidos pagados u operativos y sin importes",
        bool(items)
        and all(
            i["estado"] in {"pagado", "preparando", "enviado", "entregado"}
            for i in items
        )
        and all(i["total"] is None for i in items)
        and "FORBIDDEN" in codigos,
        {
            "estados": sorted({i["estado"] for i in items}),
            "errores": sorted(c for c in codigos if c),
        },
    )


def p26(ev):
    pedido, pago = pedido_pagado(ev, "caja")
    pid = pedido["id"]
    consulta = (
        "SELECT v.id AS venta_id, c.numero, c.estado_envio, c.intentos_envio, c.mensaje_id "
        "FROM ventas v JOIN comprobantes c ON c.venta_id=v.id WHERE v.orden_id=?"
    )
    antes = ev.persistencia("comprobante antes", "orders", consulta, [pid])
    ev.ingresar("cajero")
    fila = ev.page.locator(f"#caja-pendientes tr[data-pedido='{pid}']")
    fila.wait_for()
    celdas = [c.strip() for c in fila.locator("td").all_text_contents()]
    ev.captura("caja")
    fila.get_by_role("button", name="Reenviar comprobante").click()
    texto = alerta(ev, "#panel-alert", "reenviado")
    ev.captura("reenviado")
    fin = time.monotonic() + 30
    despues = []
    while time.monotonic() < fin:
        despues = consultar_base("orders", consulta, [pid])
        if despues and despues[0]["estado_envio"] != "pendiente":
            break
        time.sleep(1)
    despues = ev.persistencia("comprobante después", "orders", consulta, [pid])
    correo = ev.persistencia(
        "correo del reenvío",
        "orders",
        "SELECT id, destino_real, asunto, estado, proveedor_id FROM correos WHERE id=?",
        [despues[0]["mensaje_id"] if despues else ""],
    )
    ev.preparar_red()
    ev.verificar(
        "El cajero ve el pedido de su caja pagado y con el cobro aprobado",
        len(celdas) >= 5
        and celdas[1] == "pagado"
        and celdas[4] == "aprobado"
        and a_entero(celdas[3]) == pago["monto"],
        celdas[:5],
    )
    ev.verificar(
        "La interfaz confirma el reenvío con el número de comprobante",
        bool(antes) and antes[0]["numero"] in texto and "correo" in texto,
        texto,
    )
    ev.verificar(
        "El reenvío sale por Resend y suma un intento",
        bool(antes and despues and correo)
        and despues[0]["estado_envio"] == "enviado"
        and despues[0]["intentos_envio"] == antes[0]["intentos_envio"] + 1
        and correo[0]["estado"] == "enviado"
        and bool(correo[0]["proveedor_id"]),
        {"antes": antes, "despues": despues, "correo": correo},
    )


def p27(ev):
    nombre = "Agua Mineral"
    antes = producto(ev, nombre, "producto antes")
    precio = antes["precio"] + 150
    temporal = f"temporal-{ev.run_id.lower()}@fitexpress.test"
    ev.ingresar("administrador")
    ev.page.click("#tab-productos")
    fila = ev.page.locator("#admin-productos tr").filter(
        has=ev.page.locator("td", has_text=nombre)
    )
    fila.get_by_role("button", name="Editar").click()
    ev.page.fill("#pr-precio", str(precio))
    ev.page.click("#producto-form [type=submit]")
    alerta(ev, "#panel-alert", "Producto actualizado")
    ev.captura("producto")
    despues = producto(ev, nombre, "producto después")
    _, catalogo = ev.api(
        "POST",
        "/api/graphql",
        {
            "query": '{ catalogo(filtros: { productos: { busqueda: "Agua Mineral" } }) { productos { items { nombre precio precioFinal } } } }'
        },
    )
    ev.page.click("#tab-usuarios")
    ev.page.fill("#au-identificador", temporal)
    ev.page.select_option("#au-rol", "cajero")
    ev.page.fill("#au-password", ev.password)
    ev.page.click("#admin-usuario-form [type=submit]")
    alerta(ev, "#panel-alert", "Usuario creado")
    fila_u = ev.page.locator("#admin-usuarios tr").filter(has_text=temporal)
    fila_u.wait_for()
    _, sesion = ev.api(
        "POST", "/api/login", {"username": temporal, "password": ev.password}
    )
    token = sesion.get("access_token") if isinstance(sesion, dict) else None
    perfil = {"query": "{ perfil { rol } }"}
    _, rol_antes = ev.api("POST", "/api/graphql", perfil, token=token)
    fila_u.get_by_role("button", name="Editar").click()
    ev.page.select_option("#au-rol", "despacho")
    ev.page.click("#admin-usuario-form [type=submit]")
    alerta(ev, "#panel-alert", "Usuario actualizado")
    ev.page.locator("#admin-usuarios tr").filter(has_text=temporal).filter(
        has_text="despacho"
    ).wait_for()
    ev.captura("usuario")
    e_vieja, vieja = ev.api("POST", "/api/graphql", perfil, token=token)
    _, sesion2 = ev.api(
        "POST", "/api/login", {"username": temporal, "password": ev.password}
    )
    _, rol_nuevo = ev.api(
        "POST", "/api/graphql", perfil, token=(sesion2 or {}).get("access_token")
    )
    fila_db = ev.persistencia(
        "funcionario temporal",
        "clients",
        "SELECT identificador, rol, activo FROM usuarios WHERE identificador=?",
        [temporal],
    )
    ev.preparar_red()
    items = (
        ((catalogo.get("data") or {}).get("catalogo") or {}).get("productos") or {}
    ).get("items") or []
    publico = next((i for i in items if i["nombre"] == nombre), {})
    codigos_vieja = (
        {
            (e.get("extensions") or {}).get("code")
            for e in (vieja or {}).get("errors") or []
        }
        if isinstance(vieja, dict)
        else set()
    )
    ev.verificar(
        "El precio cambia en inventory",
        despues["precio"] == precio,
        f"{antes['precio']} → {despues['precio']}",
    )
    ev.verificar(
        "El catálogo público muestra el precio nuevo",
        publico.get("precio") == precio and publico.get("precioFinal") == precio,
        publico,
    )
    ev.verificar(
        "El funcionario creado ingresa como cajero",
        ((rol_antes.get("data") or {}).get("perfil") or {}).get("rol") == "cajero",
        rol_antes,
    )
    ev.verificar(
        "Cambiar el rol invalida la sesión anterior",
        e_vieja == 401 or "UNAUTHENTICATED" in codigos_vieja,
        {"estado": e_vieja, "codigos": sorted(c for c in codigos_vieja if c)},
    )
    ev.verificar(
        "Una sesión nueva tiene el rol nuevo",
        ((rol_nuevo.get("data") or {}).get("perfil") or {}).get("rol") == "despacho"
        and bool(fila_db)
        and fila_db[0]["rol"] == "despacho",
        {"perfil": rol_nuevo, "clients": fila_db},
    )


def totales_reporte(ev):
    return {
        campo: ev.texto(f"#reporte-{campo}")
        for campo in ("cantidad", "cobrado", "devuelto", "total")
    }


def p28(ev):
    ev.ingresar("dueno")
    ev.page.click("#tab-reporte")
    ev.page.wait_for_function(
        "document.getElementById('reporte-cantidad').textContent.trim() !== '—'"
    )
    pantalla = totales_reporte(ev)
    ev.captura("reporte")
    desde = ev.page.input_value("#rep-desde")
    hasta = ev.page.input_value("#rep-hasta")
    _, api = ev.api(
        "POST",
        "/api/graphql",
        {
            "query": "query($d: String!, $h: String!) { reporteVentas(desde: $d, hasta: $h) { cantidadVentas totalCobrado totalDevuelto netoCobrado } }",
            "variables": {"d": desde, "h": hasta},
        },
        cuenta="administrador",
    )
    ventas = uno(
        ev.persistencia(
            "ventas registradas", "orders", "SELECT COUNT(*) AS n FROM ventas"
        )
    )
    cobrado = uno(
        ev.persistencia(
            "cobros aprobados",
            "payments",
            "SELECT COALESCE(SUM(monto), 0) AS n FROM pagos WHERE estado='aprobado'",
        )
    )
    devuelto = uno(
        ev.persistencia(
            "devoluciones completadas",
            "payments",
            "SELECT COALESCE(SUM(monto_devuelto), 0) AS n FROM reembolsos WHERE estado='completado'",
        )
    )
    try:
        ev.comando("stop", "payments")
        ev.page.click("#reporte-form [type=submit]")
        aviso = alerta(ev, "#panel-alert", "no está disponible")
        caido = totales_reporte(ev)
        ev.captura("payments-detenido")
        ev.preparar_red()
    finally:
        ev.comando("start", "payments")
        ev.saludables()
    ev.page.click("#reporte-form [type=submit]")
    ev.page.wait_for_function(
        "document.getElementById('reporte-cobrado').textContent.trim().startsWith('$')"
    )
    recuperado = totales_reporte(ev)
    ev.captura("payments-recuperado")
    ev.preparar_red()
    r = (api.get("data") or {}).get("reporteVentas") or {}
    numeros = {k: a_entero(v) for k, v in pantalla.items()}
    ev.verificar(
        "Cantidad de ventas igual a orders y a G06",
        numeros["cantidad"] == ventas == r.get("cantidadVentas"),
        {
            "pantalla": pantalla["cantidad"],
            "orders": ventas,
            "g06": r.get("cantidadVentas"),
        },
    )
    ev.verificar(
        "Cobrado, devuelto y neto iguales a payments y a G06",
        numeros["cobrado"] == cobrado == a_entero(str(r.get("totalCobrado")))
        and numeros["devuelto"] == devuelto == a_entero(str(r.get("totalDevuelto")))
        and numeros["total"]
        == cobrado - devuelto
        == a_entero(str(r.get("netoCobrado"))),
        {
            "pantalla": pantalla,
            "payments": {"cobrado": cobrado, "devuelto": devuelto},
            "g06": r,
        },
    )
    ev.verificar(
        "Con payments detenido los totales aparecen «No disponible», no cero",
        all(caido[c] == "No disponible" for c in ("cobrado", "devuelto", "total"))
        and a_entero(caido["cantidad"]) == ventas,
        caido,
    )
    ev.verificar(
        "Aviso con código de seguimiento", "Código de seguimiento" in aviso, aviso
    )
    ev.verificar(
        "Al reanudar vuelven los totales",
        all(
            a_entero(recuperado[c]) is not None
            for c in ("cobrado", "devuelto", "total")
        ),
        recuperado,
    )


def p29(ev):
    pedido, pago = pedido_pagado(ev, "devolucion")
    pid = pedido["id"]
    for accion in ("preparacion", "envios", "entregas"):
        e, _ = ev.api(
            "POST",
            f"/api/ordenes/{pid}/{accion}",
            {},
            cuenta="despacho",
            clave=f"{ev.run_id}-{accion}",
        )
        if e != 200:
            raise Bloqueada(f"Precondición incompleta: {accion} respondió {e}")
    motivo = f"El pedido llegó en mal estado ({ev.run_id})"
    ev.ingresar("cliente-a")
    fila = ev.page.locator(f"#mis-ordenes tr[data-pedido='{pid}']")
    fila.locator("input").fill(motivo)
    fila.get_by_role("button", name="Solicitar devolución").click()
    enviada = alerta(ev, "#cuenta-alert", f"pedido N° {pid} enviada")
    fila_s = ev.page.locator("#mis-solicitudes tr[data-solicitud]").filter(
        has_text=motivo
    )
    fila_s.wait_for()
    sid = fila_s.get_attribute("data-solicitud")
    ev.captura("solicitud")
    cambiar_cuenta(ev, "administrador")
    ev.page.click("#tab-devoluciones")
    fila_a = ev.page.locator(f"#admin-solicitudes tr[data-solicitud='{sid}']")
    fila_a.locator("input").fill("Se verificó el daño en la entrega")
    fila_a.get_by_role("button", name="Aprobar").click()
    aprobada = alerta(ev, "#panel-alert", f"Solicitud {sid} aprobada")
    ev.page.locator(f"#admin-solicitudes tr[data-solicitud='{sid}']").filter(
        has_text="aprobada"
    ).wait_for()
    ev.captura("aprobada")
    e_repetida, _ = ev.api(
        "POST",
        f"/api/solicitudes-reembolso/{sid}/decisiones",
        {"decision": "aprobar", "motivo": "Segundo intento"},
        cuenta="administrador",
        clave=f"{ev.run_id}-repetida",
    )
    cambiar_cuenta(ev, "cliente-a")
    ev.page.locator(f"#mis-solicitudes tr[data-solicitud='{sid}']").filter(
        has_text="completado"
    ).wait_for()
    ev.captura("cliente-ve-devolucion")
    solicitud = ev.persistencia(
        "solicitud",
        "payments",
        "SELECT estado, motivo, motivo_decision FROM solicitudes_reembolso WHERE id=?",
        [int(sid)],
    )
    reembolsos = ev.persistencia(
        "reembolsos del pago",
        "payments",
        "SELECT causa, estado, monto_devuelto, solicitud_id FROM reembolsos WHERE pago_id=?",
        [pago["id"]],
    )
    ev.preparar_red()
    ev.verificar(
        "La interfaz confirma la solicitud y la aprobación",
        bool(enviada) and bool(aprobada),
        [enviada, aprobada],
    )
    ev.verificar(
        "La solicitud queda aprobada con el motivo del cliente",
        bool(solicitud)
        and solicitud[0]["estado"] == "aprobada"
        and solicitud[0]["motivo"] == motivo,
        solicitud,
    )
    ev.verificar(
        "Una sola devolución excepcional completada por el total",
        len(reembolsos) == 1
        and reembolsos[0]["causa"] == "excepcional"
        and reembolsos[0]["estado"] == "completado"
        and reembolsos[0]["monto_devuelto"] == pago["monto"]
        and reembolsos[0]["solicitud_id"] == int(sid),
        reembolsos,
    )
    ev.verificar("Una segunda decisión responde 409", e_repetida == 409, e_repetida)


def rut_valido(numero):
    cuerpo = str(numero)
    resto = 11 - sum(int(n) * (2 + i % 6) for i, n in enumerate(reversed(cuerpo))) % 11
    digito = "0" if resto == 11 else "K" if resto == 10 else str(resto)
    return f"{cuerpo}-{digito}"


def numero_run(ev):
    return int("".join(c for c in ev.run_id if c.isdigit()) or "0")


CORREO_SEGURO = "SELECT destinatario, destino_real, asunto, estado, proveedor_id, intentos FROM correos WHERE destinatario=? ORDER BY creado_en DESC"


def esperar_correo(ev, destinatario, etiqueta, segundos=30):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        filas = consultar_base("clients", CORREO_SEGURO, [destinatario])
        if filas and filas[0]["estado"] != "pendiente":
            break
        time.sleep(1)
    return ev.persistencia(etiqueta, "clients", CORREO_SEGURO, [destinatario])


def enlace_confirmacion(destinatario):
    filas = consultar_base(
        "clients",
        "SELECT cuerpo FROM correos WHERE destinatario=? ORDER BY creado_en DESC LIMIT 1",
        [destinatario],
    )
    for linea in (filas[0]["cuerpo"] if filas else "").splitlines():
        if "/confirmar.html?" in linea:
            return linea.strip()
    return ""


def p30(ev):
    n = numero_run(ev)
    email = f"registro-{ev.run_id.lower()}@example.com"
    ev.ir("acceso.html")
    ev.page.click("#tab-registro")
    ev.page.locator("#reg-comuna option[value='1']").wait_for(state="attached")
    for campo, valor in (
        ("#reg-nombres", "Carmen"),
        ("#reg-apellidos", "Registro"),
        ("#reg-rut", rut_valido(20_000_000 + n)),
        ("#reg-fecha-nacimiento", "1995-05-10"),
        ("#reg-telefono", "912345678"),
        ("#reg-email", email),
        ("#reg-direccion", "Calle Registro 10"),
        ("#reg-provincia", "Santiago"),
        ("#reg-region", "Metropolitana"),
    ):
        ev.page.fill(campo, valor)
    ev.page.select_option("#reg-sexo", "femenino")
    ev.page.select_option("#reg-comuna", "1")
    ev.page.click("#registro-form [type=submit]")
    registrado = alerta(ev, "#acceso-alert", "código de confirmación")
    ev.captura("registro")
    correo = esperar_correo(ev, email, "correo de verificación")
    enlace = enlace_confirmacion(email)
    consulta = enlace.split("?", 1)[1] if "?" in enlace else ""
    parametros = dict(p.split("=", 1) for p in consulta.split("&") if "=" in p)
    cliente_id = parametros.get("cliente", "")
    codigo = parametros.get("codigo", "")
    if not (cliente_id and codigo):
        raise Bloqueada("El correo de verificación no trae el enlace de confirmación")
    malo = "000000" if codigo != "000000" else "111111"
    ev.ir(f"confirmar.html?cliente={cliente_id}&codigo={malo}")
    ev.page.fill("#conf-password", ev.password)
    ev.page.click("#btn-confirmar")
    rechazo = alerta(ev, "#confirmar-alert.alert-danger", "")
    ev.captura("codigo-incorrecto")
    sin_verificar = ev.persistencia(
        "cliente tras el código incorrecto",
        "clients",
        "SELECT id, email, email_verificado_at, intentos_codigo FROM clientes WHERE id=?",
        [int(cliente_id)],
    )
    ev.ir(f"confirmar.html?cliente={cliente_id}&codigo={codigo}")
    ev.page.fill("#conf-password", ev.password)
    ev.page.click("#btn-confirmar")
    ev.page.locator("#confirmar-listo").wait_for(state="visible")
    ev.captura("confirmado")
    ev.ir("acceso.html")
    ev.page.fill("#login-identificador", email)
    ev.page.fill("#login-password", ev.password)
    ev.page.press("#login-password", "Enter")
    ev.page.wait_for_url(lambda u: "cuenta.html" in u)
    ev.page.locator("#dato-email").filter(has_text=email).wait_for()
    ev.captura("cuenta-nueva")
    verificado = ev.persistencia(
        "cliente verificado",
        "clients",
        "SELECT id, email, email_verificado_at FROM clientes WHERE id=?",
        [int(cliente_id)],
    )
    ev.preparar_red()
    ev.verificar(
        "El registro desde la interfaz confirma el envío del código",
        email in registrado,
        registrado,
    )
    ev.verificar(
        "El correo sale por Resend al destino de prueba",
        bool(correo)
        and correo[0]["estado"] == "enviado"
        and bool(correo[0]["proveedor_id"])
        and correo[0]["destino_real"] == "delivered@resend.dev",
        correo,
    )
    ev.verificar(
        "Un código incorrecto se rechaza y la cuenta sigue sin verificar",
        bool(rechazo)
        and bool(sin_verificar)
        and sin_verificar[0]["email_verificado_at"] is None,
        {"mensaje": rechazo, "clients": sin_verificar},
    )
    ev.verificar(
        "Con el enlace del correo la cuenta queda verificada e ingresa",
        bool(verificado) and verificado[0]["email_verificado_at"] is not None,
        verificado,
    )


def p32(ev):
    n = numero_run(ev)
    email = f"cliente-{ev.run_id.lower()}@example.com"
    retirar = "Hummus con Zanahoria"
    ev.page.on("dialog", lambda d: d.accept())
    ev.ingresar("administrador")
    for campo, valor in (
        ("#ac-nombres", "Camila"),
        ("#ac-apellidos", "Panel"),
        ("#ac-rut", rut_valido(21_000_000 + n)),
        ("#ac-fecha-nacimiento", "1990-03-15"),
        ("#ac-telefono", "987654321"),
        ("#ac-email", email),
        ("#ac-direccion", "Calle Panel 20"),
        ("#ac-provincia", "Santiago"),
        ("#ac-region", "Metropolitana"),
    ):
        ev.page.fill(campo, valor)
    ev.page.select_option("#ac-sexo", "femenino")
    ev.page.select_option("#ac-comuna", "1")
    ev.page.click("#admin-cliente-form [type=submit]")
    alerta(ev, "#panel-alert", "Cliente registrado")
    fila = ev.page.locator("#admin-clientes tr").filter(has_text=email)
    fila.wait_for()
    ev.captura("cliente-creado")
    correo = esperar_correo(ev, email, "correo al cliente creado")
    fila.get_by_role("button", name="Desactivar").click()
    alerta(ev, "#panel-alert", "Cliente desactivado")
    ev.page.locator("#admin-clientes tr").filter(has_text=email).filter(
        has_text="Inactivo"
    ).wait_for()
    ev.captura("cliente-desactivado")
    cliente = ev.persistencia(
        "cliente creado y desactivado",
        "clients",
        "SELECT c.email, c.activo, u.activo AS usuario_activo FROM clientes c JOIN usuarios u ON u.cliente_id=c.id WHERE c.email=?",
        [email],
    )
    ev.page.click("#tab-productos")
    fila_p = ev.page.locator("#admin-productos tr").filter(
        has=ev.page.locator("td", has_text=retirar)
    )
    fila_p.get_by_role("button", name="Eliminar").click()
    alerta(ev, "#panel-alert", "Producto eliminado")
    ev.page.locator("#admin-productos tr").filter(has_text=retirar).filter(
        has_text="Retirado"
    ).wait_for()
    ev.captura("producto-retirado")
    retirado = ev.persistencia(
        "producto retirado",
        "inventory",
        "SELECT nombre, activo FROM productos WHERE nombre=?",
        [retirar],
    )
    _, catalogo = ev.api(
        "POST",
        "/api/graphql",
        {
            "query": '{ catalogo(filtros: { productos: { busqueda: "Hummus" } }) { productos { items { nombre } } } }'
        },
    )
    ev.preparar_red()
    publicos = [
        i["nombre"]
        for i in (
            ((catalogo.get("data") or {}).get("catalogo") or {}).get("productos") or {}
        ).get("items")
        or []
    ]
    ev.verificar(
        "El cliente creado desde el panel queda registrado y recibe el correo de verificación",
        bool(correo) and correo[0]["estado"] == "enviado",
        correo,
    )
    ev.verificar(
        "Desactivar el cliente desactiva también su usuario",
        bool(cliente)
        and cliente[0]["activo"] == 0
        and cliente[0]["usuario_activo"] == 0,
        cliente,
    )
    ev.verificar(
        "El producto retirado queda inactivo y fuera del catálogo público",
        bool(retirado) and retirado[0]["activo"] == 0 and retirar not in publicos,
        {"inventory": retirado, "catalogo": publicos},
    )


def sin_desborde(ev):
    return ev.page.evaluate(
        "document.documentElement.scrollWidth <= window.innerWidth + 1"
    )


def dentro_de_pantalla(ev, selector):
    return ev.page.evaluate(
        "s => [...document.querySelectorAll(s)].filter(e => e.offsetParent !== null).every(e => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth + 1; })",
        selector,
    )


def p31(ev):
    resultados = {}
    ev.ir("index.html")
    ev.page.locator(".card").first.wait_for()
    enlaces = ev.page.evaluate(
        "[...document.querySelectorAll('header .nav-link')].filter(a => a.offsetParent !== null).map(a => a.textContent.trim())"
    )
    resultados["M01"] = {
        "enlaces": enlaces,
        "dentro": dentro_de_pantalla(ev, "header .nav-link"),
        "sin_desborde": sin_desborde(ev),
    }
    ev.captura("m01-menu")
    ev.page.get_by_role("link", name="Acceso").click()
    ev.page.wait_for_url(lambda u: "acceso.html" in u)
    acceso = sin_desborde(ev)
    ev.page.click("#tab-registro")
    registro = sin_desborde(ev)
    ev.captura("m02-registro")
    ev.ingresar("cliente-a")
    agregar(ev, PRODUCTO)
    ev.ir("carrito.html")
    ev.page.click("#btn-pagar")
    ev.page.locator("#checkout-form.was-validated").wait_for(state="attached")
    errores_visibles = ev.page.evaluate(
        "[...document.querySelectorAll('#checkout-form .invalid-feedback')].filter(e => e.offsetParent !== null).length"
    )
    resultados["M02"] = {
        "acceso_sin_desborde": acceso,
        "registro_sin_desborde": registro,
        "checkout_sin_desborde": sin_desborde(ev),
        "mensajes_junto_al_campo": errores_visibles,
    }
    ev.captura("m02-checkout-errores")
    ev.ir("cuenta.html?pedido=999999")
    texto = alerta(ev, "#detalle-alert", "Código de seguimiento")
    resultados["M03"] = {
        "mensaje": texto,
        "alerta_dentro": dentro_de_pantalla(
            ev, "#detalle-alert .alert, #detalle-alert"
        ),
        "sin_desborde": sin_desborde(ev),
    }
    ev.captura("m03-error-con-codigo")
    e1, pedido = ev.api(
        "POST", "/api/ordenes", PEDIDO_API, cuenta="cliente-a", clave=f"{ev.run_id}-m04"
    )
    e2, pago = ev.api(
        "POST",
        "/api/pagos",
        {"orden_id": pedido.get("id") if isinstance(pedido, dict) else 0},
        cuenta="cliente-a",
        clave=f"{ev.run_id}-m04-pago",
    )
    if (e1, e2) != (201, 201):
        raise Bloqueada(f"Precondición incompleta: {(e1, e2)}")
    ev.page.goto(f"{GATEWAY}{pago['checkout_url']}")
    ev.page.get_by_role("button", name="Aprobar").wait_for()
    simulador = sin_desborde(ev)
    ev.captura("m04-simulador")
    ev.page.get_by_role("button", name="Aprobar").click()
    ev.page.locator("#estado").filter(has_text="aprobado").wait_for()
    ev.ir("cuenta.html")
    ev.page.locator(f"#mis-ordenes tr[data-pedido='{pedido['id']}']").filter(
        has_text="pagado"
    ).wait_for()
    resultados["M04"] = {
        "simulador_sin_desborde": simulador,
        "vuelve_a_la_tienda": True,
    }
    resultados["M05"] = {
        "mis_pedidos_sin_desborde": sin_desborde(ev),
        "filas_dentro": dentro_de_pantalla(ev, "#mis-ordenes td"),
    }
    ev.captura("m05-mis-pedidos")
    ev.ir(f"cuenta.html?pedido={pedido['id']}")
    ev.page.locator("#detalle-contenido dl").wait_for()
    resultados["M05"]["detalle_sin_desborde"] = sin_desborde(ev)
    ev.captura("m05-detalle")
    ev.preparar_red()
    m01 = resultados["M01"]
    ev.verificar(
        "M01: el menú muestra Combos, Bowls, Bebestibles, Snacks y Acceso dentro de la pantalla",
        {"Combos", "Bowls", "Bebestibles", "Snacks", "Acceso"} <= set(m01["enlaces"])
        and m01["dentro"]
        and m01["sin_desborde"],
        m01,
    )
    m02 = resultados["M02"]
    ev.verificar(
        "M02: acceso, registro y checkout sin desplazamiento horizontal; errores junto al campo",
        m02["acceso_sin_desborde"]
        and m02["registro_sin_desborde"]
        and m02["checkout_sin_desborde"]
        and m02["mensajes_junto_al_campo"] > 0,
        m02,
    )
    m03 = resultados["M03"]
    ev.verificar(
        "M03: el mensaje con código de seguimiento se lee completo",
        "Código de seguimiento" in m03["mensaje"]
        and m03["alerta_dentro"]
        and m03["sin_desborde"],
        m03,
    )
    ev.verificar(
        "M04: el simulador se usa en el teléfono y se vuelve a la tienda con el pedido pagado",
        resultados["M04"]["simulador_sin_desborde"],
        resultados["M04"],
    )
    m05 = resultados["M05"]
    ev.verificar(
        "M05: Mis pedidos y su detalle se leen sin cortes",
        m05["mis_pedidos_sin_desborde"]
        and m05["filas_dentro"]
        and m05["detalle_sin_desborde"],
        m05,
    )


def p23(ev):
    raise Bloqueada("Se ejecuta al cierre de la serie")


PRUEBAS = [
    Prueba(
        "P33",
        "F02",
        "R03",
        "EX01-03",
        "carrito",
        "Comunas en orden, total por calcular hasta elegir comuna, carrito vacío a cero",
        p33,
    ),
    Prueba(
        "P01",
        "F00",
        "R01",
        "CA01",
        "exitoso",
        "Llega a cuenta.html con el perfil; login y GraphQL 200; una sesión nueva en auth",
        p01,
    ),
    Prueba(
        "P02",
        "F00",
        "R01",
        "CA01",
        "rechazo",
        "401, mensaje de credenciales inválidas, sin sesión nueva",
        p02,
    ),
    Prueba(
        "P03",
        "F00",
        "R10",
        "CA02",
        "rechazo",
        "Sin sesión, cuenta y panel llevan a acceso con «Ingresa para continuar.» sin llamadas de datos",
        p03,
    ),
    Prueba(
        "P04",
        "F00",
        "R10",
        "CA04",
        "límite",
        "El sexto intento responde 429 con mensaje de espera; otro usuario ingresa",
        p04,
    ),
    Prueba(
        "P05",
        "F00",
        "R10",
        "CA02",
        "rechazo",
        "El cliente vuelve a su página con «Tu perfil no tiene acceso…»; la API de administración responde 403",
        p05,
    ),
    Prueba(
        "P06",
        "F00",
        "R10",
        "CA02",
        "recuperación",
        "Tras expirar la sesión, 401 y «Tu sesión expiró…»; puede volver a ingresar",
        p06,
    ),
    Prueba(
        "P07",
        "F00",
        "R10",
        "CA03",
        "fallo",
        "503 y 504 con reintento y mensaje con código; la misma sesión funciona al reanudar",
        p07,
    ),
    Prueba(
        "P08",
        "F00",
        "R10",
        "CA02",
        "rechazo",
        "«Cerraste sesión.»; el token anterior ya no sirve; la sesión se borra",
        p08,
    ),
    Prueba(
        "P09",
        "F00",
        "R10",
        "CA19",
        "control",
        "Cada servicio lee solo su secreto, sin valores en la salida",
        p09,
        API,
    ),
    Prueba(
        "P10",
        "F01",
        "R02",
        "CA05",
        "exitoso",
        "El catálogo de la pantalla coincide con G03",
        p10,
    ),
    Prueba(
        "P11",
        "F01",
        "R02",
        "CA06",
        "límite y rechazo",
        "Agotado sin poder agregar; stock sin permiso responde FORBIDDEN",
        p11,
    ),
    Prueba(
        "P12",
        "F01",
        "R02",
        "CA07",
        "fallo",
        "Mensaje con código sin catálogo local; vuelve al reanudar",
        p12,
    ),
    Prueba(
        "P13",
        "F02",
        "R03, R04",
        "CA08",
        "exitoso",
        "Pedido pagado, total con envío, una venta y un comprobante, stock −1, visible en sesión nueva",
        p13,
    ),
    Prueba(
        "P14",
        "F02",
        "R03",
        "CA11",
        "límite",
        "B recibe 409 INSUFFICIENT_STOCK con mensaje; sin pedido ni fila nueva para B; una reserva",
        p14,
    ),
    Prueba(
        "P15",
        "F02",
        "R04",
        "CA09",
        "rechazo",
        "Tras el rechazo sigue pendiente; el reintento aprobado deja un solo cobro",
        p15,
    ),
    Prueba(
        "P16",
        "F02",
        "R03",
        "CA10",
        "límite",
        "Un solo pedido por doble clic y por reenvío; otro contenido responde 409",
        p16,
    ),
    Prueba(
        "P17",
        "F02",
        "R03",
        "CA12",
        "rechazo",
        "La interfaz no envía con datos incompletos; cantidad 0 responde 422",
        p17,
    ),
    Prueba(
        "P18",
        "F02",
        "R03",
        "CA13",
        "fallo y recuperación",
        "Con orders detenido no hay éxito; el reintento con la misma clave crea un pedido",
        p18,
    ),
    Prueba(
        "P19",
        "F03",
        "R05",
        "CA14",
        "exitoso",
        "La lista coincide con G01 y con orders; el detalle muestra pago y comprobante",
        p19,
    ),
    Prueba(
        "P20",
        "F03",
        "R05, R10",
        "CA15",
        "rechazo",
        "Pedido ajeno: NOT_FOUND y sin datos",
        p20,
    ),
    Prueba(
        "P21",
        "F03",
        "R05",
        "CA16",
        "fallo",
        "Con payments detenido, «No disponible» con aviso; vuelve al reanudar",
        p21,
    ),
    Prueba(
        "P22",
        "F03",
        "R10",
        "CA17",
        "límite",
        "Profundidad o costo excesivos responden QUERY_LIMIT sin datos",
        p22,
        API,
    ),
    Prueba(
        "P23",
        "Transversal",
        "R12",
        "CA18",
        "control",
        "El X-Request-ID aparece en cada contenedor; sin secretos en las evidencias",
        p23,
        API,
    ),
    Prueba(
        "P24",
        "F04",
        "R07, R11",
        "CA20",
        "exitoso",
        "Despacho ve el pedido pagado sin importes y lo avanza a preparando, enviado y entregado; cada estado queda en orders y en el historial del cliente",
        p24,
    ),
    Prueba(
        "P25",
        "F05",
        "R05",
        "CA21",
        "exitoso",
        "El cliente anula un pedido pendiente y uno pagado: reserva liberada en el primero; stock restituido y una devolución en el segundo",
        p25,
    ),
    Prueba(
        "P26",
        "F06",
        "R04",
        "CA22",
        "exitoso",
        "El cajero ve el pedido de su caja y reenvía el comprobante; el correo sale por Resend y suma un intento",
        p26,
    ),
    Prueba(
        "P27",
        "F07",
        "R06",
        "CA23",
        "exitoso",
        "El administrador cambia un precio y el catálogo lo refleja; cambia el rol de un funcionario y su sesión deja de servir",
        p27,
    ),
    Prueba(
        "P28",
        "F08",
        "R09",
        "CA24",
        "exitoso y fallo",
        "El reporte muestra cantidad, cobrado, devuelto y neto iguales a orders, payments y G06; con payments detenido aparecen «No disponible»",
        p28,
    ),
    Prueba(
        "P29",
        "F09",
        "R08",
        "CA25",
        "exitoso",
        "El cliente solicita la devolución de un pedido entregado y el administrador la aprueba; una devolución excepcional completada",
        p29,
    ),
    Prueba(
        "P30",
        "F00",
        "R01",
        "CA26",
        "exitoso y rechazo",
        "El registro envía el correo de verificación por Resend; un código incorrecto se rechaza; el enlace del correo verifica la cuenta y permite ingresar",
        p30,
    ),
    Prueba(
        "P31",
        "Transversal",
        "",
        "CA27",
        "responsivo",
        "M01–M05 en móvil: menú, formularios sin desplazamiento horizontal y con errores junto al campo, mensajes con código legibles, simulador usable y Mis pedidos legible",
        p31,
        ("movil",),
    ),
    Prueba(
        "P32",
        "F07",
        "R06",
        "CA23",
        "exitoso",
        "El administrador crea un cliente (que recibe el correo de verificación), lo desactiva junto a su usuario y retira un producto del catálogo público",
        p32,
    ),
]
