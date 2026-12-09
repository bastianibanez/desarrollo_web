import argparse
import csv
import json
from pathlib import Path

from comun import RAIZ
from pruebas import PRUEBAS

REQUISITOS = {
    "R01": "Identificarse, salir y verificar correo",
    "R02": "Catálogo, ofertas y combos",
    "R03": "Compra con entrega y stock oficial",
    "R04": "Cobro verificado y comprobante",
    "R05": "Historial propio y cancelaciones",
    "R06": "Administración de perfiles e inventario",
    "R07": "Cocina y despacho",
    "R08": "Devolución excepcional",
    "R09": "Reportes por período",
    "R10": "Frontera segura y errores controlados",
    "R11": "Recorrido backend completo",
    "R12": "Correlación sin secretos",
}
FLUJOS = {
    "F00": (
        "acceso.html, confirmar.html, cuenta.html",
        "visitante, cliente, funcionarios",
        "gateway → auth → clients; Vault",
    ),
    "F01": ("index.html", "visitante, cliente", "gateway → GraphQL (G03) → inventory"),
    "F02": (
        "carrito.html",
        "cliente",
        "gateway → orders → inventory, clients; payments ↔ simulador",
    ),
    "F03": (
        "cuenta.html",
        "cliente",
        "gateway → GraphQL (G01, G02) → orders, payments, inventory",
    ),
    "F04": ("panel.html", "despacho", "gateway → GraphQL (G05), orders (S24–S26)"),
    "F05": ("cuenta.html", "cliente", "gateway → orders (S23) → inventory, payments"),
    "F06": ("panel.html", "cajero", "gateway → orders (S28, S31–S33)"),
    "F07": ("panel.html", "administrador", "gateway → clients, inventory, orders"),
    "F08": (
        "panel.html",
        "administrador, dueño",
        "gateway → GraphQL (G06) → orders, payments",
    ),
    "F09": (
        "cuenta.html, panel.html",
        "cliente, administrador",
        "gateway → payments (S37–S42)",
    ),
    "Transversal": ("todas", "todos", "todos los servicios"),
}
ORDEN = {"fallida": 0, "bloqueada": 1, "aprobada": 2}


def leer_series(salida):
    series = []
    for registro in sorted(salida.glob("serie-*/registro.json")):
        corridas = []
        for fila in json.loads(registro.read_text()):
            meta = json.loads((salida / fila["run"] / "meta.json").read_text())
            corridas.append({**fila, "meta": meta})
        if not corridas:
            continue
        primera = corridas[0]["meta"]
        version = f"{primera['commit']}+{(primera.get('huella_cambios_sha256') or 'limpio')[:12]}"
        series.append(
            {
                "serie": registro.parent.name.removeprefix("serie-"),
                "version": version,
                "corridas": corridas,
            }
        )
    return series


def consolidar(corridas):
    por_prueba = {}
    for c in corridas:
        por_prueba.setdefault(c["prueba"], []).append(c)
    resultado = {}
    for prueba, lista in por_prueba.items():
        estados = {c["estado"] for c in lista}
        if estados == {"aprobada"}:
            final = "aprobada"
        elif estados == {"bloqueada"}:
            final = "bloqueada"
        else:
            final = "fallida"
        resultado[prueba] = {
            "estado": final,
            "intermitente": "aprobada" in estados and "fallida" in estados,
            "repeticiones": len(lista),
            "runs": [c["run"] for c in lista],
            "motivo": next((c["motivo"] for c in lista if c["motivo"]), ""),
        }
    return resultado


def requisitos_de(prueba):
    return [r.strip() for r in prueba.requisitos.split(",") if r.strip()]


def pct(n, d):
    return f"{100 * n / d:.1f} %" if d else "no calculable"


def evaluar_version(series_version):
    corridas = [c for s in series_version for c in s["corridas"]]
    consolidado = consolidar(corridas)
    planificadas = [p.id for p in PRUEBAS]
    estado = {
        p: consolidado.get(
            p,
            {
                "estado": "no ejecutada",
                "intermitente": False,
                "repeticiones": 0,
                "runs": [],
                "motivo": "No ejecutada en esta versión",
            },
        )
        for p in planificadas
    }
    por_requisito = {r: [] for r in REQUISITOS}
    for p in PRUEBAS:
        for r in requisitos_de(p):
            por_requisito[r].append(p.id)
    logro = {}
    for r, ids in por_requisito.items():
        estados = [estado[i]["estado"] for i in ids]
        if ids and all(e == "aprobada" for e in estados):
            logro[r] = "demostrado"
        elif "aprobada" in estados:
            logro[r] = "parcialmente demostrado"
        else:
            logro[r] = "no demostrado"
    conteo = {}
    for e in estado.values():
        conteo[e["estado"]] = conteo.get(e["estado"], 0) + 1
    ejecutadas = conteo.get("aprobada", 0) + conteo.get("fallida", 0)
    indicadores = {
        "Cobertura del diseño": (
            sum(1 for ids in por_requisito.values() if ids),
            len(REQUISITOS),
        ),
        "Ejecución del plan": (ejecutadas, len(planificadas)),
        "Aprobación observada": (conteo.get("aprobada", 0), ejecutadas),
        "Logro demostrado": (
            sum(1 for v in logro.values() if v == "demostrado"),
            len(REQUISITOS),
        ),
    }
    return {
        "estado": estado,
        "conteo": conteo,
        "repeticiones": len(corridas),
        "por_estado_repeticiones": {
            k: sum(1 for c in corridas if c["estado"] == k) for k in ORDEN
        },
        "por_requisito": por_requisito,
        "logro": logro,
        "indicadores": indicadores,
    }


def escribir_indice(salida, series):
    lineas = [
        "# Índice de evidencias · Evaluación 3",
        "",
        "Generado por `scripts/e3/resumen.py` desde los `meta.json`. Cada carpeta `RUNnn` es una ejecución de una prueba en un viewport.",
        "",
        "| Serie | Versión | Ejecuciones | Aprobadas | Fallidas | Bloqueadas |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for s in series:
        c = [x["estado"] for x in s["corridas"]]
        lineas.append(
            f"| {s['serie']} | `{s['version']}` | {len(c)} | {c.count('aprobada')} | {c.count('fallida')} | {c.count('bloqueada')} |"
        )
    lineas += [
        "",
        "| Ejecución | Serie | Prueba | Viewport | Estado | Inicio | Fuentes |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in series:
        for c in s["corridas"]:
            m = c["meta"]
            fuentes = ", ".join(f for f in m["fuentes"] if not f.endswith(".png"))
            capturas = sum(1 for f in m["fuentes"] if f.endswith(".png"))
            lineas.append(
                f"| [{c['run']}]({c['run']}/meta.json) | {s['serie']} | {c['prueba']} | {m['viewport']} | {c['estado']} | {m['inicio']} | {capturas} capturas; {fuentes} |"
            )
    (salida / "README.md").write_text("\n".join(lineas) + "\n")


def escribir_indicadores(destino, series, versiones):
    lineas = [
        "# Indicadores y resultados · Evaluación 3",
        "",
        "Generado por `scripts/e3/resumen.py`. Regla de consolidación fijada en el protocolo: una prueba distinta es aprobada solo si todas sus repeticiones de la versión aprueban; si alguna falla, cuenta como fallida (y se marca intermitente si otra aprobó). Las repeticiones (series y viewports) no se suman como pruebas distintas.",
        "",
    ]
    for version, datos in versiones.items():
        nombres = ", ".join(s["serie"] for s in series if s["version"] == version)
        lineas += [f"## Versión `{version}` (series {nombres})", ""]
        r = datos["por_estado_repeticiones"]
        lineas += [
            f"Repeticiones ejecutadas: {datos['repeticiones']} (aprobadas {r['aprobada']}, fallidas {r['fallida']}, bloqueadas {r['bloqueada']}).",
            "",
            "| Pruebas distintas | Cantidad |",
            "| --- | ---: |",
        ]
        for k in ("aprobada", "fallida", "bloqueada", "no ejecutada"):
            lineas.append(f"| {k} | {datos['conteo'].get(k, 0)} |")
        lineas += [
            "",
            "| Indicador | Numerador / denominador | Valor |",
            "| --- | --- | ---: |",
        ]
        for nombre, (n, d) in datos["indicadores"].items():
            lineas.append(f"| {nombre} | {n} / {d} | {pct(n, d)} |")
        lineas += [
            "",
            "| Prueba | Estado consolidado | Repeticiones | Ejecuciones | Observación |",
            "| --- | --- | ---: | --- | --- |",
        ]
        for prueba, e in datos["estado"].items():
            obs = "intermitente" if e["intermitente"] else e["motivo"]
            lineas.append(
                f"| {prueba} | {e['estado']} | {e['repeticiones']} | {', '.join(e['runs'])} | {obs} |"
            )
        lineas += ["", "| Requisito | Pruebas | Resultado |", "| --- | --- | --- |"]
        for req, ids in datos["por_requisito"].items():
            lineas.append(
                f"| {req} {REQUISITOS[req]} | {', '.join(ids) or '—'} | {datos['logro'][req]} |"
            )
        lineas.append("")
    destino.write_text("\n".join(lineas))


def escribir_matriz(destino, datos):
    with destino.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "requisito",
                "nombre",
                "flujo",
                "pantalla",
                "rol",
                "servicios",
                "criterio",
                "prueba",
                "escenario",
                "estado_prueba",
                "ejecuciones",
                "evidencias",
                "conclusion_requisito",
            ]
        )
        for p in PRUEBAS:
            pantalla, rol, servicios = FLUJOS[p.flujo]
            e = datos["estado"][p.id]
            for req in requisitos_de(p):
                w.writerow(
                    [
                        req,
                        REQUISITOS[req],
                        p.flujo,
                        pantalla,
                        rol,
                        servicios,
                        p.criterio,
                        p.id,
                        p.escenario,
                        e["estado"],
                        e["repeticiones"],
                        " ".join(f"docs/evidencias/e3/{r}" for r in e["runs"]),
                        datos["logro"][req],
                    ]
                )


def main():
    parser = argparse.ArgumentParser(
        description="Genera el índice de evidencias, los indicadores y la matriz de trazabilidad."
    )
    parser.add_argument(
        "--salida", type=Path, default=RAIZ / "docs" / "evidencias" / "e3"
    )
    parser.add_argument("--docs", type=Path, default=RAIZ / "docs" / "evaluacion-3")
    args = parser.parse_args()
    series = leer_series(args.salida)
    versiones = {}
    for s in series:
        versiones.setdefault(s["version"], []).append(s)
    evaluadas = {v: evaluar_version(lista) for v, lista in versiones.items()}
    escribir_indice(args.salida, series)
    escribir_indicadores(args.docs / "indicadores.md", series, evaluadas)
    final = list(evaluadas)[-1]
    escribir_matriz(args.docs / "matriz-trazabilidad.csv", evaluadas[final])
    print(
        json.dumps(
            {
                v: {
                    "conteo": d["conteo"],
                    "indicadores": {k: pct(*x) for k, x in d["indicadores"].items()},
                }
                for v, d in evaluadas.items()
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
