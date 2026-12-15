"""Extremos, notas y figuras de propiedad compartidos por las dos vistas."""

import textwrap

from rdflib import BNode, URIRef

from comparador.comparacion import nombre
from comparador.drawio.elementos import LADOS, bloque_texto, con_etiqueta
from comparador.drawio.expresiones import (
    AVISO_EXPRESION_RESUMIDA,
    PASO_EXPRESION,
    dibujar_expresion,
    expresion,
    leer_expresion,
)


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
