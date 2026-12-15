"""Vista de restricciones y expresiones declaradas para las clases."""


from rdflib import BNode, URIRef
from rdflib.namespace import OWL, RDFS

from comparador.comparacion import nombre
from comparador.drawio.elementos import LADOS, Vista, bloque_texto
from comparador.drawio.expresiones import (
    AVISO_EXPRESION_RESUMIDA,
    PASO_EXPRESION,
    dibujar_expresion,
    expresion,
    leer_expresion,
)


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
