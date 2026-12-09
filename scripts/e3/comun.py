"""Utilidades compartidas por los scripts de la evaluación 3.

Solo usan la biblioteca estándar, para correr con cualquier Python 3.12 del host.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[2]
GATEWAY = os.getenv("E3_GATEWAY", "http://localhost:8000")
FRONTEND = os.getenv("E3_FRONTEND", "http://localhost:5173")

# Servicios con base SQLite propia, en /data/<servicio>.db dentro de su contenedor.
SERVICIOS_CON_BASE = (
    "auth",
    "clients",
    "inventory",
    "orders",
    "payments",
    "simulator",
    "gateway",
)
# Servicios de larga duración que deben quedar healthy.
SERVICIOS_SALUDABLES = (
    "auth",
    "clients",
    "inventory",
    "orders",
    "payments",
    "graphql",
    "simulator",
    "gateway",
)

# Lee una consulta y sus parámetros por stdin y la ejecuta en modo solo lectura.
_LECTOR = """
import json, sqlite3, sys
pedido = json.load(sys.stdin)
db = sqlite3.connect(f"file:/data/{pedido['servicio']}.db?mode=ro", uri=True)
db.row_factory = sqlite3.Row
filas = [dict(f) for f in db.execute(pedido['consulta'], pedido['parametros'])]
print(json.dumps(filas, ensure_ascii=False, default=str))
"""


def compose(*args, entrada=None, verificar=True):
    """Ejecuta `docker compose` en la raíz del repo y devuelve stdout."""
    resultado = subprocess.run(
        ["docker", "compose", *args],
        check=False,
        cwd=RAIZ,
        input=entrada,
        capture_output=True,
        text=True,
    )
    if verificar and resultado.returncode != 0:
        comando = " ".join(args[:4]) + (" …" if len(args) > 4 else "")
        sys.exit(f"docker compose {comando} falló:\n{resultado.stderr.strip()}")
    return resultado.stdout


def consultar_base(servicio, consulta, parametros=()):
    """Consulta de solo lectura a la base de un servicio; devuelve una lista de dicts."""
    if servicio not in SERVICIOS_CON_BASE:
        sys.exit(
            f"Servicio sin base: {servicio}. Opciones: {', '.join(SERVICIOS_CON_BASE)}"
        )
    pedido = json.dumps(
        {"servicio": servicio, "consulta": consulta, "parametros": list(parametros)}
    )
    salida = compose("exec", "-T", servicio, "python", "-c", _LECTOR, entrada=pedido)
    return json.loads(salida)


def http(
    metodo, ruta, cuerpo=None, token=None, clave=None, base=GATEWAY, rid=None
) -> tuple[int, Any, dict]:
    """Llamada HTTP al gateway. Devuelve (estado, cuerpo JSON o texto, cabeceras)."""
    cabeceras = {
        "Content-Type": "application/json",
        "X-Request-ID": rid or str(uuid.uuid4()),
    }
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    if clave:
        cabeceras["Idempotency-Key"] = clave
    datos = None if cuerpo is None else json.dumps(cuerpo).encode()
    solicitud = urllib.request.Request(
        base + ruta, data=datos, headers=cabeceras, method=metodo
    )
    try:
        with urllib.request.urlopen(solicitud, timeout=20) as r:
            estado, texto, encabezados = r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as err:
        estado, texto, encabezados = err.code, err.read().decode(), dict(err.headers)
    try:
        return estado, json.loads(texto), encabezados
    except ValueError:
        return estado, texto, encabezados


def esperar_saludables(limite_s=240):
    """Espera a que todos los servicios de larga duración estén healthy."""
    inicio, pendientes = time.monotonic(), list(SERVICIOS_SALUDABLES)
    while time.monotonic() - inicio < limite_s:
        estados = {}
        for linea in compose("ps", "--format", "json").splitlines():
            if linea.strip():
                c = json.loads(linea)
                estados[c["Service"]] = c.get("Health") or c.get("State")
        pendientes = [s for s in SERVICIOS_SALUDABLES if estados.get(s) != "healthy"]
        if not pendientes:
            return time.monotonic() - inicio
        time.sleep(2)
    sys.exit(f"Servicios sin quedar healthy en {limite_s} s: {', '.join(pendientes)}")


def commit_actual():
    """Commit de HEAD y si el árbol tiene cambios sin commit."""
    corto = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        check=False,
        cwd=RAIZ,
        capture_output=True,
        text=True,
    ).stdout.strip()
    sucio = bool(
        subprocess.run(
            [
                "git",
                "status",
                "--porcelain",
                "--",
                "frontend",
                "services",
                "scripts",
                "docker-compose.yml",
            ],
            check=False,
            cwd=RAIZ,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )
    return {
        "commit": corto,
        "cambios_de_codigo_sin_commit": sucio,
        "huella_cambios_sha256": huella_cambios() if sucio else None,
    }


def huella_cambios():
    rutas = ["frontend", "services", "scripts", "docker-compose.yml"]
    diff = subprocess.run(
        ["git", "diff", "HEAD", "--", *rutas],
        check=False,
        cwd=RAIZ,
        capture_output=True,
    ).stdout
    nuevos = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--", *rutas],
        check=False,
        cwd=RAIZ,
        capture_output=True,
        text=True,
    ).stdout.split()
    h = hashlib.sha256(diff)
    for ruta in sorted(nuevos):
        h.update(ruta.encode())
        h.update((RAIZ / ruta).read_bytes())
    return h.hexdigest()


def contrasena():
    """Contraseña de las cuentas de prueba, desde E3_PASSWORD."""
    valor = os.getenv("E3_PASSWORD", "")
    if len(valor) < 12:
        sys.exit(
            "Define E3_PASSWORD con al menos 12 caracteres (no se guarda en ningún archivo)."
        )
    return valor
