"""Pruebas de contenido, geometría y procedencia de las vistas."""

import unittest
from html import unescape

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS

from comparador.argumentos import crear_argumentos
from comparador.comparacion import Entidad, Fila
from comparador.exportacion import crear_diagrama, generar


class VistasTest(unittest.TestCase):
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
