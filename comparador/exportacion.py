"""Genera las cuatro páginas y escribe el archivo draw.io de forma atómica."""

import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from comparador.comparacion import cargar
from comparador.drawio.axiomas import dibujar_axiomas
from comparador.drawio.dominios import dibujar_por_dominios
from comparador.drawio.experimental import VistaBloques
from comparador.drawio.jerarquia import dibujar_jerarquia
from comparador.entradas import Entradas


def crear_diagrama(grafos, clases, propiedades, avisos):
    """Exporta a draw.io el modelo de comparación producido por cargar."""
    documento = ET.Element("mxfile", host="app.diagrams.net", type="device", compressed="false")
    dibujar_jerarquia(documento, grafos, clases, avisos)
    dibujar_por_dominios(documento, grafos, clases, propiedades, avisos)
    dibujar_axiomas(documento, grafos)
    VistaBloques(documento, grafos, clases, propiedades).dibujar(propiedades, avisos)
    return documento


def generar(args):
    """Genera en memoria el documento y los avisos, sin escribir en disco."""
    grafos, clases, propiedades, avisos = cargar(args)
    documento = crear_diagrama(grafos, clases, propiedades, avisos)
    return documento, avisos


def exportar_comparacion(
    referencia: str | Path,
    generada: str | Path,
    clases: str | Path,
    propiedades: str | Path,
    dominios_rangos: str | Path,
    salida: str | Path,
    *,
    formato_referencia: str = "xml",
    formato_generada: str = "xml",
) -> tuple[Path, tuple[str, ...]]:
    """Escribe el diagrama y devuelve su ruta y los avisos de la comparación."""
    entradas = Entradas(
        referencia=Path(referencia),
        generada=Path(generada),
        clases=Path(clases),
        propiedades=Path(propiedades),
        dominios_rangos=Path(dominios_rangos),
        formato_referencia=formato_referencia,
        formato_generada=formato_generada,
    )
    ruta_salida = Path(salida)
    documento, avisos = generar(entradas)
    _guardar_diagrama(documento, ruta_salida)
    return ruta_salida, tuple(avisos)


def _guardar_diagrama(documento: ET.Element, ruta_salida: Path) -> None:
    """Sustituye el destino solo después de escribir el XML completo."""
    ET.indent(documento)
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(dir=ruta_salida.parent, suffix=".tmp", delete=False) as archivo:
            temporal = Path(archivo.name)
            ET.ElementTree(documento).write(archivo, encoding="utf-8", xml_declaration=True)
        os.replace(temporal, ruta_salida)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)
