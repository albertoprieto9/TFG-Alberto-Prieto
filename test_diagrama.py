"""Comprueba identidad de figuras y representación de extremos RDF y avisos."""

import csv
import unittest
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS

from inspeccionar_entradas import DATOS_AWO, crear_argumentos, leer_csv, leer_ontologia
from modelo_dos_vistas import crear_diagrama, generar
from modelos_drawio import Entidad, Fila, cargar
from practica_drawio import (
    agregar_clases_pendientes, agregar_dominios_y_rangos,
    crear_documento, dibujar_par_propiedades,
    agregar_propiedades_pendientes, obtener_o_crear_clase,
    obtener_o_crear_propiedad, seleccionar_comparacion,
)


class DiagramaTest(unittest.TestCase):
    def setUp(self):
        self.referencia = leer_ontologia(DATOS_AWO / "awo-referencia.owl", "xml")
        self.generada = leer_ontologia(DATOS_AWO / "awo-generada.owl", "xml")
        pares = leer_csv(DATOS_AWO / "property_best_matching.csv", ("Gold_term", "Pre_term"))
        self.par = next(f for f in pares if f["Gold_term"] == "eaten-by")
        filas = leer_csv(
            DATOS_AWO / "triple_layer3_pairs.csv", ("GoldPredicate", "PredPredicate")
        )
        self.comparacion = seleccionar_comparacion(filas, self.par)
        self.documento, self.raiz = crear_documento()
        self.propiedades_referencia = {}
        self.propiedades_generada = {}

    def dibujar(self):
        clases = {}
        dibujar_par_propiedades(
            self.raiz, self.referencia, self.generada,
            self.propiedades_referencia, self.propiedades_generada,
            self.par, self.comparacion, 0
        )
        agregar_dominios_y_rangos(
            self.raiz, self.generada, self.propiedades_generada, clases,
            "http://www.semanticweb.org/myontology#", "pred", 820
        )
        return clases

    def test_animal_unico_con_dominio_y_rango_separados(self):
        original = dict(self.comparacion)
        clases = self.dibujar()
        self.assertEqual(set(clases), {URIRef("http://www.semanticweb.org/myontology#Animal")})
        celdas = {c.get("id"): c for c in self.raiz.findall("mxCell")}
        dominio = celdas["propiedad-pred-1-dominio-1"]
        rango = celdas["propiedad-pred-1-rango-1"]
        self.assertEqual(dominio.get("source"), rango.get("source"))
        self.assertEqual(dominio.get("target"), rango.get("target"))
        self.assertEqual(celdas[dominio.get("target")].get("value"), "pred:Animal")
        self.assertNotEqual(dominio.get("style"), rango.get("style"))
        self.assertEqual(self.comparacion, original)

    def test_propiedad_ambigua_no_produce_figuras(self):
        otra = URIRef("https://example.org#otraPropiedad")
        self.generada.add((otra, RDF.type, OWL.ObjectProperty))
        self.generada.add((otra, RDFS.label, Literal("is eaten by")))
        with self.assertRaisesRegex(ValueError, "ambiguo"):
            self.dibujar()
        self.assertFalse(any(c.get("vertex") == "1" for c in self.raiz))

    def test_clases_adicionales_filtran_y_no_inventan_correspondencias(self):
        grafo = Graph()
        existente = URIRef("https://example.org#Existente")
        nueva = URIRef("https://example.org#Nueva")
        solo_referenciada = URIRef("https://example.org#SoloReferenciada")
        for recurso in (existente, nueva, BNode(), OWL.Thing):
            grafo.add((recurso, RDF.type, OWL.Class))
        grafo.add((nueva, RDFS.subClassOf, solo_referenciada))
        triples_originales = set(grafo)
        clases = {}
        figura_existente = obtener_o_crear_clase(
            self.raiz, clases, existente, "https://example.org#", "gold", 100, 100
        )
        id_existente = figura_existente["id"]

        agregadas = agregar_clases_pendientes(
            self.raiz, grafo, clases, "https://example.org#", "gold", 100
        )
        self.assertEqual(agregadas, 1)
        self.assertEqual(set(clases), {existente, nueva})
        self.assertEqual(clases[existente], {"id": id_existente, "y": 100})
        self.assertFalse(any(c.get("edge") == "1" for c in self.raiz))
        self.assertEqual(set(grafo), triples_originales)
        self.assertEqual(agregar_clases_pendientes(
            self.raiz, grafo, clases, "https://example.org#", "gold", 100
        ), 0)
        self.assertEqual(len(self.raiz.findall("mxCell[@vertex='1']")), 2)

    def test_rango_con_iri_de_referencia_se_dibuja_en_su_lado(self):
        propiedad = URIRef(
            "http://www.meteck.org/teaching/ontologies/AfricanWildlifeOntology1.owl#eaten-by"
        )
        clase = URIRef("https://example.org#Clase")
        self.referencia.add((propiedad, RDFS.range, clase))
        clases_pred = self.dibujar()
        clases_gold = {}
        avisos = agregar_dominios_y_rangos(
            self.raiz, self.referencia, self.propiedades_referencia, clases_gold,
            "http://www.meteck.org/teaching/ontologies/AfricanWildlifeOntology1.owl#",
            "gold", 100
        )
        self.assertEqual(avisos, [])
        self.assertEqual(set(clases_gold), {clase})
        self.assertNotIn(clase, clases_pred)
        arista = self.raiz.find("mxCell[@id='propiedad-gold-1-rango-1']")
        self.assertEqual(arista.get("target"), clases_gold[clase]["id"])
        self.assertEqual(arista.get("source"), self.propiedades_referencia[propiedad]["id"])

    def test_rango_anonimo_real_se_avisa_sin_figura_o_conexion_inventada(self):
        registro = {}
        agregar_propiedades_pendientes(
            self.raiz, self.referencia, registro,
            "http://www.meteck.org/teaching/ontologies/AfricanWildlifeOntology1.owl#",
            "gold", 60
        )
        clases = {}
        triples_antes = set(self.referencia)
        avisos = agregar_dominios_y_rangos(
            self.raiz, self.referencia, registro, clases,
            "http://www.meteck.org/teaching/ontologies/AfricanWildlifeOntology1.owl#",
            "gold", 100
        )
        self.assertEqual(avisos, [
            "gold:eats — rango: expresión anónima presente; sin desarrollar."
        ])
        self.assertEqual(clases, {})
        self.assertFalse(any(c.get("edge") == "1" for c in self.raiz))
        self.assertEqual(set(self.referencia), triples_antes)

    def test_todas_las_propiedades_generadas_conservan_sus_extremos(self):
        registro = {}
        agregar_propiedades_pendientes(
            self.raiz, self.generada, registro,
            "http://www.semanticweb.org/myontology#", "pred", 460
        )
        clases = {}
        triples_antes = set(self.generada)
        avisos = agregar_dominios_y_rangos(
            self.raiz, self.generada, registro, clases,
            "http://www.semanticweb.org/myontology#", "pred", 820
        )
        etiquetas = {"<<rdfs:domain>>": RDFS.domain, "<<rdfs:range>>": RDFS.range}
        iri_por_id = {figura["id"]: iri for iri, figura in registro.items()}
        iri_por_id.update({figura["id"]: iri for iri, figura in clases.items()})
        aristas = [c for c in self.raiz if c.get("edge") == "1"]
        reales = {
            (iri_por_id[c.get("source")], etiquetas[c.get("value")], iri_por_id[c.get("target")])
            for c in aristas
        }
        esperados = {
            (iri, predicado, valor)
            for iri in registro for predicado in (RDFS.domain, RDFS.range)
            for valor in self.generada.objects(iri, predicado)
        }
        self.assertEqual(avisos, [])
        self.assertEqual(len(aristas), 10)
        self.assertEqual(reales, esperados)
        self.assertEqual(len(reales), len(aristas))
        self.assertEqual(set(self.generada), triples_antes)

    def test_varios_extremos_preservan_iri_y_avisan_anonimos_y_literales(self):
        grafo = Graph()
        propiedad = URIRef("https://example.org#Relacion")
        primera = URIRef("https://example.org#Primera")
        segunda = URIRef("https://example.org#Segunda")
        grafo.add((propiedad, RDFS.domain, primera))
        grafo.add((propiedad, RDFS.domain, segunda))
        grafo.add((propiedad, RDFS.range, primera))
        grafo.add((propiedad, RDFS.range, BNode()))
        grafo.add((propiedad, RDFS.range, Literal("valor incorrecto")))
        registro = {}
        obtener_o_crear_propiedad(
            self.raiz, registro, propiedad, "https://example.org#", "gold", 60, 900
        )
        clases = {}
        originales = set(grafo)
        avisos = agregar_dominios_y_rangos(
            self.raiz, grafo, registro, clases, "https://example.org#", "gold", 100
        )
        self.assertEqual(set(clases), {primera, segunda})
        self.assertEqual(len([c for c in self.raiz if c.get("edge") == "1"]), 3)
        self.assertEqual(len(avisos), 2)
        self.assertTrue(any("expresión anónima" in aviso for aviso in avisos))
        self.assertTrue(any("valor literal" in aviso for aviso in avisos))
        self.assertEqual(set(grafo), originales)

    def test_propiedades_adicionales_conservan_pares_y_no_dibujan_axiomas(self):
        self.dibujar()
        aristas_antes = [dict(c.attrib) for c in self.raiz if c.get("edge") == "1"]
        registro_antes = dict(self.propiedades_referencia)
        triples_antes = set(self.referencia)
        agregadas = agregar_propiedades_pendientes(
            self.raiz, self.referencia, self.propiedades_referencia,
            "http://www.meteck.org/teaching/ontologies/AfricanWildlifeOntology1.owl#",
            "gold", 60
        )
        self.assertEqual(agregadas, 4)
        self.assertEqual(set(self.propiedades_referencia), set(
            self.referencia.subjects(RDF.type, OWL.ObjectProperty)
        ))
        for iri, figura in registro_antes.items():
            self.assertEqual(self.propiedades_referencia[iri], figura)
        self.assertEqual([dict(c.attrib) for c in self.raiz if c.get("edge") == "1"], aristas_antes)
        self.assertEqual(set(self.referencia), triples_antes)
        self.assertEqual(agregar_propiedades_pendientes(
            self.raiz, self.referencia, self.propiedades_referencia,
            "http://www.meteck.org/teaching/ontologies/AfricanWildlifeOntology1.owl#",
            "gold", 60
        ), 0)

    def test_propiedades_con_misma_etiqueta_conservan_su_iri_y_su_lado(self):
        grafo = Graph()
        primera = URIRef("https://example.org#Primera")
        segunda = URIRef("https://example.org#Segunda")
        for iri in (primera, segunda, BNode()):
            grafo.add((iri, RDF.type, OWL.ObjectProperty))
        grafo.add((primera, RDFS.label, Literal("misma etiqueta")))
        grafo.add((segunda, RDFS.label, Literal("misma etiqueta")))
        grafo.add((URIRef("https://example.org#Instancia"),
                   URIRef("https://example.org#SoloUsada"), primera))
        registro_gold = {}
        self.assertEqual(agregar_propiedades_pendientes(
            self.raiz, grafo, registro_gold, "https://example.org#", "gold", 60
        ), 2)
        self.assertEqual(set(registro_gold), {primera, segunda})
        self.assertNotEqual(registro_gold[primera]["id"], registro_gold[segunda]["id"])
        registro_pred = {}
        figura_pred = obtener_o_crear_propiedad(
            self.raiz, registro_pred, primera, "https://example.org#", "pred", 460, 900
        )
        self.assertNotEqual(figura_pred["id"], registro_gold[primera]["id"])
        self.assertFalse(any(c.get("edge") == "1" for c in self.raiz))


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


class DosVistasTest(unittest.TestCase):
    def test_equivalencias_y_subclases_con_la_misma_propiedad(self):
        grafo = Graph()
        clase, propiedad, destino = [URIRef("https://example.org#" + n) for n in ("A", "P_123", "B")]
        grafo.add((propiedad, RDFS.label, Literal("has clause", lang="en")))
        grafo.add((propiedad, RDFS.label, Literal("tiene cláusula", lang="es")))
        for cuantificador in (OWL.someValuesFrom, OWL.allValuesFrom):
            restriccion = BNode()
            grafo.add((restriccion, RDF.type, OWL.Restriction))
            grafo.add((restriccion, OWL.onProperty, propiedad))
            grafo.add((restriccion, cuantificador, destino))
            grafo.add((clase, RDFS.subClassOf, restriccion))
            # La equivalencia es simétrica y también puede venir escrita al revés.
            if cuantificador == OWL.someValuesFrom:
                grafo.add((clase, OWL.equivalentClass, restriccion))
            else:
                grafo.add((restriccion, OWL.equivalentClass, clase))
        doc = crear_diagrama((Graph(), grafo), [], [], [])
        raiz = doc.find("diagram[@id='axiomas']/mxGraphModel/root")
        clases = {c.get("id"): c.get("label") for c in raiz.findall("object")}
        flechas = raiz.findall("mxCell[@edge='1']")
        self.assertCountEqual([e.get("value") for e in flechas],
                              [f"({a} {q}) pred:P_123" for a in ("sub", "eq") for q in ("some", "all")])
        for e in flechas:
            self.assertEqual((clases[e.get("source")], clases[e.get("target")]), ("A", "B"))
            self.assertIn("dashed=1;", e.get("style"))
            nota, = raiz.findall(f"mxCell[@parent='{e.get('id')}']")
            self.assertEqual(nota.get("value"), "tiene cláusula")

    def test_propiedad_con_codigo_sin_label_conserva_solo_el_codigo(self):
        iri = URIRef("https://example.org#P_123")
        prop = Entidad(iri, "objeto", (OWL.Thing,), (OWL.Thing,))
        for etiqueta in (None, "has clause"):
            grafo = Graph()
            if etiqueta:
                grafo.add((iri, RDFS.label, Literal(etiqueta)))
            doc = crear_diagrama((grafo, Graph()), [], [Fila(prop, None)], [])
            raiz = doc.find("diagram[@id='dominios']/mxGraphModel/root")
            flecha = raiz.find("mxCell[@edge='1'][@value='P_123']")
            notas = raiz.findall(f"mxCell[@parent='{flecha.get('id')}']")
            self.assertEqual([n.get("value") for n in notas], [etiqueta] if etiqueta else [])

    def test_indicadores_de_subclase_siguen_los_axiomas_y_no_las_parejas(self):
        grafos = Graph(), Graph()
        clases = []
        esperados = {}
        for n in range(7):
            par = [Entidad(URIRef(f"https://{lado}.org#C{n}"), "clase") for lado in ("gold", "pred")]
            clases.append(Fila(*par))
            if n:
                # Todas las clases tienen pareja. Cada relación puede tener una procedencia distinta.
                esperados[f"gold:C{n}"] = ((True, False), (False, True), (True, True))[n % 3]
                for i, declarado in enumerate(esperados[f"gold:C{n}"]):
                    if declarado:
                        hijo = (clases[0].gold, clases[0].pred)[i]
                        grafos[i].add((hijo.iri, RDFS.subClassOf, par[i].iri))

        doc = crear_diagrama(grafos, clases, [], [])
        raiz = doc.find("diagram[@id='jerarquia']/mxGraphModel/root")
        por_id = {c.get("id"): c for c in raiz}
        intervalos = []
        for flecha in raiz.findall("mxCell[@edge='1']"):
            self.assertIn("endArrow=block;endFill=0;", flecha.get("style"))
            destino = por_id[flecha.get("target")].get("label").splitlines()[0]
            grupo, = raiz.findall(f"mxCell[@parent='{flecha.get('id')}']")
            geo = grupo.find("mxGeometry")
            self.assertEqual((geo.get("relative"), geo.get("x")), ("1", "-1"))
            cuadros = raiz.findall(f"mxCell[@parent='{grupo.get('id')}']")
            cuadros.sort(key=lambda c: float(c.find("mxGeometry").get("x")))
            self.assertEqual(tuple("fillColor=#FFFFFF;" not in c.get("style") for c in cuadros),
                             esperados.pop(destino))
            origen = por_id[flecha.get("source")].find("mxCell/mxGeometry")
            salida = float(flecha.get("style").split("exitX=")[1].split(";")[0])
            x = salida * float(origen.get("width")) + float(geo.find("mxPoint").get("x"))
            intervalos.append((x, x + float(geo.get("width"))))
        self.assertFalse(esperados)
        intervalos.sort()
        self.assertTrue(all(fin < inicio for (_, fin), (inicio, _) in zip(intervalos, intervalos[1:])))

    def test_correspondencia_multiple_sin_subclase_no_recibe_indicador(self):
        gold = Entidad(URIRef("https://example.org#A"), "clase")
        pares = [Fila(gold, Entidad(URIRef(f"https://example.net#{n}"), "clase")) for n in ("B", "C")]
        doc = crear_diagrama((Graph(), Graph()), pares, [], [])
        raiz = doc.find("diagram[@id='jerarquia']/mxGraphModel/root")
        enlaces = raiz.findall("mxCell[@edge='1']")
        self.assertEqual(len(enlaces), 2)
        for enlace in enlaces:
            self.assertIsNone(raiz.find(f"mxCell[@parent='{enlace.get('id')}']"))

    def propiedad_con_grupos(self, n_dominio, n_rango):
        grafo = Graph()

        def extremo(n, predicado, prefijo):
            if n is None:
                return URIRef(f"https://example.org#{prefijo}")
            nodo, lista = BNode(), BNode()
            Collection(grafo, lista, [URIRef(f"https://example.org#{prefijo}{i}") for i in range(n)])
            grafo.add((nodo, predicado, lista))
            return nodo

        dominio = extremo(n_dominio, OWL.unionOf, "D")
        rango = extremo(n_rango, OWL.intersectionOf, "R")
        entidad = Entidad(URIRef("https://example.org#enlace"), "objeto", (dominio,), (rango,))
        doc = crear_diagrama((grafo, Graph()), [], [Fila(entidad, None)], [])
        return doc.find("diagram[@id='dominios']/mxGraphModel/root")

    def test_una_flecha_entre_las_raices_de_dominio_y_rango(self):
        for dominio, rango in ((2, None), (None, 2), (2, 2), (10, 1)):
            with self.subTest(dominio=dominio, rango=rango):
                raiz = self.propiedad_con_grupos(dominio, rango)
                etiquetas = {c.get("id"): c.get("label", c.get("value")) for c in raiz}
                flechas = raiz.findall("mxCell[@edge='1'][@value='enlace']")
                self.assertEqual(len(flechas), 1)
                self.assertIn("endArrow=classic;", flechas[0].get("style"))
                for atributo, cantidad, prefijo, operador in (
                    ("source", dominio, "D", "⨆"), ("target", rango, "R", "⨅")
                ):
                    nodo = flechas[0].get(atributo)
                    if cantidad is None:
                        self.assertEqual(etiquetas[nodo], prefijo)
                    elif cantidad == 1:
                        self.assertEqual(etiquetas[nodo], prefijo + "0")
                        self.assertIn("Intersección de una clase", etiquetas.values())
                        self.assertNotIn(operador, etiquetas.values())
                    else:
                        self.assertEqual(etiquetas[nodo], operador)
                        ramas = raiz.findall(f"mxCell[@source='{nodo}'][@value='']")
                        self.assertEqual([etiquetas[r.get("target")] for r in ramas],
                                         [f"{prefijo}{i}" for i in range(cantidad)])
                        self.assertTrue(all("endArrow=diamondThin;" in r.get("style") for r in ramas))

    def test_dominio_extenso_con_rango_nombrado_conserva_el_resumen(self):
        raiz = self.propiedad_con_grupos(11, None)
        self.assertIsNone(raiz.find("mxCell[@edge='1']"))
        resumen = next(c.get("value") for c in raiz if "Vista resumida" in c.get("value", ""))
        self.assertIn("Dominio: (D0 o D1", resumen)
        self.assertIn("Rango: R", resumen)

    def test_clase_con_codigo_muestra_la_etiqueta_de_su_ontologia(self):
        codigo = URIRef("https://example.org#SWO_9000050")
        descriptiva = URIRef("https://example.net#SoftwareType")
        sin_etiqueta = URIRef("https://example.org#SWO_0000001")
        gold, pred = Graph(), Graph()
        for texto, idioma in (("software interface", "en"), ("interfaz de software", "es")):
            gold.add((codigo, RDFS.label, Literal(texto, lang=idioma)))
        pred.add((descriptiva, RDFS.label, Literal("software type", lang="en")))
        clases = [Fila(Entidad(codigo, "clase"), Entidad(descriptiva, "clase")),
                  Fila(Entidad(sin_etiqueta, "clase"), None)]
        doc = crear_diagrama((gold, pred), clases, [], [])
        jerarquia = doc.find("diagram[@id='jerarquia']")
        par = jerarquia.find(".//object[@label='gold:SWO_9000050\ninterfaz de software\npred:SoftwareType']")
        self.assertIsNotNone(par)
        self.assertIn(str(codigo), par.get("tooltip"))
        self.assertIn(str(descriptiva), par.get("tooltip"))
        self.assertIsNotNone(jerarquia.find(".//object[@label='gold:SWO_0000001']"))

    def test_pareja_de_clase_independiente_de_la_pareja_de_propiedad(self):
        documento, _ = generar(crear_argumentos().parse_args([]))
        pagina = documento.find("diagram[@id='dominios']")
        celdas = list(pagina.iter("mxCell"))
        flecha = next(celda for celda in celdas if celda.get("value") == "isEatenByAnimal")
        indice = celdas.index(flecha)
        self.assertIn("Propiedad Pred · sin pareja resuelta del CSV",
                      [celda.get("value") for celda in celdas[indice - 3:indice]])
        self.assertEqual([celda.get("value") for celda in celdas[indice + 1:indice + 3]],
                         ["Clase CSV · gold:animal", "Clase CSV · gold:plant"])
        gold = next(i for i, celda in enumerate(celdas) if celda.get("value") == "gold:eaten-by")
        cabecera = celdas[gold:gold + 3]
        self.assertEqual([celda.get("value") for celda in cabecera],
                         ["gold:eaten-by", "↔ Pareja del CSV", "pred:isEatenBy"])
        self.assertEqual(len({celda.find("mxGeometry").get("y") for celda in cabecera}), 1)
        self.assertTrue(all("fillColor=#EEE7FA;" in celda.get("style") for celda in cabecera))

    def test_awo_mantiene_procedencia_y_dibuja_los_axiomas(self):
        documento, avisos = generar(crear_argumentos().parse_args([]))
        self.assertEqual(avisos, [])
        jerarquia, propiedades, axiomas, experimental = documento.findall("diagram")
        self.assertEqual([pagina.get("id") for pagina in documento.findall("diagram")],
                         ["jerarquia", "dominios", "axiomas", "experimental"])
        animales = experimental.findall(".//object[@label='gold:animal\npred:Animal']")
        # La caja se reutiliza dentro del bloque Animal, y reaparece como rango en otros bloques.
        self.assertEqual(len(animales), 3)
        animal = animales[0].get("id")
        planta = experimental.find(".//object[@label='gold:plant\npred:Plant']").get("id")
        self.assertIsNotNone(experimental.find(f".//mxCell[@edge='1'][@source='{animal}'][@target='{animal}']"))
        self.assertIsNotNone(experimental.find(f".//mxCell[@edge='1'][@source='{animal}'][@target='{planta}']"))
        flecha_pred = experimental.find(".//mxCell[@edge='1'][@value='pred:isEatenBy']")
        self.assertEqual(flecha_pred.get("source"), animal)
        self.assertIn("strokeColor=#438BC7;", flecha_pred.get("style"))
        self.assertIsNotNone(experimental.find(".//mxCell[@value='gold:eaten-by ↔ pred:isEatenBy']"))
        self.assertIsNotNone(experimental.find(".//mxCell[@value='Gold no declara dominio ni rango.']"))
        self.assertEqual(len(experimental.findall(".//mxCell[@value='CSV · Dominio fp     Rango fp']")), 2)
        self.assertIsNone(experimental.find(".//mxCell[@edge='1'][@value='gold:eaten-by']"))
        self.assertIsNotNone(jerarquia.find(".//object[@link='data:page/id,axiomas']"))
        self.assertIsNotNone(axiomas.find(".//object[@link='data:page/id,jerarquia']"))
        pareja = next(caja for caja in jerarquia.findall(".//object")
                      if caja.get("label").startswith("gold:PlantParts"))
        self.assertEqual(pareja.get("label"), "gold:PlantParts\npred:PlantPart")

        aristas_clase = jerarquia.findall(".//mxCell[@edge='1']")
        principal = {caja.get("label").split("\n")[0]: caja
                     for caja in jerarquia.findall(".//object")
                     if caja.get("label").startswith("gold:")}
        subclases = [arista for arista in aristas_clase if "endArrow=block;" in arista.get("style")]
        flecha_leon = next(arista for arista in subclases
                           if arista.get("source") == principal["gold:lion"].get("id"))
        self.assertEqual(flecha_leon.get("target"), principal["gold:animal"].get("id"))
        self.assertIn("entryX=0;", flecha_leon.get("style"))
        marca = jerarquia.find(f".//mxCell[@parent='{flecha_leon.get('id')}']/mxGeometry/mxPoint")
        self.assertGreater(float(marca.get("x")), 0)
        leon_y = int(principal["gold:lion"].find("mxCell/mxGeometry").get("y"))
        planta_y = int(principal["gold:plant"].find("mxCell/mxGeometry").get("y"))
        self.assertGreater(planta_y, leon_y)

        self.assertFalse(any(arista.get("value", "").startswith("(sub ") for arista in aristas_clase))
        enlaces_axiomas = axiomas.findall(".//mxCell[@edge='1']")
        etiquetas = {caja.get("id"): caja.get("label") for caja in axiomas.findall(".//object")}
        restricciones = {arista.get("value"): arista for arista in enlaces_axiomas
                         if arista.get("value", "").startswith("(sub ")}
        esperadas = {
            "(sub some) gold:eats": ("CarnivorousPlant", "animal"),
            "(sub some) gold:is-proper-part-of": ("PlantParts", "plant"),
            "(sub all) gold:eats": ("lion", "herbivore"),
        }
        self.assertEqual(set(restricciones), set(esperadas))
        for rotulo, arista in restricciones.items():
            self.assertEqual((etiquetas[arista.get("source")], etiquetas[arista.get("target")]), esperadas[rotulo])
            self.assertIn("dashed=1;", arista.get("style"))
            self.assertIn("endArrow=classic;", arista.get("style"))
            self.assertNotIn("startArrow=", arista.get("style"))
        interseccion = next(arista for arista in enlaces_axiomas
                            if unescape(arista.get("value")) == "<<owl:equivalentClass>>"
                            and etiquetas.get(arista.get("source")) == "Omnivore")
        operador = axiomas.find(f".//mxCell[@id='{interseccion.get('target')}']")
        self.assertEqual(operador.get("value"), "⨅")

        rango = next(arista for arista in propiedades.findall(".//mxCell[@edge='1']")
                     if unescape(arista.get("value")) == "<<rdfs:range>>")
        union = propiedades.find(f".//mxCell[@id='{rango.get('target')}']")
        self.assertEqual(union.get("value"), "⨆")
        ramas = propiedades.findall(f".//mxCell[@source='{union.get('id')}']")
        self.assertEqual(len(ramas), 4)
        self.assertTrue(all("endArrow=diamondThin;" in rama.get("style") for rama in ramas))

    def test_union_simple_distribuye_hasta_diez_clases_y_avisa_si_supera_el_limite(self):
        for cantidad in (5, 10, 11):
            with self.subTest(cantidad=cantidad):
                grafo = Graph()
                clase = URIRef("https://example.org#Resultado")
                union, lista = BNode(), BNode()
                alternativas = [URIRef(f"https://example.org#Clase{n}") for n in range(cantidad)]
                Collection(grafo, lista, alternativas)
                grafo.add((clase, RDFS.subClassOf, union))
                grafo.add((union, OWL.unionOf, lista))
                documento = crear_diagrama((grafo, Graph()), [], [], [])
                pagina = documento.find("diagram[@id='axiomas']")
                operador = pagina.find(".//mxCell[@value='⨆']")
                if cantidad == 11:
                    self.assertIsNone(operador)
                    texto = next(celda.get("value") for celda in pagina.iter("mxCell")
                                 if "Vista resumida" in celda.get("value", ""))
                    self.assertTrue(all(f"Clase{n}" in texto for n in range(10)))
                    self.assertIn("lista incompleta o abreviada", " ".join(texto.split()))
                    continue

                ramas = pagina.findall(f".//mxCell[@source='{operador.get('id')}']")
                destinos = [pagina.find(f".//object[@id='{rama.get('target')}']") for rama in ramas]
                self.assertEqual({destino.get("label") for destino in destinos},
                                 {f"Clase{n}" for n in range(cantidad)})
                filas = {destino.find("mxCell/mxGeometry").get("y") for destino in destinos}
                self.assertEqual(len(filas), 1 if cantidad == 5 else 2)

    def test_experimental_solo_fusiona_flechas_con_extremos_correspondientes(self):
        gold = [URIRef(f"https://example.org#{clase}") for clase in ("A", "B")]
        pred = [URIRef(f"https://example.net#{clase}") for clase in ("A", "B", "C")]
        clases = [Fila(Entidad(g, "clase"), Entidad(p, "clase")) for g, p in zip(gold, pred)]
        for rango in (pred[1], pred[2]):
            with self.subTest(rango=rango):
                original = Entidad(URIRef("https://example.org#p"), "objeto", (gold[0],), (gold[1],))
                generado = Entidad(URIRef("https://example.net#q"), "objeto", (pred[0],), (rango,))
                doc = crear_diagrama((Graph(), Graph()), clases, [Fila(original, generado)], [])
                pagina = doc.find("diagram[@id='experimental']")
                compartidas = [e for e in pagina.findall(".//mxCell[@edge='1']")
                               if "strokeColor=#398553;" in e.get("style")]
                self.assertIsNotNone(pagina.find(".//mxCell[@value='gold:p ↔ pred:q']"))
                flechas = pagina.findall(".//mxCell[@edge='1']")
                self.assertEqual((len(compartidas), len(flechas)), (1, 1) if rango == pred[1] else (0, 2))
                self.assertEqual(len({f.get("source") for f in flechas}), 1)
                self.assertEqual(len({f.get("target") for f in flechas}), len(flechas))
                for f in flechas:
                    grupo = pagina.find(f".//mxCell[@parent='{f.get('id')}']")
                    self.assertEqual(len(pagina.findall(f".//mxCell[@parent='{grupo.get('id')}']")), 2)

    def test_experimental_distingue_sentidos_opuestos_y_rango_compartido(self):
        a, b = [URIRef(f"https://example.org#{n}") for n in "AB"]
        x, y, z = [URIRef(f"https://example.net#{n}") for n in "XYZ"]
        clases = [Fila(Entidad(g, "clase"), Entidad(p, "clase")) for g, p in ((a, x), (b, y))]
        gold = Entidad(URIRef("https://example.org#p"), "objeto", (a,), (b,))
        for dominio, rango in ((y, x), (z, y)):
            with self.subTest(dominio=dominio):
                pred = Entidad(URIRef("https://example.net#q"), "objeto", (dominio,), (rango,))
                doc = crear_diagrama((Graph(), Graph()), clases, [Fila(gold, pred)], [])
                pagina = doc.find("diagram[@id='experimental']")
                g, p = pagina.findall(".//mxCell[@edge='1']")
                self.assertNotEqual(g.get("source"), p.get("source"))
                if dominio == y:
                    self.assertEqual(g.get("target"), p.get("source"))
                    self.assertEqual(g.get("source"), p.get("target"))
                else:
                    self.assertEqual(g.get("target"), p.get("target"))

    def test_experimental_una_union_de_dominio_solo_emite_una_flecha_de_propiedad(self):
        grafo = Graph()
        nodo, lista = BNode(), BNode()
        clases = [URIRef(f"https://example.org#{n}") for n in ("Rule", "Policy", "Asset")]
        Collection(grafo, lista, clases[:2])
        grafo.add((nodo, OWL.unionOf, lista))
        p = Entidad(URIRef("https://example.org#target"), "objeto", (nodo,), (clases[2],))
        doc = crear_diagrama((grafo, Graph()), [], [Fila(p, None)], [])
        pagina = doc.find("diagram[@id='experimental']")
        operador = pagina.find(".//mxCell[@value='⨆']")
        flecha, = pagina.findall(".//mxCell[@edge='1'][@value='gold:target']")
        self.assertEqual(flecha.get("source"), operador.get("id"))
        self.assertEqual(len(pagina.findall(f".//mxCell[@source='{operador.get('id')}'][@value='']")), 2)

    def test_owl_thing_puede_ser_extremo_de_una_propiedad(self):
        clase = URIRef("https://example.org#Clase")
        propiedad = Entidad(URIRef("https://example.org#relacion"), "objeto", (OWL.Thing,), (clase,))
        documento = crear_diagrama((Graph(), Graph()), [], [Fila(propiedad, None)], [])
        pagina = documento.find("diagram[@id='dominios']")
        origen = pagina.find(".//object[@label='owl:Thing']")
        destino = pagina.find(".//object[@label='Clase']")
        flecha = pagina.find(".//mxCell[@edge='1'][@value='relacion']")
        self.assertEqual((flecha.get("source"), flecha.get("target")),
                         (origen.get("id"), destino.get("id")))

    def test_ramas_independientes_y_clases_aisladas_aprovechan_el_ancho(self):
        grafo = Graph()
        filas = []
        for numero in range(4):
            padre = URIRef(f"https://example.org#Padre{numero}")
            hijo = URIRef(f"https://example.org#Hijo{numero}")
            grafo.add((hijo, RDFS.subClassOf, padre))
            pred = URIRef(f"https://example.net#Padre{numero}")
            filas.append(Fila(Entidad(padre, "clase"), Entidad(pred, "clase")))
            filas.append(Fila(Entidad(hijo, "clase"), None))
        filas.extend(Fila(Entidad(URIRef(f"https://example.org#Aislada{n}"), "clase"), None)
                     for n in range(10))
        documento = crear_diagrama((grafo, Graph()), filas, [], [])
        jerarquia = documento.find("./diagram[@id='jerarquia']")
        cajas = [caja for caja in jerarquia.findall(".//object")
                 if caja.get("label", "").startswith(("gold:", "pred:"))]
        posiciones = {caja.get("label").split("\n")[0]: caja.find("mxCell/mxGeometry")
                      for caja in cajas}
        for grupo in ("Padre", "Aislada"):
            primera, segunda = (posiciones[f"gold:{grupo}{n}"] for n in range(2))
            self.assertEqual(primera.get("y"), segunda.get("y"))
            self.assertNotEqual(primera.get("x"), segunda.get("x"))
        self.assertEqual(len(cajas), 18)
        self.assertGreater(float(posiciones["gold:Padre0"].get("x")),
                           float(posiciones["gold:Hijo1"].get("x")))
        primeras_flechas = jerarquia.findall(".//mxCell[@edge='1']")[:3]
        carriles = set()
        for flecha in primeras_flechas:
            self.assertIn("edgeStyle=segmentEdgeStyle;", flecha.get("style"))
            giro, llegada = flecha.findall("mxGeometry/Array/mxPoint")
            self.assertEqual(giro.get("y"), llegada.get("y"))
            carriles.add(giro.get("y"))
        self.assertEqual(len(carriles), 3)


if __name__ == "__main__":
    unittest.main()
