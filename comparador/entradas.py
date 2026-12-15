"""Lectura de ontologías locales y validación de los informes CSV."""

import csv
from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph


DATOS_AWO = Path(__file__).resolve().parents[1] / "datos" / "awo"


@dataclass(frozen=True)
class Entradas:
    """Ficheros de una comparación, independientes de la interfaz de usuario."""

    referencia: Path
    generada: Path
    clases: Path
    propiedades: Path
    dominios_rangos: Path
    formato_referencia: str = "xml"
    formato_generada: str = "xml"


def leer_ontologia(ruta: Path, formato: str) -> Graph:
    """Lee un archivo RDF local con el formato indicado, sin cargar imports."""
    if not ruta.is_file():
        raise ValueError(f"No se encuentra la ontología: {ruta}")
    try:
        return Graph().parse(source=ruta, format=formato)
    except Exception as error:
        raise ValueError(
            f"No se puede leer {ruta.name} como {formato}: {error}"
        ) from error


def leer_csv(ruta: Path, columnas_necesarias: tuple[str, ...]) -> list[dict[str, str]]:
    """Conserva las columnas y valores del informe, incluidos los campos vacíos."""
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        cabecera = lector.fieldnames or []
        if len(cabecera) != len(set(cabecera)):
            raise ValueError(f"{ruta.name}: hay columnas duplicadas.")
        faltan = set(columnas_necesarias) - set(cabecera)
        if faltan:
            raise ValueError(f"{ruta.name}: faltan columnas: {', '.join(sorted(faltan))}.")
        filas = []
        for fila in lector:
            if None in fila or any(valor is None for valor in fila.values()):
                raise ValueError(
                    f"{ruta.name}, línea {lector.line_num}: número de campos incorrecto."
                )
            filas.append(fila)
        return filas
