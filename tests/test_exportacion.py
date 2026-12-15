"""Contrato de la función que consumen la terminal y futuras interfaces."""

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from comparador.entradas import DATOS_AWO
from comparador.exportacion import exportar_comparacion


class ExportacionTest(unittest.TestCase):
    def setUp(self):
        temporal = TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.salida = Path(temporal.name) / "salidas" / "comparacion.drawio"
        self.entradas = dict(
            referencia=DATOS_AWO / "awo-referencia.owl",
            generada=DATOS_AWO / "awo-generada.owl",
            clases=DATOS_AWO / "class_best_matching.csv",
            propiedades=DATOS_AWO / "property_best_matching.csv",
            dominios_rangos=DATOS_AWO / "triple_layer3_pairs.csv",
        )

    def test_api_original_y_nueva_exportan_las_cuatro_vistas(self):
        from modelo_dos_vistas import exportar_comparacion as exportar_desde_script

        self.assertIs(exportar_desde_script, exportar_comparacion)
        ruta, avisos = exportar_comparacion(**self.entradas, salida=str(self.salida))
        self.assertEqual((ruta, avisos), (self.salida, ()))
        paginas = ET.parse(ruta).findall("diagram")
        self.assertEqual([p.get("id") for p in paginas],
                         ["jerarquia", "dominios", "axiomas", "experimental"])

    def test_error_de_escritura_conserva_el_archivo_anterior(self):
        self.salida.parent.mkdir()
        self.salida.write_bytes(b"version anterior")
        with patch.object(ET.ElementTree, "write", side_effect=OSError("fallo simulado")):
            with self.assertRaisesRegex(OSError, "fallo simulado"):
                exportar_comparacion(**self.entradas, salida=self.salida)
        self.assertEqual(self.salida.read_bytes(), b"version anterior")
        self.assertEqual(list(self.salida.parent.iterdir()), [self.salida])
