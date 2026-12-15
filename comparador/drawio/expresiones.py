"""Lectura y representación acotada de expresiones OWL y sus resúmenes."""

from dataclasses import dataclass

from rdflib import BNode, URIRef
from rdflib.namespace import OWL, RDF

from comparador.comparacion import nombre
from comparador.drawio.elementos import LADOS


PASO_EXPRESION = 85
MAX_HOJAS_ANIDADAS = 4
CLASES_POR_FILA = 5
MAX_CLASES_GRUPO = CLASES_POR_FILA * 2
AVISO_EXPRESION_RESUMIDA = "Vista resumida · expresión demasiado extensa o compleja para dibujar."
CUANTIFICADORES = ((OWL.someValuesFrom, "some"), (OWL.allValuesFrom, "all"))
OPERADORES = ((OWL.unionOf, "⨆"), (OWL.intersectionOf, "⨅"))


def corto(texto, limite=35):
    return texto if len(texto) <= limite else texto[:limite - 1] + "…"


def expresion(grafo, termino, profundidad=5, presupuesto=None):
    """Resume estructuras RDF explícitas, con límites para listas y anidamiento."""
    if not isinstance(termino, BNode):
        return corto(nombre(termino), 100)
    if presupuesto is None:
        presupuesto = [45]
    if profundidad == 0 or presupuesto[0] <= 0:
        return "[expresión anidada abreviada]"
    presupuesto[0] -= 1

    def hijo(nodo):
        return expresion(grafo, nodo, profundidad - 1, presupuesto)

    for predicado, operador in ((OWL.unionOf, " o "), (OWL.intersectionOf, " y "),
                                (OWL.oneOf, ", ")):
        lista = grafo.value(termino, predicado)
        if lista is None:
            continue
        vistos, miembros = set(), []
        while lista != RDF.nil and lista not in vistos and len(miembros) < 10:
            vistos.add(lista)
            primero = grafo.value(lista, RDF.first)
            if primero is None:
                break
            miembros.append(hijo(primero))
            lista = grafo.value(lista, RDF.rest)
        if lista != RDF.nil:
            miembros.append("[lista incompleta o abreviada]")
        apertura, cierre = ("{", "}") if predicado == OWL.oneOf else ("(", ")")
        return apertura + operador.join(miembros) + cierre

    for predicado in (OWL.complementOf, OWL.datatypeComplementOf):
        complemento = grafo.value(termino, predicado)
        if complemento is not None:
            return "no " + hijo(complemento)

    propiedad = grafo.value(termino, OWL.onProperty)
    if propiedad is not None:
        for predicado, operador in (
            (OWL.someValuesFrom, "some"), (OWL.allValuesFrom, "only"),
            (OWL.hasValue, "value"), (OWL.hasSelf, "Self"),
            (OWL.minCardinality, "min"), (OWL.maxCardinality, "max"),
            (OWL.cardinality, "exactly"), (OWL.minQualifiedCardinality, "min"),
            (OWL.maxQualifiedCardinality, "max"), (OWL.qualifiedCardinality, "exactly"),
        ):
            valor = grafo.value(termino, predicado)
            if valor is not None:
                clase = grafo.value(termino, OWL.onClass)
                if clase is None:
                    clase = grafo.value(termino, OWL.onDataRange)
                calificador = " " + hijo(clase) if clase is not None else ""
                argumento = str(valor) if operador in {"min", "max", "exactly"} else hijo(valor)
                return f"{hijo(propiedad)} {operador} {argumento}{calificador}"
    tipo_dato = grafo.value(termino, OWL.onDatatype)
    if tipo_dato is not None:
        return f"{hijo(tipo_dato)} [facetas de datatype: consultar RDF]"
    predicados = sorted({nombre(p) for p in grafo.predicates(termino) if p != RDF.type})
    return "[expresión anónima: " + (", ".join(predicados[:5]) or "consultar RDF") + "]"


@dataclass(frozen=True)
class Expresion:
    forma: str
    termino: URIRef | None = None
    hijos: tuple["Expresion", ...] = ()

    def hojas(self):
        return sum(hijo.hojas() for hijo in self.hijos) or 1

    def niveles(self):
        if self.dos_filas():
            return 3
        return 1 + max((hijo.niveles() for hijo in self.hijos), default=0)

    def dos_filas(self):
        return len(self.hijos) > CLASES_POR_FILA


def leer_expresion(grafo, nodo, profundidad=5):
    """Lee clases nombradas, uniones, intersecciones y restricciones de objeto."""
    if isinstance(nodo, URIRef):
        return Expresion("clase", nodo)
    if not isinstance(nodo, BNode) or profundidad == 0:
        return None
    for predicado, simbolo in OPERADORES:
        lista = grafo.value(nodo, predicado)
        if lista is None:
            continue
        hijos = []
        while lista != RDF.nil and len(hijos) < MAX_CLASES_GRUPO:
            hijo = leer_expresion(grafo, grafo.value(lista, RDF.first), profundidad - 1)
            lista = grafo.value(lista, RDF.rest)
            if hijo is None or lista is None:
                return None
            hijos.append(hijo)
        if lista == RDF.nil and hijos:
            resultado = Expresion(simbolo, hijos=tuple(hijos))
            if all(hijo.forma == "clase" for hijo in hijos) or resultado.hojas() <= MAX_HOJAS_ANIDADAS:
                return resultado
        return None
    propiedad = grafo.value(nodo, OWL.onProperty)
    if isinstance(propiedad, URIRef) and (propiedad, RDF.type, OWL.DatatypeProperty) not in grafo:
        for predicado, cuantificador in CUANTIFICADORES:
            destino = grafo.value(nodo, predicado)
            if destino is not None:
                hijo = leer_expresion(grafo, destino, profundidad - 1)
                if hijo and hijo.hojas() <= MAX_HOJAS_ANIDADAS:
                    return Expresion(cuantificador, propiedad, (hijo,))
                return None
    return None


def dibujar_expresion(vista, expresion_owl, lado, x, y, ancho):
    """Distribuye una expresión de arriba abajo, reservando espacio por hoja."""
    if expresion_owl.forma == "clase":
        iri = expresion_owl.termino
        ancho_caja = min(158, ancho - 14)
        return vista.figura_clases(((LADOS.index(lado), iri),), x + (ancho - ancho_caja) / 2, y,
                                   ancho_caja, 42, tono=lado)

    es_grupo = expresion_owl.forma in ("⨆", "⨅")
    caja = vista.figura(expresion_owl.forma if es_grupo else "",
                       x + ancho / 2 - 23, y, 46, 42, tono=lado,
                       forma="ellipse;aspect=fixed;fontSize=23" if es_grupo else "")
    if expresion_owl.dos_filas():
        espacio = ancho / CLASES_POR_FILA
        for indice, hijo in enumerate(expresion_owl.hijos):
            fila, columna = divmod(indice, CLASES_POR_FILA)
            izquierda = x + columna * espacio
            destino = dibujar_expresion(vista, hijo, lado, izquierda, y + (fila + 1) * PASO_EXPRESION, espacio)
            puntos = ()
            if fila:
                carril = y + 134 + columna * 5
                puntos = ((izquierda + 3, y + 65), (izquierda + 3, carril),
                          (izquierda + espacio / 2, carril))
            vista.flecha(caja, destino, lado, tipo="miembro", puntos=puntos,
                         puertos=(.5, 1, .5, 0), desplazamiento=(0, 0))
        return caja

    cursor = x
    hojas = expresion_owl.hojas()
    for hijo in expresion_owl.hijos:
        espacio = ancho * hijo.hojas() / hojas
        destino = dibujar_expresion(vista, hijo, lado, cursor, y + PASO_EXPRESION, espacio)
        etiqueta = "" if es_grupo else f"({expresion_owl.forma}) {nombre(expresion_owl.termino)}"
        vista.flecha(caja, destino, lado, etiqueta=etiqueta,
                     tipo="miembro" if es_grupo else "restriccion",
                     puertos=(.5, 1, .5, 0), desplazamiento=(0, 0), propiedad=expresion_owl.termino)
        cursor += espacio
    return caja
