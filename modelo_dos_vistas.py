"""Genera una jerarquía y una vista de propiedades a partir de OWL y CSV."""

from argparse import Namespace
from collections import Counter, defaultdict
from dataclasses import dataclass
from html import escape
from pathlib import Path
import csv
import os
import re
import sys
import tempfile
import textwrap
import xml.etree.ElementTree as ET

from rdflib import BNode, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from inspeccionar_entradas import crear_argumentos
from modelos_drawio import PALETA, Pagina, cargar, expresion, nombre


LADOS = ("gold", "pred")
ANCHO_CLASE = 180
ALTO_CLASE = 64
PASO_FILA = 156
ESPACIO_INDICADOR = 40
PASO_EXPRESION = 85
MAX_HOJAS_ANIDADAS = 4
CLASES_POR_FILA = 5
MAX_CLASES_GRUPO = CLASES_POR_FILA * 2
AVISO_EXPRESION_RESUMIDA = "Vista resumida · expresión demasiado extensa o compleja para dibujar."
PASILLOS = (290, 1110)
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
COLORES_INDICADOR = {"gold": "#99530B", "pred": "#1466AE", "par": "#124425"}
IDENTIFICADOR_NUMERICO = re.compile(r"(?:[A-Za-z][A-Za-z0-9]*[_-])?\d+")


def etiqueta_recurso(grafo, iri):
    local = nombre(iri)
    if not IDENTIFICADOR_NUMERICO.fullmatch(local):
        return ""
    prioridades = {"es": 0, "en": 1, "": 2}
    candidatas = []
    for valor in grafo.objects(iri, RDFS.label):
        if not isinstance(valor, Literal):
            continue
        texto = " ".join(str(valor).split())
        if texto and texto.casefold() != local.casefold():
            idioma = (valor.language or "").split("-", 1)[0].lower()
            candidatas.append((prioridades.get(idioma, 3), texto.casefold(), texto))
    return min(candidatas)[2] if candidatas else ""


def con_etiqueta(texto, grafo, iri, limite):
    etiqueta = etiqueta_recurso(grafo, iri)
    if len(etiqueta) > limite:
        etiqueta = etiqueta[:limite - 1].rstrip() + "…"
    return f"{texto}\n{etiqueta}" if etiqueta else texto


class Vista(Pagina):
    """Añade conectores con puntos de paso a las figuras existentes."""

    def __init__(self, documento, identificador, titulo, grafos=()):
        super().__init__(documento, identificador, titulo)
        self.grafos = grafos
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

    def figura_clases(self, entradas, x, y, ancho, alto, *, tono, forma="", prefijos=False):
        lineas, ayuda = [], []
        tiene_etiqueta = False
        for i, iri in entradas:
            local = nombre(iri)
            lineas.append(f"{LADOS[i]}:{local}" if prefijos else local)
            etiqueta = etiqueta_recurso(self.grafos[i], iri) if self.grafos else ""
            ayuda.append(str(iri))
            if etiqueta:
                tiene_etiqueta = True
                # Cada nombre ocupa una línea para conservar la altura de los nodos y sus conexiones.
                limite = max(8, int((ancho - 10) / 6.7))
                lineas.append(etiqueta if len(etiqueta) <= limite else etiqueta[:limite - 1].rstrip() + "…")
                ayuda.append(escape(etiqueta))
        if tiene_etiqueta:
            forma = f"{forma};fontSize=12" if forma else "fontSize=12"
        return self.figura("\n".join(lineas), x, y, ancho, alto, tono=tono, forma=forma,
                           ayuda="\n".join(ayuda))

    def flecha(self, origen, destino, lado, *, etiqueta="", tipo="propiedad",
               puertos=(1, .5, 0, .5), puntos=(), desplazamiento=(0, -12), propiedad=None):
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
        if propiedad is not None and self.grafos:
            texto = etiqueta_recurso(self.grafos[LADOS.index(lado)], propiedad)
            if texto:
                # Mantener el rótulo de Chowlk separado de la aclaración para el lector.
                visible = texto if len(texto) <= 30 else texto[:29].rstrip() + "…"
                nota = ET.SubElement(self.raiz, "mxCell", id=self.siguiente(), parent=celda.get("id"),
                                     vertex="1", connectable="0", value=visible,
                                     style="edgeLabel;html=0;align=center;verticalAlign=middle;"
                                           "fontSize=12;fontColor=#334155;labelBackgroundColor=#FFFFFF;")
                geo = ET.SubElement(nota, "mxGeometry", relative="1", **{"as": "geometry"})
                ET.SubElement(geo, "mxPoint", x="0", y="12", **{"as": "offset"})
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
    etiqueta = con_etiqueta(etiqueta, grafo, entidad.iri, 80)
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


def colocar_rama(vista, niveles, figuras, posiciones, y, zonas=ZONAS_JERARQUIA, paso=PASO_FILA):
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
                    alto_y = y + n // por_fila * paso
                    tono = "neutro" if len(nodo) == 2 else LADOS[nodo[0][0]]
                    forma = "fillColor=#FFF1DC;gradientColor=#D5E9FF;gradientDirection=east" if len(nodo) == 2 else ""
                    figuras[nodo] = vista.figura_clases(nodo, x - ANCHO_CLASE / 2, alto_y, ANCHO_CLASE, ALTO_CLASE,
                                                        tono=tono, forma=forma, prefijos=True)
                    posiciones[nodo] = (x, alto_y)
            filas = max(filas, (len(nodos) + por_fila - 1) // por_fila)
        y += filas * paso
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
    return colocar_rama(vista, niveles_subclases(aisladas, ()), figuras, posiciones, y + 92, zonas, paso=112)


def indicador_procedencia(vista, tono, x, y, flecha=None, escala=1, ancla=-1):
    """Dos casillas en orden Gold, Pred. El ancla es -1 en el origen y 0 en el centro."""
    padre = "1"
    if flecha is not None:
        padre = vista.siguiente()
        grupo = ET.SubElement(vista.raiz, "mxCell", id=padre, parent=flecha.get("id"),
                              vertex="1", connectable="0", value="",
                              style="movable=0;resizable=0;fillColor=#FFFFFF;strokeColor=none;")
        # En una arista de draw.io, x=-1 corresponde al extremo de la subclase.
        geo = ET.SubElement(grupo, "mxGeometry", relative="1", x=str(ancla), y="0",
                            width=str(32 * escala), height=str(18 * escala), **{"as": "geometry"})
        ET.SubElement(geo, "mxPoint", x=str(x - 16 * escala), y=str(y - 9 * escala), **{"as": "offset"})
        x, y = 16 * escala, 9 * escala
    color = COLORES_INDICADOR[tono]
    for i, lado in enumerate(LADOS):
        fondo = color if tono in (lado, "par") else "#FFFFFF"
        casilla = ET.SubElement(vista.raiz, "mxCell", id=vista.siguiente(), parent=padre,
                               vertex="1", value="", connectable="0",
                               style=f"movable=0;resizable=0;strokeWidth=1.4;strokeColor={color};fillColor={fondo};")
        ET.SubElement(casilla, "mxGeometry", x=str(x + (i * 16 - 14) * escala), y=str(y - 6 * escala),
                      width=str(12 * escala), height=str(12 * escala), **{"as": "geometry"})


def leyenda_subclases(vista):
    vista.texto("Origen de la relación", 620, 105, 200, 34, 15, True)
    for x, tono, etiqueta in ((839, "gold", "Solo Gold"), (1010, "pred", "Solo Pred"), (1180, "par", "Ambas")):
        indicador_procedencia(vista, tono, x, 122)
        vista.texto(etiqueta, x + 14, 105, 120, 34, 14)


def dibujar_subclases(vista, aristas, figuras, posiciones, pasillos=PASILLOS, en_paralelo=False):
    def acceso_lateral_libre(nodo, pasillo):
        x_nodo, y_nodo = posiciones[nodo]
        izquierda, derecha = sorted((pasillo, x_nodo))
        return not any(otro != nodo and y == y_nodo and izquierda < x < derecha
                       for otro, (x, y) in posiciones.items())

    salidas = defaultdict(list)
    for hijo, padre in aristas:
        salidas[hijo].append(padre)
    puertos_salida = {}
    for hijo, padres in salidas.items():
        for i, padre in enumerate(sorted(padres, key=lambda n: (posiciones[n], n))):
            puertos_salida[hijo, padre] = (i + .5) / len(padres)

    grupos_carril = defaultdict(list)
    laterales = {}
    for hijo, padre in aristas:
        x_hijo, y_hijo = posiciones[hijo]
        x_padre, y_padre = posiciones[padre]
        adyacentes = y_hijo - y_padre == PASO_FILA
        if len(hijo) == 1 and len(padre) == 2 and len(salidas[hijo]) == 1 and not (en_paralelo and adyacentes):
            lado = hijo[0][0]
            pasillo = pasillos[lado]
            if (abs(x_hijo - pasillo) >= ANCHO_CLASE / 2 + ESPACIO_INDICADOR
                    and acceso_lateral_libre(hijo, pasillo) and acceso_lateral_libre(padre, pasillo)):
                laterales[hijo, padre] = lado
                continue
        if adyacentes:
            direccion = 1 if x_hijo < x_padre else -1
            grupos_carril[y_padre, y_hijo].append((direccion * x_hijo, direccion * x_padre, hijo, padre))

    carriles = {}
    for (y_padre, y_hijo), grupo in grupos_carril.items():
        inicio = y_padre + ALTO_CLASE + 16
        espacio = y_hijo - ESPACIO_INDICADOR - inicio
        for i, (_, _, hijo, padre) in enumerate(sorted(grupo)):
            fraccion = i / (len(grupo) - 1) if len(grupo) > 1 else .5
            carriles[hijo, padre] = inicio + espacio * fraccion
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
        salida = puertos_salida[hijo, padre]
        origen_x = x_hijo + ANCHO_CLASE * (salida - .5)
        entrada = puertos_entrada.get((hijo, padre), .5)
        if (hijo, padre) in carriles:
            carril = carriles[hijo, padre]
            destino_x = x_padre + ANCHO_CLASE * (entrada - .5)
            puertos = (salida, 0, entrada, 1)
            puntos = ((origen_x, carril), (destino_x, carril))
        elif (hijo, padre) in laterales:
            lado = laterales[hijo, padre]
            pasillo = pasillos[lado]
            puertos = (1 - lado, .5, lado, .5)
            puntos = ((pasillo, y_hijo + ALTO_CLASE / 2), (pasillo, y_padre + ALTO_CLASE / 2))
        elif hijo == padre:
            puertos = (.72, 0, .28, 0)
            puntos = ((x_hijo + 40, y_hijo - ESPACIO_INDICADOR), (x_hijo - 40, y_hijo - ESPACIO_INDICADOR))
        elif y_hijo == y_padre:
            puertos = (salida, 0, .5, 0)
            puntos = ((origen_x, y_hijo - ESPACIO_INDICADOR), (x_padre, y_padre - ESPACIO_INDICADOR))
        else:
            asciende = y_hijo > y_padre
            destino_x = x_padre + ANCHO_CLASE * (entrada - .5)
            salida_y = y_hijo - ESPACIO_INDICADOR if asciende else y_hijo + ALTO_CLASE + ESPACIO_INDICADOR
            entrada_y = y_padre + ALTO_CLASE + 9 + 20 * entrada if asciende else y_padre - 23
            puertos = (salida, int(not asciende), entrada, int(asciende))
            if abs(y_hijo - y_padre) <= PASO_FILA:
                puntos = ((origen_x, entrada_y), (destino_x, entrada_y))
            else:
                pasillo = min(pasillos, key=lambda x: abs(x - x_hijo) + abs(x - x_padre))
                puntos = ((origen_x, salida_y), (pasillo, salida_y),
                          (pasillo, entrada_y), (destino_x, entrada_y))
        flecha = vista.flecha(figuras[hijo], figuras[padre], tono, tipo="subclase", puertos=puertos, puntos=puntos)
        if (hijo, padre) in laterales:
            indicador_procedencia(vista, tono, 22 if puertos[0] else -22, 0, flecha)
        else:
            # Dejar margen entre indicadores cuando hay más de cinco superclases.
            escala = min(1, ANCHO_CLASE / (36 * len(salidas[hijo])))
            indicador_procedencia(vista, tono, 0, 22 if puertos[1] else -22, flecha, escala)


def indexar_parejas_univocas(parejas):
    frecuencias = Counter((i, entidad.iri) for fila in parejas
                           for i, entidad in enumerate((fila.gold, fila.pred)))
    identidades = {}
    for fila in parejas:
        par = ((0, fila.gold.iri), (1, fila.pred.iri))
        if all(frecuencias[entrada] == 1 for entrada in par):
            for entrada in par:
                identidades[entrada] = par
    return identidades


def dibujar_jerarquia(documento, grafos, clases, avisos):
    vista = Vista(documento, "jerarquia", "Jerarquía de clases", grafos)
    vista.texto("Jerarquía de clases", 40, 20, 1280, 42, 27, True)
    vista.caja("Ver axiomas de clase ↗", 1130, 25, 230, 34, tono="neutro", enlace="axiomas")

    parejas = [fila for fila in clases if fila.gold and fila.pred
               and OWL.Thing not in (fila.gold.iri, fila.pred.iri)]
    identidades = indexar_parejas_univocas(parejas)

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
    y = 240
    if en_paralelo:
        # Si Gold tiene pocos nodos propios, ceder una columna al centro evita partir familias.
        ampliar_centro = sum(zona_clase(n) == 0 for n in conectadas) < 3
        zonas, pasillos, _ = zonas_compactas(40, (2, 4, 2) if ampliar_centro else (3, 3, 2))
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
        vista.texto("Clases con enlaces", 40, 105, 500, 34, 19, True)
        if aristas:
            leyenda_subclases(vista)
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
            y = colocar_rama(vista, niveles_subclases(aisladas, ()), figuras, posiciones, y + 52, paso=112)
    for gold, pred in enlaces_csv:
        vista.flecha(figuras[gold], figuras[pred], None, tipo="pareja")

    if enlaces_csv:
        vista.texto("Línea gris discontinua · Correspondencia múltiple del CSV", 40, y, 1320)
    if avisos:
        bloque_texto(vista, "Revisar correspondencias\n" + "\n".join(avisos), 1390, 110, 410)


def dibujar_axiomas(documento, grafos):
    vista = Vista(documento, "axiomas", "Axiomas de clase", grafos)
    vista.texto("Axiomas de clase", 40, 20, 1000, 42, 27, True)
    vista.caja("Volver a la jerarquía ↗", 1130, 25, 225, 34, tono="neutro", enlace="jerarquia")
    vista.texto("sub = subclase · eq = equivalencia · some = al menos uno · all = solo valores de la clase indicada",
                40, 67, 1200)
    for i, (grafo, lado, x) in enumerate(zip(grafos, LADOS, (40, 715))):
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
            if leida.forma in ("some", "all") and leida.hijos[0].forma == "clase":
                sujeto_id = vista.figura_clases(((i, sujeto),), x + 20, y, 180, 42, tono=lado)
                clase_destino = leida.hijos[0].termino
                destino_id = vista.figura_clases(((i, clase_destino),), x + 440, y, 180, 42, tono=lado)
                propiedad = nombre(leida.termino)
                nombre_propiedad = propiedad if propiedad.startswith("owl:") else f"{lado}:{propiedad}"
                operador = "eq" if predicado == OWL.equivalentClass else "sub"
                vista.flecha(sujeto_id, destino_id, lado, etiqueta=f"({operador} {leida.forma}) {nombre_propiedad}",
                             tipo="restriccion", propiedad=leida.termino)
                y += PASO_EXPRESION
                continue
            clase = vista.figura_clases(((i, sujeto),), x + 230, y, 180, 42, tono=lado)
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


def dibujar_cabecera_propiedad(vista, fila, y):
    if fila.gold and fila.pred:
        gold, pred = (textwrap.fill(f"{lado}:{nombre(entidad.iri)}", width=68)
                      for lado, entidad in zip(LADOS, (fila.gold, fila.pred)))
        alto = max(gold.count("\n"), pred.count("\n")) * 16 + 30
        for texto, x, ancho in ((gold, 40, 520), ("↔ Pareja del CSV", 560, 200), (pred, 760, 520)):
            vista.figura(texto, x, y, ancho, alto, tono="pareja_csv", forma="fontStyle=1;fontSize=13")
        return alto + 6

    lado, x = ("Gold", 40) if fila.gold else ("Pred", 680)
    vista.texto(f"Propiedad {lado} · sin pareja resuelta del CSV", x, y, 600, 24, 13, True)
    return 27


def dibujar_por_dominios(documento, grafos, clases, propiedades, avisos):
    vista = Vista(documento, "dominios", "Propiedades por dominio", grafos)
    vista.texto("Comparación de ontologías · Propiedades por dominio", 40, 20, 1160, 42, 27, True)
    vista.texto("Se agrupa primero por el dominio nombrado de Pred. Las notas bajo las clases indican su pareja del CSV.",
                40, 67, 1240)
    vista.caja("Gold · Referencia", 40, 110, 600, 38, tono="gold", fuerte=True)
    vista.caja("Pred · Generada", 680, 110, 600, 38, tono="pred", fuerte=True)
    grupos = defaultdict(list)
    for fila in propiedades:
        grupos[grupo_dominio(fila)].append(fila)
    parejas_clase = indexar_parejas_univocas([fila for fila in clases if fila.gold and fila.pred])
    y = 168
    for (lado, dominio), filas in sorted(grupos.items(), key=lambda par: (par[0][1] is None, par[0][0], str(par[0][1]))):
        titulo = f"Agrupado por dominio de {lado} · {nombre(dominio)}" if dominio else lado
        vista.caja(titulo, 40, y, 1240, 30, tono="neutro", fuerte=True)
        y += 42
        for fila in filas:
            y += dibujar_cabecera_propiedad(vista, fila, y)
            alturas = []
            for indice, (entidad, tono, x) in enumerate(((fila.gold, "gold", 40), (fila.pred, "pred", 680))):
                alturas.append(dibujar_propiedad(vista, grafos[indice], entidad, tono, x, y, parejas_clase))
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


def nota_pareja_clase(parejas, lado, iri, ancho):
    indice = LADOS.index(lado)
    pareja = parejas.get((indice, iri))
    if pareja is None:
        return "", 0
    otro_indice, otra_iri = pareja[1 - indice]
    texto = f"Clase CSV · {LADOS[otro_indice]}:{nombre(otra_iri)}"
    lineas = textwrap.wrap(texto, width=int((ancho - 16) / 5.5))
    alto = 14 * len(lineas) + 5
    return "\n".join(lineas), alto


def anotar_pareja_clase(vista, parejas, lado, iri, x, y, ancho):
    texto, alto = nota_pareja_clase(parejas, lado, iri, ancho)
    if texto:
        vista.texto(texto, x, y, ancho, alto, 11)
    return alto


def extremo_simple(exp):
    return exp is not None and (
        exp.forma == "clase" or
        (exp.forma in ("⨆", "⨅") and all(h.forma == "clase" for h in exp.hijos))
    )


def dibujar_extremos_compuestos(vista, extremos, lado, propiedad, x, y, parejas):
    """Coloca los miembros en los laterales y conecta las dos raíces con una sola flecha."""
    ancho = 150
    indice = LADOS.index(lado)
    grupos = [exp.hijos or (exp,) for exp in extremos]
    alto_nota = max(nota_pareja_clase(parejas, lado, h.termino, ancho)[1]
                    for grupo in grupos for h in grupo)
    paso = 42 + alto_nota + 14
    centro = y + 26 + (max(map(len, grupos)) - 1) * paso / 2
    raices = []
    fondo = y
    for es_rango, (exp, grupo) in enumerate(zip(extremos, grupos)):
        izquierda = x + (450 if es_rango else 0)
        operador = "Unión" if exp.forma == "⨆" else "Intersección"
        if len(grupo) > 1:
            cx = x + (390 if es_rango else 210)
            raiz = vista.figura(exp.forma, cx - 21, centro - 21, 42, 42, tono=lado,
                                forma="ellipse;aspect=fixed;fontSize=23")
            ancho_rotulo = 48 if exp.forma == "⨆" else 86
            rotulo_x = cx + 24 - ancho_rotulo if es_rango else cx - 24
            vista.figura(operador, rotulo_x, centro - 44, ancho_rotulo, 21, tono=None, forma="fontSize=12")
        for j, hijo in enumerate(grupo):
            arriba = centro - 21 + (j - (len(grupo) - 1) / 2) * paso
            clase = vista.figura_clases(((indice, hijo.termino),), izquierda, arriba, ancho, 42, tono=lado)
            fin = arriba + 42
            fin += anotar_pareja_clase(vista, parejas, lado, hijo.termino, izquierda, fin, ancho)
            if len(grupo) > 1:
                salida = (j + .5) / len(grupo)
                puertos = (1, salida, 0, .5) if es_rango else (0, salida, 1, .5)
                vista.flecha(raiz, clase, lado, tipo="miembro", puertos=puertos)
            else:
                raiz = clase
                # Chowlk exige al menos dos miembros para el operador circular.
                if exp.hijos:
                    vista.texto(f"{operador} de una clase", izquierda, fin, ancho, 22, 11)
                    fin += 22
            fondo = max(fondo, fin)
        raices.append(raiz)
    vista.flecha(*raices, lado, etiqueta=nombre(propiedad), propiedad=propiedad)
    return fondo - y + 10


def dibujar_propiedad(vista, grafo, entidad, lado, x, y, parejas_clase):
    if entidad is None:
        return 0
    i = LADOS.index(lado)
    if extremos_nombrados(entidad):
        dominio, rango = entidad.dominio[0], entidad.rango[0]
        origen = vista.figura_clases(((i, dominio),), x, y + 26, 150, 42, tono=lado)
        destino = vista.figura_clases(((i, rango),), x + 450, y + 26, 150, 42, tono=lado)
        vista.flecha(origen, destino, lado, etiqueta=nombre(entidad.iri), propiedad=entidad.iri)
        notas = [anotar_pareja_clase(vista, parejas_clase, lado, iri, posicion, y + 68, 150)
                 for iri, posicion in ((dominio, x), (rango, x + 450))]
        return max(82, 68 + max(notas))

    if entidad.tipo == "datos" and len(entidad.dominio) == len(entidad.rango) == 1:
        dominio, rango = entidad.dominio[0], entidad.rango[0]
        if isinstance(dominio, URIRef) and isinstance(rango, URIRef):
            vista.figura_clases(((i, dominio),), x + 100, y, 400, 40, tono=lado)
            atributo = con_etiqueta(f"{nombre(entidad.iri)}: {nombre(rango)}", grafo, entidad.iri, 42)
            vista.caja(atributo, x + 100, y + 40, 400, 40,
                       tono=lado, ayuda=str(entidad.iri))
            nota = anotar_pareja_clase(vista, parejas_clase, lado, dominio, x + 100, y + 80, 400)
            return max(90, 80 + nota)

    if entidad.tipo == "objeto":
        if len(entidad.dominio) == len(entidad.rango) == 1:
            extremos = (leer_expresion(grafo, entidad.dominio[0]), leer_expresion(grafo, entidad.rango[0]))
            if all(extremo_simple(exp) for exp in extremos):
                return dibujar_extremos_compuestos(vista, extremos, lado, entidad.iri, x, y, parejas_clase)

        declaraciones = [(etiqueta, valores) for etiqueta, valores in
                         (("rdfs:domain", entidad.dominio), ("rdfs:range", entidad.rango)) if valores]
        if len(declaraciones) <= 1 and all(len(valores) == 1 for _, valores in declaraciones):
            etiqueta, leida = "", None
            if declaraciones:
                etiqueta, valores = declaraciones[0]
                leida = leer_expresion(grafo, valores[0])
            if leida or not declaraciones:
                rotulo = con_etiqueta(f"<<owl:ObjectProperty>>\n{nombre(entidad.iri)}", grafo, entidad.iri, 32)
                ancho, alto_rombo = (380, 106) if rotulo.count("\n") > 1 else (240, 72)
                propiedad = vista.figura(rotulo, x + (600 - ancho) / 2, y, ancho, alto_rombo, tono=lado,
                                         forma="rhombus;fontSize=13", ayuda=str(entidad.iri))
                base = alto_rombo + 38
                if leida:
                    destino = dibujar_expresion(vista, leida, lado, x, y + base, 600)
                    vista.flecha(propiedad, destino, lado, etiqueta=f"<<{etiqueta}>>", tipo="axioma",
                                 puertos=(.5, 1, .5, 0), desplazamiento=(0, 0))
                    alto = base + PASO_EXPRESION * leida.niveles()
                    if leida.forma == "clase":
                        nota = anotar_pareja_clase(vista, parejas_clase, lado, leida.termino,
                                                  x + 221, y + base + 42, 158)
                        alto = max(alto, base + 42 + nota)
                    no_declarado = "Dominio" if etiqueta == "rdfs:range" else "Rango"
                    vista.texto(f"{no_declarado} sin declaración explícita", x, y + alto, 600, 27, 13)
                    return alto + 32
                vista.texto("Dominio y rango sin declaración explícita", x, y + alto_rombo + 1, 600, 27, 13)
                return alto_rombo + 33

    resumen = resumen_propiedad(grafo, entidad)
    if entidad.tipo == "objeto" and any(isinstance(valor, BNode) for valor in entidad.dominio + entidad.rango):
        resumen += f"\n{AVISO_EXPRESION_RESUMIDA}"
    return bloque_texto(vista, resumen, x, y, 600, lado)


@dataclass(frozen=True)
class EnlaceDominio:
    """Una flecha entre nodos de clase, respaldada por una o dos propiedades."""
    origen: tuple
    destino: tuple
    propiedades: tuple


class VistaBloques(Vista):
    """Minigrafos de dominio a rango con la evidencia de cada fila a la derecha."""

    def __init__(self, documento, grafos, clases, propiedades):
        super().__init__(documento, "experimental", "Propiedades · Experimental", grafos)
        self.clases = indexar_parejas_univocas([f for f in clases if f.gold and f.pred])
        self.pares = indexar_parejas_univocas([f for f in propiedades if f.gold and f.pred])

    def nodo(self, i, iri):
        return self.clases.get((i, iri), ((i, iri),))

    def enlaces(self, fila):
        enlaces = []
        for i, entidad in enumerate((fila.gold, fila.pred)):
            if entidad and extremos_nombrados(entidad):
                enlaces.append(EnlaceDominio(self.nodo(i, entidad.dominio[0]),
                                             self.nodo(i, entidad.rango[0]), ((i, entidad.iri),)))
        if len(enlaces) == 2:
            a, b = enlaces
            if (a.origen == b.origen and a.destino == b.destino
                    and a.propiedades[0] in self.pares):
                return [EnlaceDominio(a.origen, a.destino, a.propiedades + b.propiedades)]
        return enlaces

    def cabecera(self, titulo, y):
        lineas = textwrap.fill(titulo, 82)
        alto = 20 * (lineas.count("\n") + 1) + 16
        self.caja("", 40, y, 1240, alto, tono="neutro")
        self.texto(lineas, 46, y, 784, alto, 15, True)
        self.texto("Comparación de propiedades", 852, y, 420, alto, 14, True)
        return y + alto + 12

    def nota(self, fila, y, detalle=""):
        nombres = [f"{LADOS[i]}:{nombre(e.iri)}" for i, e in enumerate((fila.gold, fila.pred)) if e]
        titulo = " ↔ ".join(nombres)
        if len(nombres) == 1:
            detalle = "Sin pareja resuelta en el CSV."
        elif (0, fila.gold.iri) not in self.pares:
            detalle = "Correspondencia múltiple del CSV. " + detalle
        if fila.informe:
            d, r = fila.informe
            estado = f"CSV · Dominio {d}     Rango {r}"
        else:
            estado = "Sin evaluación asociada." if len(nombres) == 2 else ""
        for texto, fuerte in ((titulo, True), (detalle, False), (estado, True)):
            if not texto:
                continue
            lineas = "\n".join(textwrap.fill(p, 46) for p in texto.splitlines())
            alto = (lineas.count("\n") + 1) * 18 + 5
            self.texto(lineas, 852, y, 424, alto, 13, fuerte)
            y += alto + 3
        return y

    def caja_clase(self, nodo, x, centro, alto=66):
        tono = LADOS[nodo[0][0]] if len(nodo) == 1 else "neutro"
        forma = "fontSize=13"
        if len(nodo) == 2:
            forma += ";fillColor=#FFF1DC;gradientColor=#D5E9FF;gradientDirection=east"
        return self.figura_clases(nodo, x, centro - alto / 2, 220, alto, tono=tono,
                                  forma=forma, prefijos=True)

    def relacion(self, origen, destino, props, puertos, puntos=(), ajuste=(0, 0)):
        """Ancla rótulo y casillas al tramo horizontal de la flecha."""
        tono = "par" if len(props) == 2 else LADOS[props[0][0]]
        lineas = []
        for i, iri in props:
            texto = con_etiqueta(f"{LADOS[i]}:{nombre(iri)}", self.grafos[i], iri, 27)
            lineas.extend(t if len(t) <= 29 else t[:28] + "…" for t in texto.splitlines())
        dx, dy = ajuste
        dy -= 7 + 7 * len(lineas)
        flecha = self.flecha(origen, destino, tono, puertos=puertos, puntos=puntos,
                             etiqueta="\n".join(lineas), desplazamiento=(dx + 15, dy))
        flecha.set("value", "<br>".join(map(escape, lineas)))
        estilo = "noEdgeStyle=1;fontSize=12;fontStyle=1;fontColor=" + COLORES_INDICADOR[tono] + ";"
        if origen == destino:
            estilo += "loopStyle=segmentEdgeStyle;orthogonalLoop=0;"
        flecha.set("style", flecha.get("style") + estilo)
        margen = min(103, 10 + 3.7 * max(map(len, lineas)))
        indicador_procedencia(self, tono, dx - margen, dy, flecha, ancla=0)

    def detalle(self, fila, enlaces):
        if not (fila.gold and fila.pred):
            return ""
        if len(enlaces) == 1:
            enlace = enlaces[0]
            if len(enlace.propiedades) == 2:
                return "Dominio y rango emparejados. Ambas siguen el mismo sentido."
            i = 1 - enlace.propiedades[0][0]
            otra = (fila.gold, fila.pred)[i]
            if not otra.dominio and not otra.rango:
                return f"{LADOS[i].title()} no declara dominio ni rango."
            return f"{LADOS[i].title()} · " + resumen_propiedad(self.grafos[i], otra).split("\n", 1)[1]
        a, b = enlaces
        if a.origen == b.destino and a.destino == b.origen and a.origen != a.destino:
            return "Los extremos se intercambian. Las flechas tienen sentidos opuestos."
        if a.origen == b.origen and a.destino != b.destino:
            return "Dominio emparejado. Los rangos no forman una pareja unívoca."
        if a.destino == b.destino and a.origen != b.origen:
            return "Rango emparejado. Los dominios no forman una pareja unívoca."
        return "Se conserva una flecha por ontología."

    def abanico(self, filas, y):
        """Un dominio común y hasta cinco destinos, incluido un posible bucle."""
        origen = filas[0][1].origen
        lados = {i for _, enlace in filas for i, _ in enlace.propiedades}
        fuente = "Gold y Pred" if len(lados) == 2 else LADOS[next(iter(lados))].title()
        titulo = " / ".join(dict.fromkeys(nombre(iri) for i, iri in origen if i in lados))
        y = self.cabecera(f"{titulo}   ·   Dominio declarado en {fuente}", y)
        destinos, bucle = [], None
        for fila, enlace in sorted(filas, key=lambda par: par[1].destino != origen):
            fin = self.nota(fila, y, self.detalle(fila, [enlace]))
            alto = max(fin - y + 12, 118 if len(enlace.propiedades) == 2 else 92)
            if enlace.destino == origen:
                bucle = enlace, y + alto / 2
            else:
                destinos.append((enlace, y + alto / 2))
            y += alto
        centro = (destinos[0][1] + destinos[-1][1]) / 2 if destinos else y + 32
        if len(destinos) % 2:
            centro = destinos[len(destinos) // 2][1]
        caja = self.caja_clase(origen, 60, centro)
        if bucle:
            enlace, cima = bucle
            self.relacion(caja, caja, enlace.propiedades, (.2, 0, .8, 0), ((104, cima), (236, cima)))
        for j, (enlace, cy) in enumerate(destinos):
            destino = self.caja_clase(enlace.destino, 610, cy)
            puerto = (j + .5) / len(destinos)
            inicio = centro + (puerto - .5) * 66
            # Los destinos más alejados giran antes para no cruzar las otras ramas.
            giro = 298 + min(j, len(destinos) - 1 - j) * 15
            puntos = ((giro, inicio), (giro, cy)) if cy != inicio else ()
            ajuste = (min(abs(cy - inicio) / 2, 445 - giro), 0)
            self.relacion(caja, destino, enlace.propiedades, (1, puerto, 0, .5), puntos, ajuste)
        return max(y, centro + 46) + 10

    def contraste(self, fila, enlaces, y):
        """Mantiene juntos los dos lados de una pareja con recorridos diferentes."""
        a, b = enlaces
        inversos = a.origen == b.destino and a.destino == b.origen and a.origen != a.destino
        titulo = "Sentidos opuestos" if inversos else "Dominios en comparación"
        dominios = " / ".join(dict.fromkeys(nombre(e.dominio[0]) for e in (fila.gold, fila.pred)))
        y = self.cabecera(f"{dominios}   ·   {titulo}", y)
        fin = self.nota(fila, y + 18, self.detalle(fila, enlaces))
        if inversos:
            izq = self.caja_clase(a.origen, 60, y + 86, 128)
            der = self.caja_clase(a.destino, 610, y + 86, 128)
            self.relacion(izq, der, a.propiedades, (1, .25, 0, .25))
            self.relacion(der, izq, b.propiedades, (0, .75, 1, .75))
            return max(fin, y + 165) + 10

        if any(e.origen == e.destino for e in enlaces):
            for enlace in enlaces:
                if enlace.origen == enlace.destino:
                    caja = self.caja_clase(enlace.origen, 60, y + 121)
                    self.relacion(caja, caja, enlace.propiedades, (.2, 0, .8, 0),
                                  ((104, y + 45), (236, y + 45)))
                    y += 170
                else:
                    self.relacion(self.caja_clase(enlace.origen, 60, y + 52),
                                  self.caja_clase(enlace.destino, 610, y + 52),
                                  enlace.propiedades, (1, .5, 0, .5))
                    y += 104
            return max(fin, y) + 10

        comun_izq = self.caja_clase(a.origen, 60, y + 100, 98) if a.origen == b.origen else None
        comun_der = self.caja_clase(a.destino, 610, y + 100, 98) if a.destino == b.destino else None
        for j, enlace in enumerate(enlaces):
            cy = y + 50 + 100 * j
            puerto = .25 + j * .5
            lado_y = y + 100 + (puerto - .5) * 98
            izq = comun_izq or self.caja_clase(enlace.origen, 60, cy)
            der = comun_der or self.caja_clase(enlace.destino, 610, cy)
            puntos = []
            if comun_izq:
                puntos.extend(((310, lado_y), (310, cy)))
            if comun_der:
                puntos.extend(((580, cy), (580, lado_y)))
            self.relacion(izq, der, enlace.propiedades,
                          (1, puerto if comun_izq else .5, 0, puerto if comun_der else .5), puntos)
        return max(fin, y + 200) + 10

    def expresion_simple(self, i, entidad, extremos, y):
        """Una única flecha entre las raíces aunque haya varios miembros en cada lado."""
        lado = LADOS[i]
        grupos = [exp.hijos or (exp,) for exp in extremos]
        alto = max(map(len, grupos)) * 84 + 24
        centro = y + alto / 2
        raices = []
        for j, (exp, grupo) in enumerate(zip(extremos, grupos)):
            x = 44 if j == 0 else 626
            if len(grupo) > 1:
                cx = 307 if j == 0 else 583
                operador = self.figura(exp.forma, cx - 19, centro - 19, 38, 38, tono=lado,
                                       forma="ellipse;aspect=fixed;fontSize=21")
                raices.append(operador)
            for n, miembro in enumerate(grupo):
                cy = centro + (n - (len(grupo) - 1) / 2) * 84
                caja = self.caja_clase(self.nodo(i, miembro.termino), x, cy)
                if len(grupo) > 1:
                    self.flecha(operador, caja, lado, tipo="miembro",
                                puertos=(j, (n + .5) / len(grupo), 1 - j, .5))
                else:
                    raices.append(caja)
                    if exp.hijos:
                        etiqueta = "Unión" if exp.forma == "⨆" else "Intersección"
                        self.texto(f"{etiqueta} de una clase", x, cy + 33, 220, 20, 12)
        self.relacion(*raices, ((i, entidad.iri),), (1, .5, 0, .5))
        return y + alto

    def especiales(self, fila, y):
        """Conserva las declaraciones parciales, los atributos y los grupos anónimos."""
        presentes = [(i, e) for i, e in enumerate((fila.gold, fila.pred)) if e]
        descripciones = []
        for i, e in presentes:
            descripciones.append(LADOS[i].title() + " · " + resumen_propiedad(self.grafos[i], e).split("\n", 1)[1])
        fin = self.nota(fila, y + 10, "\n".join(descripciones))
        for i, e in presentes:
            g = self.grafos[i]
            lado = LADOS[i]
            if len(presentes) > 1:
                self.texto(lado.title(), 48, y, 80, 24, 13, True)
                y += 24
            if e.tipo == "objeto" and len(e.dominio) == len(e.rango) == 1:
                extremos = [leer_expresion(g, v) for v in (e.dominio[0], e.rango[0])]
                if all(extremo_simple(exp) for exp in extremos):
                    y = self.expresion_simple(i, e, extremos, y)
                    continue
            y += dibujar_propiedad(self, g, e, lado, 138, y, self.clases)
        return max(y, fin) + 14

    def dibujar(self, propiedades, avisos):
        self.texto("Propiedades por dominio · Experimental", 40, 18, 1060, 40, 26, True)
        self.texto("Las flechas van del dominio al rango. La columna derecha muestra las parejas de propiedades y los estados del informe.",
                   40, 62, 1240)
        self.figura("", 48, 105, 46, 22, tono="neutro", forma="fillColor=#FFF1DC;gradientColor=#D5E9FF;gradientDirection=east")
        self.texto("Clases emparejadas en el CSV", 100, 101, 275)
        self.texto("Procedencia de la flecha", 407, 101, 225, 28, 14, True)
        for x, tono, texto in ((650, "gold", "Solo Gold"), (805, "pred", "Solo Pred"), (960, "par", "Ambas")):
            indicador_procedencia(self, tono, x, 116)
            self.texto(texto, x + 17, 101, 118)
        self.caja("Vista por filas ↗", 1080, 22, 200, 34, tono="neutro", enlace="dominios")
        grupos, contrastes, otros = defaultdict(list), [], defaultdict(list)
        for fila in propiedades:
            enlaces = self.enlaces(fila)
            entidades = [e for e in (fila.gold, fila.pred) if e]
            # Una declaración parcial del otro lado cabe en la nota de la pareja.
            if len(enlaces) == 1 and all(e.tipo == "objeto" and
                    (extremos_nombrados(e) or (not e.dominio or not e.rango)
                     and all(isinstance(v, URIRef) for v in e.dominio + e.rango)) for e in entidades):
                grupos[enlaces[0].origen].append((fila, enlaces[0]))
            elif len(enlaces) == 2:
                contrastes.append((fila, enlaces))
            else:
                if any(e.tipo == "datos" for e in entidades):
                    titulo = "Atributos y tipos de datos"
                elif any(isinstance(v, BNode) for e in entidades for v in e.dominio + e.rango):
                    titulo = "Expresiones en el dominio o el rango"
                else:
                    titulo = "Sin un único dominio o rango explícito"
                otros[titulo].append(fila)

        y = 150
        for filas in grupos.values():
            # Separar recorridos paralelos y limitar la longitud de los ramales.
            bloque, destinos = [], set()
            for fila, enlace in filas:
                if enlace.destino in destinos or len(bloque) == 5:
                    y = self.abanico(bloque, y)
                    bloque, destinos = [], set()
                bloque.append((fila, enlace))
                destinos.add(enlace.destino)
            y = self.abanico(bloque, y)
        for fila, enlaces in contrastes:
            y = self.contraste(fila, enlaces, y)
        for titulo, filas in otros.items():
            y = self.cabecera(titulo, y)
            for fila in filas:
                y = self.especiales(fila, y)
        self.texto("Estados del CSV por extremo · tp = acierto · fp = falso positivo · fn = falso negativo · mismatch = valores distintos.",
                   40, y, 1240, 32, 13)
        if avisos:
            bloque_texto(self, "Revisar correspondencias\n" + "\n".join(avisos), 40, y + 40, 1240)


def crear_diagrama(grafos, clases, propiedades, avisos):
    """Exporta a draw.io el modelo de comparación producido por cargar."""
    documento = ET.Element("mxfile", host="app.diagrams.net", type="device", compressed="false")
    dibujar_jerarquia(documento, grafos, clases, avisos)
    dibujar_por_dominios(documento, grafos, clases, propiedades, avisos)
    dibujar_axiomas(documento, grafos)
    VistaBloques(documento, grafos, clases, propiedades).dibujar(propiedades, avisos)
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
    print("Páginas: Jerarquía de clases · Propiedades por dominio · Axiomas de clase · Propiedades experimental")
    for aviso in avisos:
        print(f"AVISO: {aviso}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
