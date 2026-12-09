import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from comun import RAIZ, commit_actual, contrasena
from evidencia import Bloqueada, Evidencia, ahora, preparar_cdn, preparar_imagenes
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright
from pruebas import PRUEBAS

VIEWPORTS = {
    "escritorio": ({"width": 1440, "height": 900}, False),
    "movil": ({"width": 390, "height": 844}, True),
}
ERRORES = (
    PlaywrightError,
    AssertionError,
    KeyError,
    IndexError,
    TypeError,
    ValueError,
    StopIteration,
    RuntimeError,
    SystemExit,
)
CONTENEDORES = {
    "P13": {"gateway", "auth", "clients", "orders", "inventory", "payments"},
    "P19": {"gateway", "auth", "graphql", "orders", "payments"},
}


def siguiente_run(salida):
    numeros = [
        int(p.name[3:])
        for p in salida.glob("RUN*")
        if p.is_dir() and p.name[3:].isdigit()
    ]
    return max(numeros, default=0) + 1


def ejecutor():
    return subprocess.run(
        ["git", "config", "user.name"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def contenedores(logs):
    return {
        ln.split("|")[0].strip().rsplit("-", 1)[0]
        for ln in logs.read_text().splitlines()
        if "|" in ln
    }


def control_p23(ev, salida, corridas, password):
    for fila in corridas:
        esperado = CONTENEDORES.get(fila["prueba"])
        if not esperado or fila["estado"] == "bloqueada":
            continue
        vistos = contenedores(salida / fila["run"] / "logs.txt")
        ev.verificar(
            f"{fila['run']} ({fila['prueba']}, {fila['viewport']}): el X-Request-ID aparece en {', '.join(sorted(esperado))}",
            esperado <= vistos,
            sorted(vistos),
        )
    hallazgos = []
    for fila in corridas:
        for archivo in (salida / fila["run"]).iterdir():
            if archivo.suffix not in {".json", ".txt"}:
                continue
            texto = archivo.read_text()
            patrones = [password, "Bearer ey", "hvs."]
            if os.getenv("RESEND_API_KEY"):
                patrones.append(os.environ["RESEND_API_KEY"])
            for patron in patrones:
                if patron in texto:
                    hallazgos.append(f"{fila['run']}/{archivo.name}")
    ev.verificar(
        "Sin contraseñas, tokens, clave de Resend ni secretos en red.json, api.json, logs y comandos",
        not hallazgos,
        hallazgos or "sin hallazgos",
    )


def resumen(verificaciones):
    fallidas = [v["descripcion"] for v in verificaciones if not v["ok"]]
    if not verificaciones:
        return "Sin verificaciones registradas"
    if fallidas:
        return "No se cumple: " + "; ".join(fallidas)
    return f"Se cumplen las {len(verificaciones)} verificaciones"


def ejecutar(ev, prueba, salida=None, corridas=None, password=None):
    try:
        if prueba.id == "P23":
            control_p23(ev, salida, corridas, password)
        else:
            prueba.funcion(ev)
        ok = ev.verificaciones and all(v["ok"] for v in ev.verificaciones)
        return ("aprobada" if ok else "fallida"), ""
    except Bloqueada as exc:
        return "bloqueada", str(exc)
    except ERRORES as exc:
        if ev.page:
            try:
                ev.captura("error")
            except PlaywrightError:
                pass
        return "fallida", f"{type(exc).__name__}: {str(exc).splitlines()[0][:300]}"


def main():
    parser = argparse.ArgumentParser(
        description="Ejecuta el protocolo de la evaluación 3 y guarda una carpeta RUNnn por ejecución."
    )
    parser.add_argument("--serie", required=True)
    parser.add_argument("--pruebas", help="IDs separados por coma; por defecto, todas")
    parser.add_argument("--viewports", default="escritorio,movil")
    parser.add_argument("--restaurar", action="store_true")
    parser.add_argument(
        "--pausa",
        type=float,
        default=15,
        help="Segundos entre ejecuciones de interfaz, para no superar 60 solicitudes por minuto por usuario",
    )
    parser.add_argument(
        "--salida", type=Path, default=RAIZ / "docs" / "evidencias" / "e3"
    )
    args = parser.parse_args()
    password = contrasena()
    salida = args.salida
    serie = salida / f"serie-{args.serie}"
    serie.mkdir(parents=True, exist_ok=True)
    estado_inicial = serie / "estado-inicial.json"
    if args.restaurar:
        subprocess.run(
            [
                sys.executable,
                str(RAIZ / "scripts" / "e3" / "restaurar.py"),
                "--salida",
                str(estado_inicial),
            ],
            check=True,
            env=os.environ,
            stdout=subprocess.DEVNULL,
        )
    estado = {**json.loads(estado_inicial.read_text()), "password": password}
    preparar_cdn()
    preparar_imagenes()
    elegidas = set(args.pruebas.split(",")) if args.pruebas else None
    viewports = args.viewports.split(",")
    base = {
        "ejecutor": ejecutor(),
        "entorno": "Docker Compose local, stack completo",
        "pausa_entre_ejecuciones_s": args.pausa,
        **commit_actual(),
    }
    corridas = []
    with sync_playwright() as playwright:
        navegador = playwright.chromium.launch()
        for prueba in PRUEBAS:
            if elegidas and prueba.id not in elegidas:
                continue
            for vp in prueba.viewports:
                if vp != "api" and vp not in viewports:
                    continue
                run = f"RUN{siguiente_run(salida):02d}"
                etiqueta = (
                    "no aplica (API o comando)"
                    if vp == "api"
                    else f"{vp} {VIEWPORTS[vp][0]['width']}×{VIEWPORTS[vp][0]['height']}"
                )
                ev = Evidencia(
                    salida / run,
                    prueba.id,
                    run,
                    args.serie,
                    etiqueta,
                    navegador,
                    estado,
                )
                if vp in VIEWPORTS:
                    if corridas:
                        time.sleep(args.pausa)
                    ev.abrir(*VIEWPORTS[vp])
                resultado, motivo = ejecutar(ev, prueba, salida, corridas, password)
                meta = {
                    "prueba": prueba.id,
                    "flujo": prueba.flujo,
                    "requisitos": prueba.requisitos,
                    "criterio": prueba.criterio,
                    "escenario": prueba.escenario,
                    "resultado_esperado": prueba.esperado,
                    "resultado_observado": motivo or resumen(ev.verificaciones),
                    "estado": resultado,
                    "motivo": motivo,
                    "emulacion_movil": vp == "movil",
                    "estado_inicial": str(estado_inicial.relative_to(salida)),
                    **base,
                }
                ev.cerrar(meta)
                fila = {
                    "run": run,
                    "prueba": prueba.id,
                    "viewport": vp,
                    "estado": resultado,
                    "motivo": motivo,
                    "fin": ahora(),
                }
                corridas.append(fila)
                print(f"{run} {prueba.id} {vp:10} {resultado:9} {motivo}", flush=True)
        navegador.close()
    registro = serie / "registro.json"
    previo = json.loads(registro.read_text()) if registro.exists() else []
    registro.write_text(
        json.dumps(previo + corridas, ensure_ascii=False, indent=2) + "\n"
    )
    conteo = {}
    for fila in corridas:
        conteo[fila["estado"]] = conteo.get(fila["estado"], 0) + 1
    print(json.dumps(conteo, ensure_ascii=False))


if __name__ == "__main__":
    main()
