"""Vista experimental por bloques de propiedades con un mismo dominio."""

import textwrap
from collections import defaultdict
from dataclasses import dataclass
from html import escape

from rdflib import BNode, URIRef

from comparador.comparacion import indexar_parejas_univocas, nombre
from comparador.drawio.elementos import (
    COLORES_INDICADOR,
    LADOS,
    Vista,
    bloque_texto,
    con_etiqueta,
    indicador_procedencia,
)
from comparador.drawio.expresiones import leer_expresion
from comparador.drawio.propiedades import (
    dibujar_propiedad,
    extremo_simple,
    extremos_nombrados,
    resumen_propiedad,
)


MAX_ENLACES_POR_BLOQUE = 5


def _admite_bloque(propiedad):
    """Una propiedad parcial puede acompañar la flecha del otro lado mediante una nota."""
    if extremos_nombrados(propiedad):
        return True
    falta_extremo = not propiedad.dominio or not propiedad.rango
    extremos = propiedad.dominio + propiedad.rango
    return propiedad.tipo == "objeto" and falta_extremo and all(isinstance(v, URIRef) for v in extremos)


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
        self.parejas_clases = indexar_parejas_univocas([f for f in clases if f.gold and f.pred])
        self.parejas_propiedades = indexar_parejas_univocas([f for f in propiedades if f.gold and f.pred])

    def nodo_clase(self, lado, iri):
        return self.parejas_clases.get((lado, iri), ((lado, iri),))

    def enlaces_de_fila(self, fila):
        """Comparte la flecha solo si la propiedad y sus dos extremos se corresponden en orden."""
        enlaces = []
        for lado, entidad in enumerate((fila.gold, fila.pred)):
            if entidad and extremos_nombrados(entidad):
                enlaces.append(EnlaceDominio(
                    origen=self.nodo_clase(lado, entidad.dominio[0]),
                    destino=self.nodo_clase(lado, entidad.rango[0]),
                    propiedades=((lado, entidad.iri),),
                ))
        if len(enlaces) == 2:
            gold, pred = enlaces
            mismo_recorrido = gold.origen == pred.origen and gold.destino == pred.destino
            if mismo_recorrido and gold.propiedades[0] in self.parejas_propiedades:
                return [EnlaceDominio(gold.origen, gold.destino, gold.propiedades + pred.propiedades)]
        return enlaces

    def cabecera(self, titulo, y):
        lineas = textwrap.fill(titulo, 82)
        alto = 20 * (lineas.count("\n") + 1) + 16
        self.caja("", 40, y, 1240, alto, tono="neutro")
        self.texto(lineas, 46, y, 784, alto, 15, True)
        self.texto("Comparación de propiedades", 852, y, 420, alto, 14, True)
        return y + alto + 12

    def dibujar_nota(self, fila, y, detalle=""):
        nombres = [f"{LADOS[i]}:{nombre(e.iri)}" for i, e in enumerate((fila.gold, fila.pred)) if e]
        titulo = " ↔ ".join(nombres)
        if len(nombres) == 1:
            detalle = "Sin pareja resuelta en el CSV."
        elif (0, fila.gold.iri) not in self.parejas_propiedades:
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

    def dibujar_relacion(self, origen, destino, props, puertos, puntos=(), ajuste=(0, 0)):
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

    def describir_diferencia(self, fila, enlaces):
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

    def dibujar_bloque(self, filas, y):
        """Un dominio común y hasta cinco destinos, incluido un posible bucle."""
        origen = filas[0][1].origen
        lados = {i for _, enlace in filas for i, _ in enlace.propiedades}
        fuente = "Gold y Pred" if len(lados) == 2 else LADOS[next(iter(lados))].title()
        titulo = " / ".join(dict.fromkeys(nombre(iri) for i, iri in origen if i in lados))
        y = self.cabecera(f"{titulo}   ·   Dominio declarado en {fuente}", y)
        destinos, bucle = [], None
        for fila, enlace in sorted(filas, key=lambda par: par[1].destino != origen):
            fin = self.dibujar_nota(fila, y, self.describir_diferencia(fila, [enlace]))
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
            self.dibujar_relacion(caja, caja, enlace.propiedades, (.2, 0, .8, 0), ((104, cima), (236, cima)))
        for j, (enlace, cy) in enumerate(destinos):
            destino = self.caja_clase(enlace.destino, 610, cy)
            puerto = (j + .5) / len(destinos)
            inicio = centro + (puerto - .5) * 66
            # Los destinos más alejados giran antes para no cruzar las otras ramas.
            giro = 298 + min(j, len(destinos) - 1 - j) * 15
            puntos = ((giro, inicio), (giro, cy)) if cy != inicio else ()
            ajuste = (min(abs(cy - inicio) / 2, 445 - giro), 0)
            self.dibujar_relacion(caja, destino, enlace.propiedades, (1, puerto, 0, .5), puntos, ajuste)
        return max(y, centro + 46) + 10

    def dibujar_contraste(self, fila, enlaces, y):
        """Mantiene juntos los dos lados de una pareja con recorridos diferentes."""
        a, b = enlaces
        inversos = a.origen == b.destino and a.destino == b.origen and a.origen != a.destino
        titulo = "Sentidos opuestos" if inversos else "Dominios en comparación"
        dominios = " / ".join(dict.fromkeys(nombre(e.dominio[0]) for e in (fila.gold, fila.pred)))
        y = self.cabecera(f"{dominios}   ·   {titulo}", y)
        fin = self.dibujar_nota(fila, y + 18, self.describir_diferencia(fila, enlaces))
        if inversos:
            izq = self.caja_clase(a.origen, 60, y + 86, 128)
            der = self.caja_clase(a.destino, 610, y + 86, 128)
            self.dibujar_relacion(izq, der, a.propiedades, (1, .25, 0, .25))
            self.dibujar_relacion(der, izq, b.propiedades, (0, .75, 1, .75))
            return max(fin, y + 165) + 10

        if any(e.origen == e.destino for e in enlaces):
            for enlace in enlaces:
                if enlace.origen == enlace.destino:
                    caja = self.caja_clase(enlace.origen, 60, y + 121)
                    self.dibujar_relacion(caja, caja, enlace.propiedades, (.2, 0, .8, 0),
                                  ((104, y + 45), (236, y + 45)))
                    y += 170
                else:
                    self.dibujar_relacion(self.caja_clase(enlace.origen, 60, y + 52),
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
            self.dibujar_relacion(izq, der, enlace.propiedades,
                          (1, puerto if comun_izq else .5, 0, puerto if comun_der else .5), puntos)
        return max(fin, y + 200) + 10

    def dibujar_expresion_simple(self, i, entidad, extremos, y):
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
                caja = self.caja_clase(self.nodo_clase(i, miembro.termino), x, cy)
                if len(grupo) > 1:
                    self.flecha(operador, caja, lado, tipo="miembro",
                                puertos=(j, (n + .5) / len(grupo), 1 - j, .5))
                else:
                    raices.append(caja)
                    if exp.hijos:
                        etiqueta = "Unión" if exp.forma == "⨆" else "Intersección"
                        self.texto(f"{etiqueta} de una clase", x, cy + 33, 220, 20, 12)
        self.dibujar_relacion(*raices, ((i, entidad.iri),), (1, .5, 0, .5))
        return y + alto

    def dibujar_caso_especial(self, fila, y):
        """Conserva las declaraciones parciales, los atributos y los grupos anónimos."""
        presentes = [(i, e) for i, e in enumerate((fila.gold, fila.pred)) if e]
        descripciones = []
        for i, e in presentes:
            descripciones.append(LADOS[i].title() + " · " + resumen_propiedad(self.grafos[i], e).split("\n", 1)[1])
        fin = self.dibujar_nota(fila, y + 10, "\n".join(descripciones))
        for i, e in presentes:
            g = self.grafos[i]
            lado = LADOS[i]
            if len(presentes) > 1:
                self.texto(lado.title(), 48, y, 80, 24, 13, True)
                y += 24
            if e.tipo == "objeto" and len(e.dominio) == len(e.rango) == 1:
                extremos = [leer_expresion(g, v) for v in (e.dominio[0], e.rango[0])]
                if all(extremo_simple(exp) for exp in extremos):
                    y = self.dibujar_expresion_simple(i, e, extremos, y)
                    continue
            y += dibujar_propiedad(self, g, e, lado, 138, y, self.parejas_clases)
        return max(y, fin) + 14

    def _dibujar_leyenda(self):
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

    def _agrupar_filas(self, propiedades):
        """Separa los recorridos simples de los contrastes y los casos sin dos extremos."""
        grupos, contrastes, otros = defaultdict(list), [], defaultdict(list)
        for fila in propiedades:
            enlaces = self.enlaces_de_fila(fila)
            entidades = [e for e in (fila.gold, fila.pred) if e]
            if len(enlaces) == 1 and all(_admite_bloque(e) for e in entidades):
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

        return grupos, contrastes, otros

    def dibujar(self, propiedades, avisos):
        self._dibujar_leyenda()
        grupos, contrastes, otros = self._agrupar_filas(propiedades)
        y = 150
        for filas in grupos.values():
            # Separar recorridos paralelos y limitar la longitud de los ramales.
            bloque, destinos = [], set()
            for fila, enlace in filas:
                if enlace.destino in destinos or len(bloque) == MAX_ENLACES_POR_BLOQUE:
                    y = self.dibujar_bloque(bloque, y)
                    bloque, destinos = [], set()
                bloque.append((fila, enlace))
                destinos.add(enlace.destino)
            y = self.dibujar_bloque(bloque, y)
        for fila, enlaces in contrastes:
            y = self.dibujar_contraste(fila, enlaces, y)
        for titulo, filas in otros.items():
            y = self.cabecera(titulo, y)
            for fila in filas:
                y = self.dibujar_caso_especial(fila, y)
        self.texto("Estados del CSV por extremo · tp = acierto · fp = falso positivo · fn = falso negativo · mismatch = valores distintos.",
                   40, y, 1240, 32, 13)
        if avisos:
            bloque_texto(self, "Revisar correspondencias\n" + "\n".join(avisos), 40, y + 40, 1240)
