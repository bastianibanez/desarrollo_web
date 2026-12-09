"""Deja el sistema en el estado inicial controlado de la evaluación 3.

ATENCIÓN: borra todos los volúmenes del proyecto (bases SQLite, identidades de Vault).

Uso, desde la raíz del repo:
    E3_PASSWORD='<contraseña de prueba>' python scripts/e3/restaurar.py [--salida RUTA.json]

Pasos:
 1. `docker compose down -v`: borra contenedores y volúmenes.
 2. `docker compose up -d --build`: Vault nuevo, vault-init provisiona las identidades
    y cada servicio crea su base con los datos de `services/seeds.py`.
 3. Espera a que los ocho servicios queden healthy.
 4. `manage seed-e3`: cuentas por rol con la contraseña de E3_PASSWORD.
 5. Como administrador, por la API real: crea «Producto límite» (stock 1) y asigna
    el cajero a la caja Web.
 6. Verifica el resultado en las bases y escribe el estado inicial en JSON, sin contraseñas.
"""

import argparse
import json
import secrets
import sys
import time
from datetime import datetime
from pathlib import Path

from comun import (
    commit_actual,
    compose,
    consultar_base,
    contrasena,
    esperar_saludables,
    http,
)

PRODUCTO_LIMITE = "Producto límite"


def paso(texto):
    print(f"[{datetime.now():%H:%M:%S}] {texto}", file=sys.stderr, flush=True)


def exigir(estado, cuerpo, esperado, accion):
    if estado != esperado:
        sys.exit(f"{accion}: se esperaba {esperado} y se obtuvo {estado}: {cuerpo}")
    if isinstance(cuerpo, dict) and cuerpo.get("errors"):
        sys.exit(f"{accion}: GraphQL devolvió errores: {cuerpo['errors']}")
    return cuerpo


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--salida", type=Path, help="Archivo JSON para el estado inicial"
    )
    args = parser.parse_args()
    password = contrasena()
    inicio = time.monotonic()

    paso("Borrando contenedores y volúmenes (docker compose down -v)")
    compose("down", "-v", "--remove-orphans")

    paso("Levantando el stack (docker compose up -d --build)")
    compose("up", "-d", "--build")
    espera = esperar_saludables()
    paso(f"Servicios healthy en {espera:.0f} s")

    paso("Creando cuentas por rol (manage seed-e3)")
    salida = compose(
        "exec",
        "-T",
        "clients",
        "python",
        "-m",
        "services.manage",
        "seed-e3",
        "--password-stdin",
        entrada=password + "\n",
    )
    cuentas = json.loads(salida.strip().splitlines()[-1])

    paso("Ingresando como administrador")
    _, login, _ = http(
        "POST",
        "/api/login",
        {"username": "administrador@fitexpress.test", "password": password},
    )
    token = login.get("access_token") if isinstance(login, dict) else None
    if not token:
        sys.exit(f"No se pudo ingresar como administrador: {login}")

    estado, catalogo, _ = http(
        "POST", "/api/graphql", {"query": "{ catalogo { categorias { id nombre } } }"}
    )
    categorias = exigir(estado, catalogo, 200, "Leer categorías")["data"]["catalogo"][
        "categorias"
    ]
    snacks = next(c for c in categorias if c["nombre"] == "Snacks")

    paso(f"Creando «{PRODUCTO_LIMITE}» con stock 1")
    estado, producto, _ = http(
        "POST",
        "/api/productos",
        {
            "nombre": PRODUCTO_LIMITE,
            "descripcion": "Producto de prueba con una sola unidad (evaluación 3).",
            "precio": 1990,
            "stock": 1,
            "categoria_id": int(snacks["id"]),
        },
        token=token,
        clave=secrets.token_hex(16),
    )
    producto = exigir(estado, producto, 201, "Crear producto límite")

    paso("Asignando el cajero a la caja Web")
    estado, caja, _ = http(
        "PATCH",
        "/api/cajas/1",
        {"cajero_id": cuentas["cajero"]["id"]},
        token=token,
        clave=secrets.token_hex(16),
    )
    exigir(estado, caja, 200, "Asignar caja")
    http("POST", "/api/logout", token=token)

    paso("Verificando el estado en las bases")
    verificacion = {
        "usuarios_por_rol": consultar_base(
            "clients",
            "SELECT rol, COUNT(*) AS cantidad FROM usuarios GROUP BY rol ORDER BY rol",
        ),
        "producto_limite": consultar_base(
            "inventory",
            "SELECT id, nombre, stock, activo FROM productos WHERE nombre=?",
            [PRODUCTO_LIMITE],
        ),
        "caja_web": consultar_base(
            "orders", "SELECT id, nombre, cajero_id FROM cajas WHERE id=1"
        ),
        "pedidos": consultar_base("orders", "SELECT COUNT(*) AS cantidad FROM ordenes")[
            0
        ]["cantidad"],
        "pagos": consultar_base("payments", "SELECT COUNT(*) AS cantidad FROM pagos")[
            0
        ]["cantidad"],
        "reservas": consultar_base(
            "inventory", "SELECT COUNT(*) AS cantidad FROM reservas"
        )[0]["cantidad"],
    }
    limite = verificacion["producto_limite"]
    if len(limite) != 1 or limite[0]["stock"] != 1:
        sys.exit(f"Producto límite inesperado: {limite}")
    if verificacion["caja_web"][0]["cajero_id"] != cuentas["cajero"]["id"]:
        sys.exit(f"Caja Web sin el cajero esperado: {verificacion['caja_web']}")
    if verificacion["pedidos"] or verificacion["pagos"] or verificacion["reservas"]:
        sys.exit(f"El estado inicial no está vacío: {verificacion}")

    estado_inicial = {
        "fecha_hora": datetime.now().astimezone().isoformat(timespec="seconds"),
        **commit_actual(),
        "duracion_s": round(time.monotonic() - inicio),
        "cuentas": cuentas,
        "producto_limite_id": limite[0]["id"],
        "verificacion": verificacion,
    }
    texto = json.dumps(estado_inicial, ensure_ascii=False, indent=2)
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(texto + "\n")
    print(texto)
    paso(f"Estado inicial listo en {estado_inicial['duracion_s']} s")


if __name__ == "__main__":
    main()
