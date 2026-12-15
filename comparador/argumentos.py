"""Opciones de entrada compartidas por los comandos de terminal."""

import argparse
from pathlib import Path

from comparador.entradas import DATOS_AWO


def crear_argumentos() -> argparse.ArgumentParser:
    argumentos = argparse.ArgumentParser(
        description="Lee dos ontologías y tres CSV; por defecto utiliza el ejemplo AWO."
    )
    argumentos.add_argument("--referencia", type=Path, default=DATOS_AWO / "awo-referencia.owl")
    argumentos.add_argument("--generada", type=Path, default=DATOS_AWO / "awo-generada.owl")
    argumentos.add_argument("--clases", type=Path, default=DATOS_AWO / "class_best_matching.csv")
    argumentos.add_argument(
        "--propiedades", type=Path, default=DATOS_AWO / "property_best_matching.csv"
    )
    argumentos.add_argument(
        "--dominios-rangos", type=Path, default=DATOS_AWO / "triple_layer3_pairs.csv"
    )
    argumentos.add_argument("--formato-referencia", choices=("xml", "turtle"), default="xml")
    argumentos.add_argument("--formato-generada", choices=("xml", "turtle"), default="xml")
    return argumentos
