"""Importaciones de compatibilidad para los guiones anteriores del TFG."""

from comparador.comparacion import Entidad, Fila, cargar, inventario, nombre
from comparador.drawio.elementos import PALETA, Pagina
from comparador.drawio.expresiones import corto, expresion
from prototipos.libro import Libro, ejecutar, resumen_extremo

__all__ = [
    "Entidad", "Fila", "cargar", "inventario", "nombre", "PALETA", "Pagina",
    "corto", "expresion", "Libro", "ejecutar", "resumen_extremo",
]
