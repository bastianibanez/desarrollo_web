"""Consulta de solo lectura a la base de un servicio, para verificar persistencia.

Uso:
    python scripts/e3/persistencia.py orders "SELECT id, estado FROM ordenes WHERE id=?" 3
    python scripts/e3/persistencia.py inventory "SELECT nombre, stock FROM productos" --salida RUN05/persistencia.json

La base se abre con `mode=ro`: la consulta no puede modificar datos.
Imprime JSON con la fecha y hora, el servicio, la consulta y las filas.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from comun import SERVICIOS_CON_BASE, consultar_base


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("servicio", choices=SERVICIOS_CON_BASE)
    parser.add_argument("consulta")
    parser.add_argument("parametros", nargs="*")
    parser.add_argument(
        "--salida", type=Path, help="Archivo JSON donde guardar el resultado"
    )
    args = parser.parse_args()

    resultado = {
        "fecha_hora": datetime.now().astimezone().isoformat(timespec="seconds"),
        "servicio": args.servicio,
        "consulta": args.consulta,
        "parametros": args.parametros,
        "filas": consultar_base(args.servicio, args.consulta, args.parametros),
    }
    texto = json.dumps(resultado, ensure_ascii=False, indent=2)
    if args.salida:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(texto + "\n")
    print(texto)


if __name__ == "__main__":
    main()
