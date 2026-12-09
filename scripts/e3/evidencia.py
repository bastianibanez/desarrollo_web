import json
import platform
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from comun import FRONTEND, RAIZ, compose, consultar_base, esperar_saludables, http
from playwright.sync_api import Error as PlaywrightError

OCULTAS = {"password", "access_token", "token", "codigo_verificacion", "clave"}
RUTAS_RED = ("/api/", "/simulador/")


def depurar(valor):
    if isinstance(valor, dict):
        return {
            k: "[oculto]"
            if k.lower() in OCULTAS
            or (k.lower() == "codigo" and isinstance(v, str) and v.isdigit())
            else depurar(v)
            for k, v in valor.items()
        }
    if isinstance(valor, list):
        return [depurar(v) for v in valor]
    return valor


def ahora():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def cuerpo_json(texto):
    if not texto:
        return None
    try:
        return depurar(json.loads(texto))
    except ValueError:
        return "[no JSON]"


def ruta_publica(url):
    for marca in RUTAS_RED:
        if marca in url:
            ruta = url[url.index(marca) :]
            if ruta.startswith("/simulador/pagos/checkout/"):
                partes = ruta.split("/")
                partes[4] = "{token}"
                ruta = "/".join(partes)
            return ruta
    return url


CDN = RAIZ / "var" / "e3" / "cdn"
BOOTSTRAP = "https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/"
ARCHIVOS_CDN = {
    "css/bootstrap.min.css": "text/css",
    "js/bootstrap.bundle.min.js": "application/javascript",
}


def preparar_cdn():
    CDN.mkdir(parents=True, exist_ok=True)
    for ruta in ARCHIVOS_CDN:
        destino = CDN / ruta.replace("/", "-")
        if not destino.exists():
            with urllib.request.urlopen(BOOTSTRAP + ruta, timeout=60) as r:
                destino.write_bytes(r.read())


IMAGENES = "https://pub-1a2cdad7d229486fb35e3638126722d1.r2.dev"


def archivos_imagen():
    fuente = (RAIZ / "frontend" / "src" / "imagenes.js").read_text()
    nombres = {parte for parte in fuente.split("'") if parte.endswith(".webp")}
    return sorted(nombres | {"hero-simple.webp"})


def preparar_imagenes():
    carpeta = CDN / "img"
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre in archivos_imagen():
        destino = carpeta / nombre
        if destino.exists():
            continue
        pedido = urllib.request.Request(
            f"{IMAGENES}/{nombre}", headers={"User-Agent": "Mozilla/5.0"}
        )
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                destino.write_bytes(r.read())
        except urllib.error.HTTPError:
            continue


def servir_imagen(route):
    nombre = route.request.url.removeprefix(IMAGENES + "/")
    destino = CDN / "img" / nombre
    if "/" not in nombre and destino.exists():
        return route.fulfill(path=str(destino), content_type="image/webp")
    return route.continue_()


def servir_cdn(route):
    url = route.request.url
    for ruta, tipo in ARCHIVOS_CDN.items():
        if url == BOOTSTRAP + ruta:
            return route.fulfill(
                path=str(CDN / ruta.replace("/", "-")), content_type=tipo
            )
    return route.continue_()


class Fallo(Exception):
    pass


class Bloqueada(Exception):
    pass


class Evidencia:
    def __init__(self, carpeta, prueba, run_id, serie, viewport, navegador, estado):
        self.carpeta = Path(carpeta)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.prueba, self.run_id, self.serie = prueba, run_id, serie
        self.viewport, self.navegador = viewport, navegador
        self.cuentas = estado["cuentas"]
        self.limite_id = estado["producto_limite_id"]
        self.password = estado["password"]
        self.inicio = ahora()
        self.inicio_utc = datetime.now(UTC)
        self.verificaciones, self.respuestas, self.apis = [], [], []
        self.persistencias, self.comandos, self.ids = [], [], []
        self.capturas = 0
        self._red, self._procesadas = [], 0
        self._temporal = Path(tempfile.mkdtemp(prefix="e3-har-"))
        self._hars = []
        self.contexto: Any = None
        self.page: Any = None

    def abrir(self, tam=None, movil=False):
        if self.contexto:
            self.contexto.close()
        opciones: dict[str, Any] = {
            "locale": "es-CL",
            "timezone_id": "America/Santiago",
        }
        if tam:
            opciones.update(viewport=tam, is_mobile=movil, has_touch=movil)
        self.preparar_red()
        har = self._temporal / f"{len(self._hars) + 1}.har"
        self._hars.append(har)
        opciones.update(record_har_path=str(har), record_har_content="embed")
        self.contexto = self.navegador.new_context(**opciones)
        self.contexto.route("https://cdn.jsdelivr.net/**", servir_cdn)
        self.contexto.route(IMAGENES + "/**", servir_imagen)
        self.page = self.contexto.new_page()
        self.page.set_default_timeout(15000)
        self.page.on("request", self._solicitud)
        self.page.on("response", self._respuesta)
        return self.page

    def _respuesta(self, respuesta):
        self.respuestas.append(respuesta)

    def _solicitud(self, solicitud):
        rid = solicitud.headers.get("x-request-id")
        if rid and rid not in self.ids:
            self.ids.append(rid)

    def ir(self, pagina):
        self.page.goto(
            f"{FRONTEND}/{pagina}", wait_until="domcontentloaded", timeout=30000
        )
        self.page.wait_for_load_state("networkidle", timeout=30000)

    def recargar(self):
        self.page.reload(wait_until="domcontentloaded", timeout=30000)
        self.page.wait_for_load_state("networkidle", timeout=30000)

    def ingresar(self, cuenta, password=None, esperar=True):
        self.ir("acceso.html")
        self.page.fill("#login-identificador", self.cuentas[cuenta]["identificador"])
        self.page.fill("#login-password", password or self.password)
        self.page.press("#login-password", "Enter")
        if esperar:
            self.page.wait_for_url(lambda u: "acceso.html" not in u)
            self.page.wait_for_load_state("networkidle")

    def captura(self, nombre):
        self.capturas += 1
        ruta = self.carpeta / f"{self.capturas:02d}-{nombre}.png"
        self.page.screenshot(path=ruta, full_page=True)
        return ruta.name

    def texto(self, selector):
        return (self.page.locator(selector).first.text_content() or "").strip()

    def api(self, metodo, ruta, cuerpo=None, cuenta=None, token=None, clave=None):
        if cuenta and not token:
            token = self.token(cuenta)
        rid = str(uuid.uuid4())
        estado, respuesta, _ = http(
            metodo, ruta, cuerpo, token=token, clave=clave, rid=rid
        )
        self.ids.append(rid)
        self.apis.append(
            {
                "hora": ahora(),
                "metodo": metodo,
                "ruta": ruta,
                "x_request_id": rid,
                "idempotency_key": clave,
                "con_bearer": bool(token),
                "solicitud": depurar(cuerpo),
                "estado": estado,
                "respuesta": depurar(respuesta),
            }
        )
        return estado, respuesta

    def token(self, cuenta):
        _, r = self.api(
            "POST",
            "/api/login",
            {
                "username": self.cuentas[cuenta]["identificador"],
                "password": self.password,
            },
        )
        if not isinstance(r, dict) or "access_token" not in r:
            raise Bloqueada(f"No se pudo ingresar por API como {cuenta}")
        return r["access_token"]

    def persistencia(self, nombre, servicio, consulta, parametros=()):
        filas = consultar_base(servicio, consulta, parametros)
        self.persistencias.append(
            {
                "hora": ahora(),
                "nombre": nombre,
                "servicio": servicio,
                "consulta": consulta,
                "parametros": list(parametros),
                "filas": filas,
            }
        )
        return filas

    def comando(self, *args):
        inicio = ahora()
        resultado = subprocess.run(
            ["docker", "compose", *args],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=False,
        )
        self.comandos.append(
            {
                "hora": inicio,
                "comando": "docker compose " + " ".join(args),
                "salida": (resultado.stdout + resultado.stderr).strip()[-2000:],
                "codigo": resultado.returncode,
            }
        )
        return resultado

    def saludables(self):
        segundos = esperar_saludables()
        self.comandos.append(
            {
                "hora": ahora(),
                "comando": "esperar servicios healthy",
                "salida": f"{segundos:.0f} s",
                "codigo": 0,
            }
        )

    def verificar(self, descripcion, ok, observado):
        self.verificaciones.append(
            {"descripcion": descripcion, "ok": bool(ok), "observado": observado}
        )
        return bool(ok)

    def red(self, respuestas):
        filas = []
        for r in respuestas:
            if not any(m in r.url for m in RUTAS_RED):
                continue
            solicitud = r.request
            try:
                cuerpo = r.text()
            except PlaywrightError:
                cuerpo = ""
            filas.append(
                {
                    "metodo": solicitud.method,
                    "ruta": ruta_publica(r.url),
                    "estado": r.status,
                    "x_request_id": solicitud.headers.get("x-request-id"),
                    "idempotency_key": solicitud.headers.get("idempotency-key"),
                    "con_bearer": "authorization" in solicitud.headers,
                    "solicitud": cuerpo_json(solicitud.post_data),
                    "respuesta": cuerpo_json(cuerpo),
                }
            )
        return filas

    def solicitudes(self, metodo, ruta):
        return [
            f
            for f in self._red
            if f["metodo"] == metodo and f["ruta"].split("?")[0] == ruta
        ]

    def preparar_red(self):
        nuevas = self.respuestas[self._procesadas :]
        self._procesadas = len(self.respuestas)
        self._red.extend(self.red(nuevas))
        return self._red

    def red_completa(self):
        filas = []
        for har in self._hars:
            if not har.exists():
                continue
            for entrada in json.loads(har.read_text())["log"]["entries"]:
                url = entrada["request"]["url"]
                if not any(m in url for m in RUTAS_RED):
                    continue
                cabeceras = {
                    h["name"].lower(): h["value"] for h in entrada["request"]["headers"]
                }
                contenido = entrada["response"].get("content", {})
                texto = contenido.get("text", "")
                if contenido.get("encoding") == "base64" or not contenido.get(
                    "mimeType", ""
                ).startswith("application/json"):
                    texto = ""
                filas.append(
                    {
                        "hora": entrada["startedDateTime"],
                        "metodo": entrada["request"]["method"],
                        "ruta": ruta_publica(url),
                        "estado": entrada["response"]["status"],
                        "x_request_id": cabeceras.get("x-request-id"),
                        "idempotency_key": cabeceras.get("idempotency-key"),
                        "con_bearer": "authorization" in cabeceras,
                        "solicitud": cuerpo_json(
                            entrada["request"].get("postData", {}).get("text")
                        ),
                        "respuesta": cuerpo_json(texto),
                    }
                )
        shutil.rmtree(self._temporal, ignore_errors=True)
        return filas

    def logs(self):
        desde = self.inicio_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        texto = compose("logs", "--no-color", "--since", desde)
        ids = set(self.ids)
        return [ln for ln in texto.splitlines() if any(i in ln for i in ids)]

    def cerrar(self, meta):
        self.preparar_red()
        if self.contexto:
            self.contexto.close()
        red = self.red_completa()
        time.sleep(1)
        lineas = self.logs()
        escribir = lambda nombre, datos: (self.carpeta / nombre).write_text(
            json.dumps(datos, ensure_ascii=False, indent=2) + "\n"
        )
        escribir("red.json", red)
        if self.apis:
            escribir("api.json", self.apis)
        if self.persistencias:
            escribir("persistencia.json", self.persistencias)
        if self.comandos:
            escribir("comandos.json", self.comandos)
        (self.carpeta / "logs.txt").write_text("\n".join(lineas) + "\n")
        meta.update(
            run=self.run_id,
            serie=self.serie,
            inicio=self.inicio,
            fin=ahora(),
            viewport=self.viewport,
            navegador=f"Chromium {self.navegador.version}",
            sistema=platform.platform(),
            x_request_ids=self.ids,
            verificaciones=self.verificaciones,
            fuentes=sorted(p.name for p in self.carpeta.iterdir()),
        )
        escribir("meta.json", meta)
