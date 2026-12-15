"""Comparación por filas según el dominio de Pred y, en su defecto, Gold."""

import textwrap
from collections import defaultdict

from rdflib import URIRef

from comparador.comparacion import indexar_parejas_univocas, nombre
from comparador.drawio.elementos import LADOS, Vista, bloque_texto
from comparador.drawio.propiedades import dibujar_propiedad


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
