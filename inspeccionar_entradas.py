"""Inspecciona los dos OWL y los tres informes desde la terminal."""

import csv
import sys

from rdflib import BNode, Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from comparador.argumentos import crear_argumentos
from comparador.entradas import DATOS_AWO, leer_csv, leer_ontologia
from comparador.resolucion import (
    consultar_propiedad,
    crear_indice_clases,
    crear_indice_nombres,
    resolver_nombre,
)


def describir_termino(termino) -> str:
    """Muestra las IRI completas y hace visibles las expresiones anónimas."""
    if isinstance(termino, BNode):
        return "[expresión anónima: presente en el RDF]"
    return str(termino)


def mostrar_ontologia(grafo: Graph, titulo: str) -> None:
    clases = {s for s in grafo.subjects(RDF.type, OWL.Class) if isinstance(s, URIRef)}
    propiedades_objeto = {
        s for s in grafo.subjects(RDF.type, OWL.ObjectProperty) if isinstance(s, URIRef)
    }
    propiedades_datos = {
        s for s in grafo.subjects(RDF.type, OWL.DatatypeProperty) if isinstance(s, URIRef)
    }
    print(f"\n{titulo}")
    print(f"  Triples leídos: {len(grafo)}")
    print(f"  Clases con declaración explícita owl:Class e IRI: {len(clases)}")
    print(f"  Propiedades de objeto declaradas: {len(propiedades_objeto)}")
    print(f"  Propiedades de datos declaradas: {len(propiedades_datos)}")
    print("  Dominios y rangos explícitos de propiedades declaradas:")
    for propiedad in sorted(propiedades_objeto | propiedades_datos, key=str):
        print(f"    {propiedad}")
        for predicado, nombre in ((RDFS.domain, "dominio"), (RDFS.range, "rango")):
            valores = sorted(grafo.objects(propiedad, predicado), key=str)
            texto = "; ".join(describir_termino(v) for v in valores)
            print(f"      {nombre}: {texto or 'sin declaración explícita'}")


def mostrar_resolucion(nombre: str, indice: dict, lado: str) -> None:
    estado, candidatas = resolver_nombre(nombre, indice)
    print(f"    {lado}: {estado}")
    for iri, motivos in sorted(candidatas.items(), key=lambda par: str(par[0])):
        print(f"      {iri} | coincidencia exacta: {', '.join(sorted(motivos))}")


def mostrar_correspondencias(
    filas: list[dict[str, str]], titulo: str, indice_gold: dict, indice_pred: dict
) -> None:
    print(f"\n{titulo}: {len(filas)} pares publicados")
    for fila in filas:
        print(
            f"  {fila['Gold_term']} <-> {fila['Pre_term']}"
            f" | método: {fila['Method']} | puntuación: {fila['Score']}"
        )
        mostrar_resolucion(fila["Gold_term"], indice_gold, "referencia")
        mostrar_resolucion(fila["Pre_term"], indice_pred, "generada")


def mostrar_propiedad_del_informe(
    grafo: Graph, nombre: str, indice: dict, lado: str
) -> None:
    resultado = consultar_propiedad(grafo, nombre, indice)
    mostrar_resolucion(nombre, indice, f"Grafo {lado}")
    if resultado["estado"] != "única":
        print("      dominio/rango: consulta no realizada; revisar identificación")
        return
    for campo, titulo in (("dominios", "dominio"), ("rangos", "rango")):
        texto = "; ".join(describir_termino(v) for v in resultado[campo])
        print(f"      {titulo}: {texto or 'sin declaración explícita'}")


def main() -> int:
    argumentos = crear_argumentos().parse_args()
    columnas_pares = ("Gold_term", "Pre_term", "Method", "Score")
    columnas_dominios_rangos = (
        "GoldPredicate", "PredPredicate", "GoldDomain", "PredDomain", "DomainStatus",
        "GoldRange", "PredRange", "RangeStatus",
    )
    try:
        referencia = leer_ontologia(argumentos.referencia, argumentos.formato_referencia)
        generada = leer_ontologia(argumentos.generada, argumentos.formato_generada)
        clases = leer_csv(argumentos.clases, columnas_pares)
        propiedades = leer_csv(argumentos.propiedades, columnas_pares)
        dominios_rangos = leer_csv(argumentos.dominios_rangos, columnas_dominios_rangos)
    except (OSError, UnicodeError, ValueError, csv.Error) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1

    print("Primer lector del TFG: dos ontologías y tres CSV de entrada")
    mostrar_ontologia(referencia, "Ontología de referencia")
    mostrar_ontologia(generada, "Ontología generada")
    mostrar_correspondencias(
        clases, "Correspondencias de clases",
        crear_indice_clases(referencia),
        crear_indice_clases(generada),
    )
    tipos_propiedad = (OWL.ObjectProperty, OWL.DatatypeProperty)
    indice_prop_gold = crear_indice_nombres(referencia, tipos_propiedad)
    indice_prop_pred = crear_indice_nombres(generada, tipos_propiedad)
    mostrar_correspondencias(
        propiedades, "Correspondencias de propiedades",
        indice_prop_gold, indice_prop_pred,
    )
    print(f"\nComparaciones de dominio/rango: {len(dominios_rangos)} filas publicadas")
    for fila in dominios_rangos:
        print(f"  {fila['GoldPredicate']} <-> {fila['PredPredicate']}")
        for campo, estado in (("Domain", "DomainStatus"), ("Range", "RangeStatus")):
            gold = fila[f"Gold{campo}"] or "[vacío en el CSV]"
            pred = fila[f"Pred{campo}"] or "[vacío en el CSV]"
            print(f"    CSV {campo}: gold={gold}; pred={pred}; estado publicado={fila[estado]}")
        mostrar_propiedad_del_informe(
            referencia, fila["GoldPredicate"], indice_prop_gold, "referencia"
        )
        mostrar_propiedad_del_informe(
            generada, fila["PredPredicate"], indice_prop_pred, "generada"
        )

    print("\nLectura terminada. Las puntuaciones y estados proceden de los CSV.")
    print("Los recuentos de clases incluyen declaraciones explícitas, no toda la firma OWL.")
    print("Un campo vacío del CSV no demuestra ausencia de un axioma en la ontología.")
    print("La resolución de los pares usa nombres locales y etiquetas exactos de entidades declaradas.")
    print("Una candidata única identifica la entidad por ese criterio; no demuestra equivalencia OWL.")
    print("Los nombres de dominio/rango del tercer CSV todavía no se han resuelto a IRI.")
    print("Los dominios/rangos de cada propiedad identificada se consultan directamente en su grafo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
