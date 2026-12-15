"""Páginas, figuras, conectores y convenciones gráficas comunes."""

import re
import textwrap
import xml.etree.ElementTree as ET
from html import escape

from rdflib import Literal
from rdflib.namespace import RDFS

from comparador.comparacion import nombre


LADOS = ("gold", "pred")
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

PALETA = {"gold": ("#FFE3BB", "#BA7319"), "pred": ("#D5E9FF", "#438BC7"),
          "par": ("#DDEEDB", "#398553"), "neutro": ("#F4F4F4", "#999999"),
          "pareja_csv": ("#EEE7FA", "#7656A1"),
          "cambio": ("#F6D8D3", "#BE675A"), "revisar": ("#FFF2BE", "#B78B23")}
TEXTO = "text;html=0;whiteSpace=wrap;overflow=hidden;align=left;verticalAlign=middle;spacingLeft=8;"


class Pagina:
    def __init__(self, doc, identificador, titulo):
        self.id = identificador
        self.numero = 1
        pagina = ET.SubElement(doc, "diagram", id=identificador, name=titulo)
        modelo = ET.SubElement(pagina, "mxGraphModel", page="0", grid="1", gridSize="10", tooltips="1")
        self.raiz = ET.SubElement(modelo, "root")
        ET.SubElement(self.raiz, "mxCell", id="0")
        ET.SubElement(self.raiz, "mxCell", id="1", parent="0")

    def siguiente(self):
        self.numero += 1
        return str(self.numero)

    def caja(self, texto, x, y, ancho, alto, *, tono=None, fuerte=False, tam=15,
             enlace=None, ayuda=None):
        identificador = self.siguiente()
        estilo = TEXTO + f"fontSize={tam};" + ("fontStyle=1;" if fuerte else "")
        if tono:
            relleno, borde = PALETA[tono]
            estilo += f"fillColor={relleno};strokeColor={borde};"
        contenedor = self.raiz
        atributos = {"id": identificador, "value": texto}
        if enlace or ayuda:
            contenedor = ET.SubElement(self.raiz, "object", id=identificador, label=texto)
            if enlace:
                contenedor.set("link", f"data:page/id,{enlace}")
            if ayuda:
                contenedor.set("tooltip", ayuda)
            atributos = {}
        celda = ET.SubElement(contenedor, "mxCell", atributos, vertex="1", parent="1", style=estilo)
        ET.SubElement(celda, "mxGeometry", {"as": "geometry", "x": str(x), "y": str(y),
                                            "width": str(ancho), "height": str(alto)})
        return identificador

    def linea(self, origen, destino, tono=None, etiqueta=""):
        estilo = "html=0;noEdgeStyle=1;exitX=1;exitY=0.5;entryX=0;entryY=0.5;"
        if tono:
            estilo += (
                f"endArrow=classic;strokeColor={PALETA[tono][1]};strokeWidth=2;"
                "fontSize=14;labelBackgroundColor=#FFFFFF;"
            )
        else:
            estilo += "dashed=1;endArrow=none;strokeColor=#999999;"
        enlace = ET.SubElement(self.raiz, "mxCell", id=self.siguiente(), parent="1", edge="1",
                               source=origen, target=destino, value=etiqueta, style=estilo)
        geo = ET.SubElement(enlace, "mxGeometry", {"as": "geometry", "relative": "1"})
        if etiqueta:
            ET.SubElement(geo, "mxPoint", {"as": "offset", "x": "0", "y": "-17"})


def etiqueta_recurso(grafo, iri):
    """Añade contexto a códigos numéricos con una etiqueta distinta del nombre local."""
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


def bloque_texto(vista, texto, x, y, ancho, tono=None):
    lineas = []
    for parrafo in texto.splitlines():
        lineas.extend(textwrap.wrap(parrafo, width=max(20, int(ancho / 7.3))) or [""])
    alto = max(44, len(lineas) * 19 + 18)
    vista.caja("\n".join(lineas), x, y, ancho, alto, tono=tono, tam=13)
    return alto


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
