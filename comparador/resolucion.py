"""Identifica entidades por nombre local o etiqueta y conserva las ambigüedades."""


from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS


def crear_indice_nombres(grafo: Graph, tipos: tuple[URIRef, ...], *, iris_adicionales=()) -> dict:
    """Indexa nombres exactos de entidades declaradas y de las IRI adicionales.

    Conserva todas las candidatas y el motivo de cada coincidencia. No normaliza
    mayúsculas, espacios o signos; las etiquetas se comparan por su texto en
    cualquier idioma, ya que estos CSV no especifican un idioma.
    """
    entidades = {
        entidad for tipo in tipos for entidad in grafo.subjects(RDF.type, tipo)
        if isinstance(entidad, URIRef)
    }
    entidades.update(iri for iri in iris_adicionales if isinstance(iri, URIRef))
    indice = {}
    for entidad in sorted(entidades, key=str):
        iri = str(entidad)
        local = iri.rsplit("#", 1)[-1] if "#" in iri else iri.rstrip("/").rsplit("/", 1)[-1]
        nombres = [(local, "nombre local")]
        nombres.extend(
            (str(etiqueta), "rdfs:label")
            for etiqueta in grafo.objects(entidad, RDFS.label)
            if isinstance(etiqueta, Literal)
        )
        for nombre, motivo in nombres:
            if nombre:
                indice.setdefault(nombre, {}).setdefault(entidad, set()).add(motivo)
    return indice


def crear_indice_clases(grafo: Graph) -> dict:
    """Incluye clases nombradas usadas en el dominio o rango de propiedades."""
    mencionadas = set()
    for propiedad in grafo.subjects(RDF.type, OWL.ObjectProperty):
        mencionadas.update(grafo.objects(propiedad, RDFS.domain))
        mencionadas.update(grafo.objects(propiedad, RDFS.range))
    for propiedad in grafo.subjects(RDF.type, OWL.DatatypeProperty):
        mencionadas.update(grafo.objects(propiedad, RDFS.domain))
    return crear_indice_nombres(grafo, (OWL.Class,), iris_adicionales=mencionadas)


def resolver_nombre(nombre: str, indice: dict) -> tuple[str, dict]:
    """Devuelve el estado y todas las candidatas, sin elegir entre ambigüedades."""
    candidatas = indice.get(nombre, {})
    if not candidatas:
        return "sin resolver", candidatas
    if len(candidatas) > 1:
        return "ambiguo", candidatas
    return "única", candidatas


def consultar_propiedad(grafo: Graph, nombre: str, indice: dict) -> dict:
    """Consulta todos los dominios/rangos explícitos solo con resolución única.

    None significa consulta no realizada; una lista vacía significa que se
    consultó una propiedad identificada y no se encontraron esos triples.
    Conserva los términos RDF, incluidos los nodos en blanco.
    """
    estado, candidatas = resolver_nombre(nombre, indice)
    resultado = {
        "estado": estado, "candidatas": candidatas, "iri": None,
        "dominios": None, "rangos": None,
    }
    if estado == "única":
        iri = next(iter(candidatas))
        resultado.update(
            iri=iri,
            dominios=sorted(grafo.objects(iri, RDFS.domain), key=str),
            rangos=sorted(grafo.objects(iri, RDFS.range), key=str),
        )
    return resultado
