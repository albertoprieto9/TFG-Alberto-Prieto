"""Disposición de clases, ramas independientes y enlaces de subclase."""

from collections import Counter, defaultdict

from rdflib import URIRef
from rdflib.namespace import OWL, RDFS

from comparador.comparacion import indexar_parejas_univocas, nombre
from comparador.drawio.elementos import LADOS, Vista, bloque_texto, indicador_procedencia


ANCHO_CLASE = 180
ALTO_CLASE = 64
PASO_FILA = 156
ESPACIO_INDICADOR = 40
PASILLOS = (290, 1110)
ZONAS_JERARQUIA = ((155, 1), (700, 4), (1245, 1))
PASO_COLUMNA = 200
ANCHO_JERARQUIA = 1320
CABECERAS_JERARQUIA = (
    ("Gold · Sin pareja unívoca", "gold"),
    ("Parejas del CSV", "neutro"),
    ("Pred · Sin pareja unívoca", "pred"),
)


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
