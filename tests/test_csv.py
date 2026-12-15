"""Pruebas con variaciones aisladas de los CSV de AWO."""

import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from rdflib import Literal
from rdflib.namespace import OWL, RDF, RDFS

from comparador.argumentos import crear_argumentos
from comparador.comparacion import cargar
from comparador.entradas import leer_ontologia
from comparador.exportacion import crear_diagrama, generar


class CasosCSVTest(unittest.TestCase):
    """Ejecuta cada variación de AWO sobre una copia aislada de un único CSV."""

    def setUp(self):
        temporal = TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.directorio = Path(temporal.name)
        self.args = crear_argumentos().parse_args([])
        _, clases, props, _ = cargar(self.args)
        self.original = self.inventario(clases + props)

    @staticmethod
    def inventario(filas):
        return {(lado, e.iri, e.tipo) for f in filas
                for lado, e in enumerate((f.gold, f.pred)) if e}

    def variar(self, campo, cambio):
        original = getattr(self.args, campo)
        with original.open(encoding="utf-8-sig", newline="") as archivo:
            filas = list(csv.reader(archivo))
        ruta = self.directorio / original.name
        with ruta.open("w", encoding="utf-8", newline="") as archivo:
            csv.writer(archivo).writerows(cambio(filas))
        setattr(self.args, campo, ruta)
        grafos, clases, props, avisos = cargar(self.args)
        self.assertEqual(self.inventario(clases + props), self.original)
        doc = crear_diagrama(grafos, clases, props, avisos)
        return doc, avisos

    def test_pareja_duplicada_no_repite_el_dibujo(self):
        original, _ = generar(self.args)
        doc, avisos = self.variar("clases", lambda filas: filas + [filas[1]])
        self.assertEqual(avisos, [])
        for pagina in ("jerarquia", "experimental"):
            ruta = f"diagram[@id='{pagina}']//mxCell"
            self.assertEqual([c.attrib for c in doc.findall(ruta)], [c.attrib for c in original.findall(ruta)])

    def test_clases_uno_a_varios_y_varios_a_uno(self):
        for gold, pred in (("animal", "Plant"), ("plant", "Animal")):
            with self.subTest(gold=gold, pred=pred):
                self.args = crear_argumentos().parse_args([])
                doc, _ = self.variar("clases", lambda filas: filas + [[gold, pred, "manual", ""]])
                pagina = doc.find("diagram[@id='jerarquia']")
                enlaces = [e for e in pagina.findall(".//mxCell[@edge='1']") if "endArrow=none;" in e.get("style")]
                self.assertEqual(len(enlaces), 3)
                for n in ("gold:animal", "gold:plant", "pred:Animal", "pred:Plant"):
                    self.assertIsNotNone(pagina.find(f".//object[@label='{n}']"))

    def test_cinco_por_cinco_conserva_cada_correspondencia(self):
        gold = ("Omnivore", "animal", "carnivore", "herbivore", "plant")
        pred = ("Omnivore", "Animal", "Carnivore", "Herbivore", "Plant")
        # Cruce sintético para medir la densidad, sin atribuir equivalencia a las clases.
        cruces = [[g, p, "manual", ""] for g in gold for p in pred]
        doc, avisos = self.variar("clases", lambda filas: [
            filas[0], *cruces, ["PlantParts", "PlantPart", "manual", ""]
        ])
        self.assertEqual(avisos, [])
        pagina = doc.find("diagram[@id='jerarquia']")
        nombres = {o.get("id"): o.get("label") for o in pagina.findall(".//object")}
        enlaces = [(nombres[e.get("source")], nombres[e.get("target")])
                   for e in pagina.findall(".//mxCell[@edge='1']")
                   if "endArrow=none;" in e.get("style")]
        self.assertCountEqual(enlaces, [(f"gold:{g}", f"pred:{p}") for g in gold for p in pred])

    def test_nombre_desconocido_avisa_sin_inventar_una_clase(self):
        doc, avisos = self.variar("clases", lambda filas: filas + [["fantasma", "Plant", "manual", ""]])
        self.assertTrue(any("fantasma" in a and "sin resolver" in a for a in avisos))
        self.assertFalse(any("fantasma" in c.get("label", "") for c in doc.iter("object")))

    def test_solo_cabecera_conserva_las_entidades(self):
        for campo in ("clases", "propiedades", "dominios_rangos"):
            with self.subTest(campo=campo):
                self.args = crear_argumentos().parse_args([])
                doc, _ = self.variar(campo, lambda filas: filas[:1])
                exp = doc.find("diagram[@id='experimental']")
                self.assertIsNotNone(exp.find(".//mxCell[@value='pred:isEatenBy']"))
                textos = [e.get("value", "") for e in exp.iter("mxCell")]
                self.assertEqual(sum(" ↔ " in t for t in textos), 0 if campo == "propiedades" else 2)
                self.assertEqual(sum(t.startswith("CSV · Dominio") for t in textos), 2 if campo == "clases" else 0)
                if campo == "clases":
                    self.assertFalse(any("gradientColor=" in c.get("style", "")
                                         for c in exp.findall(".//object/mxCell")))

    def test_propiedad_con_dos_parejas_conserva_las_correspondencias(self):
        doc, _ = self.variar("propiedades", lambda filas: filas + [["is-part-of", "is eaten by", "manual", ""]])
        exp = doc.find("diagram[@id='experimental']")
        self.assertEqual(sum(" ↔ " in e.get("value", "") for e in exp.iter("mxCell")), 3)
        self.assertTrue(any("Correspondencia múltiple" in e.get("value", "") for e in exp.iter("mxCell")))

    def test_etiqueta_y_nombre_local_en_cualquiera_de_los_csv(self):
        for campo, columna in (("propiedades", "Pre_term"), ("dominios_rangos", "PredPredicate")):
            with self.subTest(campo=campo):
                self.args = crear_argumentos().parse_args([])

                def cambiar_nombre(filas):
                    filas[1][filas[0].index(columna)] = "isEatenBy"
                    return filas

                doc, avisos = self.variar(campo, cambiar_nombre)
                self.assertEqual(avisos, [])
                exp = doc.find("diagram[@id='experimental']")
                self.assertEqual(len(exp.findall(".//mxCell[@value='CSV · Dominio fp     Rango fp']")), 2)

    def test_el_orden_de_los_alias_no_cambia_el_informe(self):
        for primero in (True, False):
            with self.subTest(nombre_local_primero=primero):
                self.args = crear_argumentos().parse_args([])

                def duplicar(filas):
                    alias = filas[1].copy()
                    alias[filas[0].index("Pre_term")] = "isEatenBy"
                    filas.insert(1 if primero else 2, alias)
                    return filas

                self.variar("propiedades", duplicar)
                _, _, propiedades, avisos = cargar(self.args)
                self.assertEqual(avisos, [])
                self.assertEqual([p.informe for p in propiedades if p.gold and p.pred],
                                 [("fp", "fp"), ("fp", "fp")])

    def test_informes_identicos_con_tipo_opcional_se_consolidan(self):
        def repetir(filas):
            copia = filas[1].copy()
            copia[filas[0].index("PredPredicate")] = "isEatenBy"
            copia[filas[0].index("PropertyType")] = ""
            return filas + [filas[1], copia]

        doc, avisos = self.variar("dominios_rangos", repetir)
        self.assertEqual(avisos, [])
        exp = doc.find("diagram[@id='experimental']")
        self.assertEqual(len(exp.findall(".//mxCell[@value='CSV · Dominio fp     Rango fp']")), 2)

    def test_sin_columna_de_tipo_asocia_estados_por_iri_y_no_por_posicion(self):
        def invertir(filas):
            cabecera, primera, segunda = filas
            primera[cabecera.index("PredPredicate")] = "isEatenBy"
            primera[cabecera.index("DomainStatus")] = "tp"
            columna = cabecera.index("PropertyType")
            return [fila[:columna] + fila[columna + 1:] for fila in (cabecera, segunda, primera)]

        self.variar("dominios_rangos", invertir)
        _, _, propiedades, avisos = cargar(self.args)
        self.assertEqual(avisos, [])
        estados = {str(f.pred.iri).split("#")[-1]: f.informe for f in propiedades if f.gold and f.pred}
        self.assertEqual(estados, {"isEatenBy": ("tp", "fp"), "isPartOfPlant": ("fp", "fp")})

    def test_informe_desconocido_o_con_tipo_incompatible_avisa(self):
        for columna, valor, motivo in (("PredPredicate", "fantasma", "sin resolver"),
                                       ("PropertyType", "DatatypeProperty", "tipo incompatible")):
            with self.subTest(columna=columna):
                self.args = crear_argumentos().parse_args([])

                def alterar(filas):
                    filas[1][filas[0].index(columna)] = valor
                    return filas

                doc, avisos = self.variar("dominios_rangos", alterar)
                self.assertTrue(any("triple_layer3_pairs.csv" in a and motivo in a for a in avisos))
                exp = doc.find("diagram[@id='experimental']")
                self.assertEqual(len(exp.findall(".//mxCell[@value='Sin evaluación asociada.']")), 1)

    def test_informe_ambiguo_no_elige_una_iri(self):
        grafo = leer_ontologia(self.args.generada, self.args.formato_generada)
        for iri in grafo.subjects(RDF.type, OWL.ObjectProperty):
            grafo.add((iri, RDFS.label, Literal("compartida")))
        self.args.generada = self.directorio / "pred.owl"
        grafo.serialize(destination=self.args.generada, format="xml")

        def cambiar_etiqueta(filas):
            filas[1][filas[0].index("PredPredicate")] = "compartida"
            return filas

        doc, avisos = self.variar("dominios_rangos", cambiar_etiqueta)
        self.assertTrue(any("compartida" in a and "ambiguo" in a for a in avisos))
        exp = doc.find("diagram[@id='experimental']")
        self.assertEqual(len(exp.findall(".//mxCell[@value='Sin evaluación asociada.']")), 1)

    def test_informe_contradictorio_no_elige_un_estado(self):
        def contradecir(filas):
            copia = filas[1].copy()
            copia[filas[0].index("DomainStatus")] = "tp"
            copia[filas[0].index("PredPredicate")] = "isEatenBy"
            return filas + [copia, filas[1]]

        doc, avisos = self.variar("dominios_rangos", contradecir)
        self.assertTrue(any("contradictorios" in a and "eaten-by" in a for a in avisos))
        exp = doc.find("diagram[@id='experimental']")
        self.assertEqual(len(exp.findall(".//mxCell[@value='Sin evaluación asociada.']")), 1)
        self.assertEqual(len(exp.findall(".//mxCell[@value='CSV · Dominio fp     Rango fp']")), 1)

    def test_columna_obligatoria_ausente(self):
        with self.assertRaisesRegex(ValueError, "faltan columnas: Gold_term"):
            self.variar("clases", lambda filas: [["error", *filas[0][1:]], *filas[1:]])
