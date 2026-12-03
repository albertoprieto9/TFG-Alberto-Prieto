"""Genera una jerarquía y una vista de propiedades a partir de OWL y CSV."""

from argparse import Namespace
from collections import Counter, defaultdict
from dataclasses import dataclass
from html import escape
from pathlib import Path
import csv
import os
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET

from rdflib import BNode, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from inspeccionar_entradas import crear_argumentos
from modelos_drawio import PALETA, Pagina, cargar, expresion, nombre


LADOS = ("gold", "pred")
ANCHO_CLASE = 180
ALTO_CLASE = 64
PASO_FILA = 112
PASO_EXPRESION = 85
MAX_HOJAS_ANIDADAS = 4
CLASES_POR_FILA = 5
MAX_CLASES_GRUPO = CLASES_POR_FILA * 2
AVISO_EXPRESION_RESUMIDA = "Vista resumida · expresión demasiado extensa o compleja para dibujar."
PASILLOS = (282, 1115)
ZONAS_JERARQUIA = ((155, 1), (700, 4), (1245, 1))
PASO_COLUMNA = 200
ANCHO_JERARQUIA = 1320
CABECERAS_JERARQUIA = (
    ("Gold · Sin pareja unívoca", "gold"),
    ("Parejas del CSV", "neutro"),
    ("Pred · Sin pareja unívoca", "pred"),
)
CUANTIFICADORES = ((OWL.someValuesFrom, "some"), (OWL.allValuesFrom, "all"))
OPERADORES = ((OWL.unionOf, "⨆"), (OWL.intersectionOf, "⨅"))
PUNTAS = {
    "propiedad": ("classic", "1"),
    "subclase": ("block", "0"),
    "pareja": ("none", "0"),
    "axioma": ("open", "0"),
    "equivalencia": ("open", "0"),
    "restriccion": ("classic", "1"),
    "miembro": ("diamondThin", "0"),
}
COLORES_SUBCLASE = {"pred": "#5CA5E0", "par": "#124425"}


class Vista(Pagina):
    """Añade conectores con puntos de paso a las figuras existentes."""

    def __init__(self, documento, identificador, titulo):
        super().__init__(documento, identificador, titulo)
        modelo = documento[-1].find("mxGraphModel")
        modelo.set("background", "#FFFFFF")

    def texto(self, texto, x, y, ancho, alto=28, tam=14, fuerte=False):
        return self.caja(texto, x, y, ancho, alto, tam=tam, fuerte=fuerte)

    def figura(self, texto, x, y, ancho, alto, *, tono, forma="", ayuda=None):
        identificador = self.caja(texto, x, y, ancho, alto, tono=tono, ayuda=ayuda)
        figura = self.raiz[-1]
        if figura.tag == "object":
            figura = figura.find("mxCell")
        estilos = "align=center;spacingLeft=0;"
        if forma:
            estilos += f"{forma};"
        figura.set("style", figura.get("style") + estilos)
        return identificador

    def flecha(self, origen, destino, lado, *, etiqueta="", tipo="propiedad",
               puertos=(1, .5, 0, .5), puntos=(), desplazamiento=(0, -12)):
        salida_x, salida_y, entrada_x, entrada_y = puertos
        punta, relleno = PUNTAS[tipo]
        color = "#64748B" if lado is None else PALETA[lado][1]
        if tipo == "subclase":
            color = COLORES_SUBCLASE.get(lado, color)
        estilo = (
            "edgeStyle=segmentEdgeStyle;rounded=0;html=1;"
            f"strokeColor={color};strokeWidth=1.6;endArrow={punta};"
            f"endFill={relleno};exitX={salida_x};exitY={salida_y};"
            f"entryX={entrada_x};entryY={entrada_y};fontSize=13;"
            "fontColor=#173F68;labelBackgroundColor=#FFFFFF;"
        )
        if tipo not in ("propiedad", "subclase"):
            estilo += "dashed=1;dashPattern=5 4;"
        if tipo == "equivalencia":
            estilo += "startArrow=open;startFill=0;"
        celda = ET.SubElement(
            self.raiz, "mxCell", id=self.siguiente(), parent="1", edge="1",
            source=origen, target=destino, value=escape(etiqueta), style=estilo,
        )
        geometria = ET.SubElement(celda, "mxGeometry", relative="1", **{"as": "geometry"})
        if puntos:
            recorrido = ET.SubElement(geometria, "Array", **{"as": "points"})
            for x, y in puntos:
                ET.SubElement(recorrido, "mxPoint", x=str(x), y=str(y))
        if etiqueta:
            x, y = desplazamiento
            ET.SubElement(geometria, "mxPoint", x=str(x), y=str(y), **{"as": "offset"})
        return celda


def extremos_nombrados(entidad):
    return (
        entidad.tipo == "objeto"
        and len(entidad.dominio) == len(entidad.rango) == 1
        and isinstance(entidad.dominio[0], URIRef)
        and isinstance(entidad.rango[0], URIRef)
    )


def describir_extremo(grafo, valores):
    if not valores:
        return "sin declaración explícita"
    # Varios axiomas de dominio o rango se aplican conjuntamente.
    return " y ".join(expresion(grafo, valor) for valor in valores)


def resumen_propiedad(grafo, entidad):
    etiqueta = nombre(entidad.iri)
    if entidad.tipo == "datos":
        etiqueta += " · atributo"
    return (
        f"{etiqueta}\n"
        f"Dominio: {describir_extremo(grafo, entidad.dominio)}\n"
        f"Rango: {describir_extremo(grafo, entidad.rango)}"
    )


def bloque_texto(vista, texto, x, y, ancho, tono=None):
    lineas = []
    for parrafo in texto.splitlines():
        lineas.extend(textwrap.wrap(parrafo, width=max(20, int(ancho / 7.3))) or [""])
    alto = max(44, len(lineas) * 19 + 18)
    vista.caja("\n".join(lineas), x, y, ancho, alto, tono=tono, tam=13)
    return alto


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
        return vista.figura(nombre(iri), x + (ancho - ancho_caja) / 2, y,
                            ancho_caja, 42, tono=lado, ayuda=str(iri))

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
                     puertos=(.5, 1, .5, 0), desplazamiento=(0, 0))
        cursor += espacio
    return caja


def niveles_subclases(nodos, aristas):
    """Sitúa las superclases primero. Los ciclos se muestran en un nivel final."""
    padres = {nodo: set() for nodo in nodos}
    for hijo, padre in aristas:
        padres[hijo].add(padre)
    orden = lambda nodo: tuple((lado, nombre(iri).casefold(), str(iri)) for lado, iri in nodo)
    pendientes = set(nodos)
    while pendientes:
        nivel = {nodo for nodo in pendientes if not padres[nodo] & pendientes}
        if not nivel:
            yield sorted(pendientes, key=orden)
            return
        yield sorted(nivel, key=orden)
        pendientes.difference_update(nivel)


def ramas_jerarquia(aristas):
    """Encuentra los grupos que pueden colocarse sin conexiones entre ellos."""
    vecinos = defaultdict(set)
    for hijo, padre in aristas:
        vecinos[hijo].add(padre)
        vecinos[padre].add(hijo)
    pendientes = set(vecinos)
    for nodo in sorted(pendientes, key=lambda n: (nombre(n[0][1]).casefold(), n)):
        if nodo not in pendientes:
            continue
        rama = {nodo}
        frontera = [nodo]
        pendientes.remove(nodo)
        while frontera:
            nuevos = vecinos[frontera.pop()] & pendientes
            pendientes.difference_update(nuevos)
            rama.update(nuevos)
            frontera.extend(nuevos)
        yield rama


def zona_clase(nodo):
    if len(nodo) == 2:
        return 1
    return nodo[0][0] * 2


def colocar_rama(vista, niveles, figuras, posiciones, y, zonas=ZONAS_JERARQUIA):
    for nivel in niveles:
        grupos = [[], [], []]
        for nodo in nivel:
            grupos[zona_clase(nodo)].append(nodo)
        filas = 1
        for nodos, (centro, por_fila) in zip(grupos, zonas):
            if not nodos:
                continue
            for n in range(0, len(nodos), por_fila):
                fila = nodos[n:n + por_fila]
                for j, nodo in enumerate(fila):
                    x = centro + (j - (len(fila) - 1) / 2) * PASO_COLUMNA
                    alto_y = y + n // por_fila * PASO_FILA
                    texto = "\n".join(f"{LADOS[i]}:{nombre(iri)}" for i, iri in nodo)
                    tono = "neutro" if len(nodo) == 2 else LADOS[nodo[0][0]]
                    forma = "fillColor=#FFF1DC;gradientColor=#D5E9FF;gradientDirection=east" if len(nodo) == 2 else ""
                    ayuda = "\n".join(str(iri) for _, iri in nodo)
                    figuras[nodo] = vista.figura(texto, x - ANCHO_CLASE / 2, alto_y,
                                                 ANCHO_CLASE, ALTO_CLASE, tono=tono, forma=forma, ayuda=ayuda)
                    posiciones[nodo] = (x, alto_y)
            filas = max(filas, (len(nodos) + por_fila - 1) // por_fila)
        y += filas * PASO_FILA
    return y


def zonas_compactas(x, capacidades):
    """Calcula las columnas activas y reserva pasillos dentro del bloque."""
    zonas = []
    cursor = x + 20
    izquierda, derecha = x + 10, None
    for indice, capacidad in enumerate(capacidades):
        if not capacidad:
            zonas.append((cursor, 0))
            continue
        ancho = capacidad * PASO_COLUMNA
        zonas.append((cursor + ancho / 2, capacidad))
        if indice == 0 and any(capacidades[1:]):
            izquierda = cursor + ancho + 15
        if indice == 2 and any(capacidades[:2]):
            derecha = cursor - 15
        cursor += ancho + 30
    borde = cursor - 10
    return zonas, (izquierda, derecha if derecha is not None else borde - 10), borde - x


def colocar_ramas_en_zonas(vista, ramas, aristas, figuras, posiciones, y, zonas):
    """Comparte filas entre ramas, reservando sus columnas dentro de cada zona."""
    usadas = [0, 0, 0]
    fondo_fila = y
    for rama in ramas:
        aristas_rama = [arista for arista in aristas if arista[0] in rama]
        niveles = list(niveles_subclases(rama, aristas_rama))
        necesarias = [0, 0, 0]
        for nivel in niveles:
            conteo = Counter(map(zona_clase, nivel))
            for i, (_, capacidad) in enumerate(zonas):
                necesarias[i] = max(necesarias[i], min(conteo[i], capacidad))
        if any(usadas[i] + necesarias[i] > capacidad for i, (_, capacidad) in enumerate(zonas)):
            y = fondo_fila + 20
            usadas = [0, 0, 0]
        zonas_rama = []
        for i, (centro, capacidad) in enumerate(zonas):
            inicio = centro - capacidad * PASO_COLUMNA / 2
            centro_rama = inicio + (usadas[i] + necesarias[i] / 2) * PASO_COLUMNA
            zonas_rama.append((centro_rama, necesarias[i]))
            usadas[i] += necesarias[i]
        fondo = colocar_rama(vista, niveles, figuras, posiciones, y, zonas_rama)
        fondo_fila = max(fondo_fila, fondo)
    return fondo_fila


def colocar_aisladas(vista, aisladas, figuras, posiciones, y, zonas=None):
    cantidades = Counter(map(zona_clase, aisladas))
    if zonas is None:
        capacidades = [int(cantidades[i] > 0) for i in range(3)]
        for _ in range(6 - sum(capacidades)):
            zona = max(range(3), key=lambda i: cantidades[i] / (capacidades[i] or 1))
            if cantidades[zona] <= capacidades[zona]:
                break
            capacidades[zona] += 1
        zonas, _, _ = zonas_compactas(40, capacidades)
    vista.texto("Clases sin enlaces en esta vista", 40, y, ANCHO_JERARQUIA, 34, 19, True)
    for i, ((centro, capacidad), (etiqueta, tono)) in enumerate(zip(zonas, CABECERAS_JERARQUIA)):
        if cantidades[i]:
            ancho = capacidad * PASO_COLUMNA
            vista.caja(etiqueta, centro - ancho / 2 + 10, y + 43, ancho - 20, 35,
                       tono=tono, fuerte=True)
    return colocar_rama(vista, niveles_subclases(aisladas, ()), figuras, posiciones, y + 92, zonas)


def dibujar_subclases(vista, aristas, figuras, posiciones, pasillos=PASILLOS, en_paralelo=False):
    def acceso_lateral_libre(nodo, pasillo):
        x_nodo, y_nodo = posiciones[nodo]
        izquierda, derecha = sorted((pasillo, x_nodo))
        return not any(otro != nodo and y == y_nodo and izquierda < x < derecha
                       for otro, (x, y) in posiciones.items())

    grupos_carril = defaultdict(list)
    for hijo, padre in aristas:
        x_hijo, y_hijo = posiciones[hijo]
        x_padre, y_padre = posiciones[padre]
        if en_paralelo and y_hijo - y_padre == PASO_FILA and zona_clase(hijo) != zona_clase(padre):
            clave = y_padre, y_hijo
            direccion = 1 if x_hijo < x_padre else -1
            grupos_carril[clave].append((direccion * x_hijo, direccion * x_padre, hijo, padre))
    carriles = {}
    for (y_padre, y_hijo), grupo in grupos_carril.items():
        espacio = y_hijo - y_padre - ALTO_CLASE
        for i, (_, _, hijo, padre) in enumerate(sorted(grupo), start=1):
            carriles[hijo, padre] = y_padre + ALTO_CLASE + espacio * i / (len(grupo) + 1)

    laterales = {}
    for hijo, padre in aristas:
        if (hijo, padre) in carriles or len(hijo) != 1 or len(padre) != 2:
            continue
        lado = hijo[0][0]
        pasillo = pasillos[lado]
        if acceso_lateral_libre(hijo, pasillo) and acceso_lateral_libre(padre, pasillo):
            laterales[hijo, padre] = lado
    entradas = defaultdict(list)
    for hijo, padre in aristas:
        if (hijo, padre) not in laterales and posiciones[hijo][1] > posiciones[padre][1]:
            entradas[padre].append(hijo)
    puertos_entrada = {}
    for padre, hijos in entradas.items():
        for n, hijo in enumerate(sorted(hijos, key=lambda nodo: (posiciones[nodo], nodo)), start=1):
            puertos_entrada[hijo, padre] = .15 + .7 * n / (len(hijos) + 1)

    for (hijo, padre), lados in sorted(aristas.items()):
        tono = "par" if len(lados) == 2 else LADOS[next(iter(lados))]
        x_hijo, y_hijo = posiciones[hijo]
        x_padre, y_padre = posiciones[padre]
        entrada = puertos_entrada.get((hijo, padre), .5)
        if (hijo, padre) in carriles:
            carril = carriles[hijo, padre]
            destino_x = x_padre + ANCHO_CLASE * (entrada - .5)
            puertos = (.5, 0, entrada, 1)
            puntos = ((x_hijo, carril), (destino_x, carril))
        elif (hijo, padre) in laterales:
            lado = laterales[hijo, padre]
            pasillo = pasillos[lado]
            puertos = (1 - lado, .5, lado, .5)
            puntos = ((pasillo, y_hijo + ALTO_CLASE / 2), (pasillo, y_padre + ALTO_CLASE / 2))
        elif hijo == padre:
            puertos = (.72, 0, .28, 0)
            puntos = ((x_hijo + 40, y_hijo - 25), (x_hijo - 40, y_hijo - 25))
        elif y_hijo == y_padre:
            puertos = (.5, 0, .5, 0)
            puntos = ((x_hijo, y_hijo - 20), (x_padre, y_padre - 20))
        else:
            asciende = y_hijo > y_padre
            destino_x = x_padre + ANCHO_CLASE * (entrada - .5)
            salida_y = y_hijo - 22 if asciende else y_hijo + ALTO_CLASE + 22
            entrada_y = y_padre + ALTO_CLASE + 9 + 20 * entrada if asciende else y_padre - 23
            puertos = (.5, int(not asciende), entrada, int(asciende))
            if abs(y_hijo - y_padre) <= PASO_FILA:
                puntos = ((x_hijo, entrada_y), (destino_x, entrada_y))
            else:
                pasillo = min(pasillos, key=lambda x: abs(x - x_hijo) + abs(x - x_padre))
                puntos = ((x_hijo, salida_y), (pasillo, salida_y),
                          (pasillo, entrada_y), (destino_x, entrada_y))
        vista.flecha(figuras[hijo], figuras[padre], tono, tipo="subclase", puertos=puertos, puntos=puntos)


def dibujar_jerarquia(documento, grafos, clases, avisos):
    vista = Vista(documento, "jerarquia", "Jerarquía de clases")
    vista.texto("Jerarquía de clases", 40, 20, 1280, 42, 27, True)
    vista.caja("Ver axiomas de clase ↗", 1130, 25, 230, 34, tono="neutro", enlace="axiomas")

    parejas = [fila for fila in clases if fila.gold and fila.pred
               and OWL.Thing not in (fila.gold.iri, fila.pred.iri)]
    frecuencias = Counter((i, entidad.iri) for fila in parejas
                           for i, entidad in enumerate((fila.gold, fila.pred)))
    identidades = {}
    for fila in parejas:
        par = ((0, fila.gold.iri), (1, fila.pred.iri))
        if all(frecuencias[entrada] == 1 for entrada in par):
            for entrada in par:
                identidades[entrada] = par

    for fila in clases:
        for i, entidad in enumerate((fila.gold, fila.pred)):
            if entidad and entidad.iri != OWL.Thing:
                entrada = (i, entidad.iri)
                identidades.setdefault(entrada, (entrada,))

    aristas = defaultdict(set)
    for i, grafo in enumerate(grafos):
        for hijo, padre in grafo.subject_objects(RDFS.subClassOf):
            if not isinstance(hijo, URIRef) or not isinstance(padre, URIRef) or OWL.Thing in (hijo, padre):
                continue
            origen = identidades.setdefault((i, hijo), ((i, hijo),))
            destino = identidades.setdefault((i, padre), ((i, padre),))
            aristas[origen, destino].add(i)

    enlaces_csv = []
    for fila in parejas:
        gold = identidades[0, fila.gold.iri]
        pred = identidades[1, fila.pred.iri]
        if gold != pred:
            enlaces_csv.append((gold, pred))
    conexiones = (*aristas, *enlaces_csv)
    ramas = list(ramas_jerarquia(conexiones))
    conectadas = {nodo for enlace in conexiones for nodo in enlace}
    aisladas = set(identidades.values()) - conectadas
    en_paralelo = len(ramas) > 2

    figuras, posiciones = {}, {}
    y = 220
    if en_paralelo:
        zonas, pasillos, _ = zonas_compactas(40, (3, 3, 2))
        vista.texto("Parejas del CSV en el centro · Ramas independientes en paralelo",
                    40, 67, ANCHO_JERARQUIA)
        cabeceras = [(centro - capacidad * PASO_COLUMNA / 2, capacidad * PASO_COLUMNA)
                     for centro, capacidad in zonas]
    else:
        zonas, pasillos = ZONAS_JERARQUIA, PASILLOS
        vista.texto("Parejas del CSV en el centro · Flechas desde la subclase hasta su superclase",
                    40, 67, ANCHO_JERARQUIA)
        cabeceras = ((40, 230), (300, 800), (1130, 230))
    if ramas:
        vista.texto("Clases con enlaces", 40, 105, ANCHO_JERARQUIA, 34, 19, True)
        for (x, ancho), (etiqueta, tono) in zip(cabeceras, CABECERAS_JERARQUIA):
            vista.caja(etiqueta, x, 150, ancho, 38, tono=tono, fuerte=True)
    else:
        y = 108

    if en_paralelo:
        y = colocar_ramas_en_zonas(vista, ramas, aristas, figuras, posiciones, y, zonas)
    else:
        for rama in ramas:
            aristas_rama = (arista for arista in aristas if arista[0] in rama)
            y = colocar_rama(vista, niveles_subclases(rama, aristas_rama), figuras, posiciones, y)
    dibujar_subclases(vista, aristas, figuras, posiciones, pasillos, en_paralelo)

    if aisladas:
        if en_paralelo or len(aisladas) > 8 or not ramas:
            y = colocar_aisladas(vista, aisladas, figuras, posiciones, y + 12,
                                 zonas if en_paralelo else None)
        else:
            vista.texto("Clases sin enlaces en esta vista", 40, y + 12, ANCHO_JERARQUIA, 34, 19, True)
            y = colocar_rama(vista, niveles_subclases(aisladas, ()), figuras, posiciones, y + 52)
    for gold, pred in enlaces_csv:
        vista.flecha(figuras[gold], figuras[pred], None, tipo="pareja")

    vista.texto("Subclases · Naranja: Gold · Azul: Pred · Verde oscuro: ambos. Línea gris discontinua: pareja múltiple del CSV.",
                40, y, 1320)
    if avisos:
        bloque_texto(vista, "Revisar correspondencias\n" + "\n".join(avisos), 1390, 110, 410)


def dibujar_axiomas(documento, grafos):
    vista = Vista(documento, "axiomas", "Axiomas de clase")
    vista.texto("Axiomas de clase", 40, 20, 1000, 42, 27, True)
    vista.caja("Volver a la jerarquía ↗", 1130, 25, 225, 34, tono="neutro", enlace="jerarquia")
    vista.texto("Restricciones y expresiones de clase declaradas en cada OWL", 40, 67, 1000)
    for grafo, lado, x in zip(grafos, LADOS, (40, 715)):
        vista.caja("Gold" if lado == "gold" else "Pred", x, 105, 640, 36, tono=lado, fuerte=True)
        y = 159
        axiomas = set()
        for predicado in (RDFS.subClassOf, OWL.equivalentClass):
            for sujeto, valor in grafo.subject_objects(predicado):
                if predicado == OWL.equivalentClass and isinstance(sujeto, BNode) and isinstance(valor, URIRef):
                    sujeto, valor = valor, sujeto
                if not isinstance(sujeto, URIRef) or not isinstance(valor, BNode):
                    continue
                axiomas.add((sujeto, predicado, valor))
        for sujeto, predicado, valor in sorted(
            axiomas, key=lambda item: (str(item[0]), str(item[1]), expresion(grafo, item[2]))
        ):
            leida = leer_expresion(grafo, valor)
            etiqueta = "owl:equivalentClass" if predicado == OWL.equivalentClass else "rdfs:subClassOf"
            if leida is None:
                texto = f"{nombre(sujeto)} · {etiqueta}\n{expresion(grafo, valor)}\n{AVISO_EXPRESION_RESUMIDA}"
                y += bloque_texto(vista, texto, x, y, 640, lado) + 18
                continue
            clase = vista.figura(nombre(sujeto), x + 230, y, 180, 42, tono=lado, ayuda=str(sujeto))
            detalle = dibujar_expresion(vista, leida, lado, x, y + PASO_EXPRESION, 640)
            vista.flecha(clase, detalle, lado, etiqueta=f"<<{etiqueta}>>",
                         tipo="equivalencia" if predicado == OWL.equivalentClass else "axioma",
                         puertos=(.5, 1, .5, 0), desplazamiento=(0, 0))
            y += PASO_EXPRESION * (leida.niveles() + 1) + 20


def grupo_dominio(fila):
    """Prefiere el dominio nombrado de Pred y, después, el de Gold."""
    for lado, entidad in (("Pred", fila.pred), ("Gold", fila.gold)):
        if entidad and len(entidad.dominio) == 1 and isinstance(entidad.dominio[0], URIRef):
            return lado, entidad.dominio[0]
    return "Sin un único dominio nombrado", None


def dibujar_por_dominios(documento, grafos, propiedades, avisos):
    vista = Vista(documento, "dominios", "Propiedades por dominio")
    vista.texto("Comparación de ontologías · Propiedades por dominio", 40, 20, 1160, 42, 27, True)
    vista.texto("Agrupación por dominio nombrado de Pred; se usa Gold cuando Pred carece de uno único.", 40, 67, 1200)
    vista.caja("Gold · Referencia", 40, 110, 600, 38, tono="gold", fuerte=True)
    vista.caja("Pred · Generada", 680, 110, 600, 38, tono="pred", fuerte=True)
    grupos = defaultdict(list)
    for fila in propiedades:
        grupos[grupo_dominio(fila)].append(fila)
    y = 168
    for (lado, dominio), filas in sorted(grupos.items(), key=lambda par: (par[0][1] is None, par[0][0], str(par[0][1]))):
        titulo = f"Dominio {lado} · {nombre(dominio)}" if dominio else lado
        vista.caja(titulo, 40, y, 1240, 30, tono="neutro", fuerte=True)
        y += 42
        for fila in filas:
            alturas = []
            for indice, (entidad, tono, x) in enumerate(((fila.gold, "gold", 40), (fila.pred, "pred", 680))):
                alturas.append(dibujar_propiedad(vista, grafos[indice], entidad, tono, x, y))
            y += max(alturas)
            if fila.informe:
                dominio_estado, rango_estado = fila.informe
                vista.texto(f"Informe CSV · Dominio {dominio_estado} · Rango {rango_estado}", 40, y, 1240, 25, 12)
                y += 27
            y += 22
        y += 12
    texto = "Cada fila conserva una pareja del CSV o una propiedad sin pareja. Los estados del informe se leen del CSV."
    if avisos:
        texto += "\nRevisar correspondencias\n" + "\n".join(avisos)
    bloque_texto(vista, texto, 40, y, 1240)


def dibujar_propiedad(vista, grafo, entidad, lado, x, y):
    if entidad is None:
        vista.texto("Sin pareja en el CSV", x, y + 20, 600, 32, 13)
        return 75
    if extremos_nombrados(entidad):
        dominio, rango = entidad.dominio[0], entidad.rango[0]
        origen = vista.figura(nombre(dominio), x, y + 26, 150, 42, tono=lado, ayuda=str(dominio))
        destino = vista.figura(nombre(rango), x + 450, y + 26, 150, 42, tono=lado, ayuda=str(rango))
        vista.flecha(origen, destino, lado, etiqueta=nombre(entidad.iri))
        return 82

    if entidad.tipo == "datos" and len(entidad.dominio) == len(entidad.rango) == 1:
        dominio, rango = entidad.dominio[0], entidad.rango[0]
        if isinstance(dominio, URIRef) and isinstance(rango, URIRef):
            vista.figura(nombre(dominio), x + 100, y, 400, 40, tono=lado, ayuda=str(dominio))
            vista.caja(f"{nombre(entidad.iri)}: {nombre(rango)}", x + 100, y + 40, 400, 40,
                       tono=lado, ayuda=str(entidad.iri))
            return 90

    if entidad.tipo == "objeto":
        declaraciones = [(etiqueta, valores) for etiqueta, valores in
                         (("rdfs:domain", entidad.dominio), ("rdfs:range", entidad.rango)) if valores]
        if len(declaraciones) <= 1 and all(len(valores) == 1 for _, valores in declaraciones):
            etiqueta, leida = "", None
            if declaraciones:
                etiqueta, valores = declaraciones[0]
                leida = leer_expresion(grafo, valores[0])
            if leida or not declaraciones:
                propiedad = vista.figura(f"<<owl:ObjectProperty>>\n{nombre(entidad.iri)}",
                                         x + 180, y, 240, 72, tono=lado, forma="rhombus;fontSize=13",
                                         ayuda=str(entidad.iri))
                if leida:
                    destino = dibujar_expresion(vista, leida, lado, x, y + 110, 600)
                    vista.flecha(propiedad, destino, lado, etiqueta=f"<<{etiqueta}>>", tipo="axioma",
                                 puertos=(.5, 1, .5, 0), desplazamiento=(0, 0))
                    alto = 110 + PASO_EXPRESION * leida.niveles()
                    no_declarado = "Dominio" if etiqueta == "rdfs:range" else "Rango"
                    vista.texto(f"{no_declarado} sin declaración explícita", x, y + alto, 600, 27, 13)
                    return alto + 32
                vista.texto("Dominio y rango sin declaración explícita", x, y + 73, 600, 27, 13)
                return 105

    resumen = resumen_propiedad(grafo, entidad)
    if entidad.tipo == "objeto" and any(isinstance(valor, BNode) for valor in entidad.dominio + entidad.rango):
        resumen += f"\n{AVISO_EXPRESION_RESUMIDA}"
    return bloque_texto(vista, resumen, x, y, 600, lado)


def crear_diagrama(grafos, clases, propiedades, avisos):
    """Exporta a draw.io el modelo de comparación producido por cargar."""
    documento = ET.Element("mxfile", host="app.diagrams.net", type="device", compressed="false")
    dibujar_jerarquia(documento, grafos, clases, avisos)
    dibujar_por_dominios(documento, grafos, propiedades, avisos)
    dibujar_axiomas(documento, grafos)
    return documento


def generar(args):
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
    args = Namespace(
        referencia=Path(referencia), generada=Path(generada), clases=Path(clases),
        propiedades=Path(propiedades), dominios_rangos=Path(dominios_rangos),
        formato_referencia=formato_referencia, formato_generada=formato_generada,
    )
    ruta_salida = Path(salida)
    documento, avisos = generar(args)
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
    return ruta_salida, tuple(avisos)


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
    print("Páginas: Jerarquía de clases · Propiedades por dominio · Axiomas de clase")
    for aviso in avisos:
        print(f"AVISO: {aviso}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
