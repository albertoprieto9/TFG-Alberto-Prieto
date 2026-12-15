"""Comando de generación de los diagramas y acceso compatible a la API."""

import csv
import sys
from pathlib import Path

from comparador.argumentos import crear_argumentos
from comparador.exportacion import crear_diagrama, exportar_comparacion, generar

__all__ = ["crear_diagrama", "exportar_comparacion", "generar"]


def main():
    parser = crear_argumentos()
    parser.description = "Genera un draw.io editable con jerarquía, propiedades por dominio y axiomas de clase."
    parser.add_argument("--salida", type=Path,
                        default=Path(__file__).resolve().parent / "salidas" / "modelo_dos_vistas.drawio")
    args = parser.parse_args()
    try:
        salida, avisos = exportar_comparacion(**vars(args))
    except (OSError, ValueError, UnicodeError, csv.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Generado: {salida}")
    print("Páginas: Jerarquía de clases · Propiedades por dominio · Axiomas de clase · Propiedades experimental")
    for aviso in avisos:
        print(f"AVISO: {aviso}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
