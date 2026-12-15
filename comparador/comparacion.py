"""Inventario de entidades y asociación de los informes por IRI y tipo."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from rdflib import URIRef
from rdflib.namespace import OWL, RDF, RDFS

from comparador.entradas import leer_csv, leer_ontologia
from comparador.resolucion import crear_indice_clases, crear_indice_nombres, resolver_nombre


@dataclass(frozen=True)
class Entidad:
    iri: URIRef
    tipo: str
    dominio: tuple = ()
    rango: tuple = ()
    axiomas: tuple = ()


@dataclass(frozen=True)
class Fila:
    gold: Entidad | None
    pred: Entidad | None
    informe: tuple[str, str] | None = None


def nombre(termino):
    if isinstance(termino, URIRef):
        texto = str(termino)
        for prefijo, ns in (("xsd", "http://www.w3.org/2001/XMLSchema#"),
                            ("owl", str(OWL))):
            if texto.startswith(ns):
                return f"{prefijo}:{texto.removeprefix(ns)}"
        return texto.rstrip("/#").rsplit("#", 1)[-1].rsplit("/", 1)[-1] or texto
    return termino.n3()


def inventario(grafo):
    entidades = {}
    for rdf_tipo, tipo in ((OWL.ObjectProperty, "objeto"), (OWL.DatatypeProperty, "datos")):
        for iri in grafo.subjects(RDF.type, rdf_tipo):
            if isinstance(iri, URIRef):
                clave = (iri, tipo)
                entidades[clave] = Entidad(
                    iri, tipo, tuple(sorted(grafo.objects(iri, RDFS.domain), key=str)),
                    tuple(sorted(grafo.objects(iri, RDFS.range), key=str)),
                )
    clases = set(grafo.subjects(RDF.type, OWL.Class))
    for entidad in entidades.values():
        clases.update(entidad.dominio)
        if entidad.tipo == "objeto":
            clases.update(entidad.rango)
    for iri in clases:
        if isinstance(iri, URIRef) and iri != OWL.Thing:
            axiomas = tuple(
                (nombre(p), valor)
                for p in (RDFS.subClassOf, OWL.equivalentClass, OWL.disjointWith)
                for valor in sorted(grafo.objects(iri, p), key=str)
            )
            entidades[(iri, "clase")] = Entidad(iri, "clase", axiomas=axiomas)
    return entidades


TIPOS_PROPIEDAD = {"objeto": "ObjectProperty", "datos": "DatatypeProperty"}


def _resolver_par(nombres, indices, inventarios, tipos, archivo, avisos):
    """Resuelve Gold y Pred por separado. Ambos nombres deben ser unívocos."""
    par = []
    for lado, texto, indice, entidades in zip(("Gold", "Pred"), nombres, indices, inventarios):
        estado, candidatas = resolver_nombre(texto, indice)
        if estado == "única":
            iri = next(iter(candidatas))
            opciones = [entidades[(iri, t)] for t in tipos if (iri, t) in entidades]
            if len(opciones) == 1:
                par.append(opciones[0])
                continue
            estado = "tipo ambiguo o entidad fuera del inventario"
        avisos.append(f"{archivo.name}: {nombres[0]} ↔ {nombres[1]} · {lado} {estado}")
        return None
    return tuple(par)


def _indexar_informes(archivo, indices, inventarios, avisos):
    """Agrupa los estados por identidad OWL, aunque los CSV usen nombres distintos."""
    informes = defaultdict(set)
    columnas = ("GoldPredicate", "PredPredicate", "DomainStatus", "RangeStatus")
    for fila in leer_csv(archivo, columnas):
        nombres = (fila["GoldPredicate"], fila["PredPredicate"])
        par = _resolver_par(nombres, indices, inventarios, TIPOS_PROPIEDAD, archivo, avisos)
        if par is None:
            continue
        gold, pred = par
        tipo_csv = fila.get("PropertyType", "")
        if gold.tipo != pred.tipo or tipo_csv not in ("", TIPOS_PROPIEDAD[gold.tipo]):
            avisos.append(f"{archivo.name}: {nombres[0]} ↔ {nombres[1]} · tipo incompatible")
            continue
        clave = (gold.iri, pred.iri, gold.tipo)
        informes[clave].add((fila["DomainStatus"], fila["RangeStatus"]))

    univocos = {}
    for clave, estados in informes.items():
        if len(estados) == 1:
            univocos[clave] = next(iter(estados))
        else:
            gold_iri, pred_iri, _ = clave
            avisos.append(f"{archivo.name}: informes contradictorios para "
                          f"{nombre(gold_iri)} ↔ {nombre(pred_iri)}")
    return univocos


def _filas_comparadas(archivo, indices, inventarios, tipos, avisos, informes=None):
    """Conserva una fila por pareja y añade las entidades que quedaron sin pareja."""
    usadas = [set(), set()]
    resultado = []
    vistos = set()
    for fila in leer_csv(archivo, ("Gold_term", "Pre_term")):
        nombres = (fila["Gold_term"], fila["Pre_term"])
        par = _resolver_par(nombres, indices, inventarios, tipos, archivo, avisos)
        if par is None or par in vistos:
            continue
        vistos.add(par)
        gold, pred = par
        informe = None
        if informes is not None and gold.tipo == pred.tipo:
            informe = informes.get((gold.iri, pred.iri, gold.tipo))
        resultado.append(Fila(gold, pred, informe))
        for i, entidad in enumerate(par):
            usadas[i].add(entidad)
    for i, entidades in enumerate(inventarios):
        adicionales = sorted(
            (e for e in entidades.values() if e.tipo in tipos and e not in usadas[i]),
            key=lambda e: (nombre(e.iri).casefold(), str(e.iri), e.tipo),
        )
        resultado.extend(Fila(e, None) if i == 0 else Fila(None, e) for e in adicionales)
    return resultado


def cargar(args):
    """Lee los dos grafos y reúne las correspondencias, los estados y los avisos."""
    grafos = (
        leer_ontologia(args.referencia, args.formato_referencia),
        leer_ontologia(args.generada, args.formato_generada),
    )
    inventarios = tuple(inventario(grafo) for grafo in grafos)
    avisos = []
    indices_clases = tuple(crear_indice_clases(grafo) for grafo in grafos)
    clases = _filas_comparadas(args.clases, indices_clases, inventarios, ("clase",), avisos)

    tipos_owl = (OWL.ObjectProperty, OWL.DatatypeProperty)
    indices_propiedades = tuple(crear_indice_nombres(grafo, tipos_owl) for grafo in grafos)
    informes = _indexar_informes(args.dominios_rangos, indices_propiedades, inventarios, avisos)
    propiedades = _filas_comparadas(
        args.propiedades, indices_propiedades, inventarios, TIPOS_PROPIEDAD, avisos, informes
    )
    return grafos, clases, propiedades, avisos


def indexar_parejas_univocas(parejas):
    """Identifica cada pareja uno a uno por sus dos claves (lado, IRI)."""
    frecuencias = Counter((i, entidad.iri) for fila in parejas
                           for i, entidad in enumerate((fila.gold, fila.pred)))
    identidades = {}
    for fila in parejas:
        par = ((0, fila.gold.iri), (1, fila.pred.iri))
        if all(frecuencias[entrada] == 1 for entrada in par):
            for entrada in par:
                identidades[entrada] = par
    return identidades
