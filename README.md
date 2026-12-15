# Visualizador de diferencias entre ontologías

Prototipo del TFG de Alberto Prieto Fernández en la ETSIINF de la Universidad Politécnica de Madrid. Genera diagramas editables en draw.io para comparar una ontología de referencia (Gold) con una generada automáticamente (Pred).

## Ejecución con Poetry

Requiere Python 3.12 o 3.13 y Poetry 2.x. Instala Poetry siguiendo su
[documentación oficial](https://python-poetry.org/docs/#installation).
Desde la carpeta del repositorio, ejecuta:

```powershell
poetry install
poetry run python modelo_dos_vistas.py
```

Si el instalador de Windows no añadió Poetry al PATH de tu terminal, utiliza:

```powershell
& "$env:APPDATA\Python\Scripts\poetry.exe" install
& "$env:APPDATA\Python\Scripts\poetry.exe" run python modelo_dos_vistas.py
```

`pyproject.toml` declara las dependencias y las versiones de Python admitidas.
`poetry.lock` fija las versiones resueltas. Poetry instala las dependencias y
ejecuta los scripts dentro de un entorno virtual. El proyecto usa
`package-mode = false` para ejecutar sus scripts desde el repositorio.

## Diagrama de comparación

El resultado es `salidas/modelo_dos_vistas.drawio`, con cuatro pestañas. Ábrelo desde
**Archivo → Abrir** en draw.io.

- **Jerarquía de clases.** Gold queda a la izquierda, Pred a la derecha y las parejas
  unívocas del CSV en el centro. El triángulo hueco apunta a la superclase. El naranja
  indica un axioma explícito de Gold, el azul uno de Pred y el verde uno declarado en
  ambos lados. Las dos casillas junto al origen de la flecha permiten leer esa misma
  información sin color. Se rellena la izquierda si Gold declara la relación y la
  derecha si la declara Pred. Una caja con dos nombres indica una pareja del CSV,
  aunque solo una ontología declare la relación.
  Las parejas múltiples conservan un nodo separado por IRI y se enlazan
  en gris. Si hay varias ramas independientes, se aprovecha el ancho colocándolas
  en paralelo y repartiendo las clases aisladas en una cuadrícula por procedencia.
  El enlace «Ver axiomas de clase» abre el detalle.
- **Propiedades por dominio.** Agrupa primero por el único dominio nombrado de Pred y
  usa Gold cuando Pred carece de uno. Las dos columnas alinean las parejas del CSV.
  La flecha de objeto va del dominio al rango declarado. Si se declaran ambos y
  alguno es una unión (⨆) o intersección (⨅) de dos a diez clases nombradas, la
  flecha conecta con el círculo del grupo. Las ramas discontinuas indican sus
  miembros. Si la lista contiene una sola clase, se muestra con una nota.
  Los atributos con dominio y rango nombrados aparecen debajo de su clase.
  Los estados del informe se copian del CSV correspondiente.
- **Axiomas de clase.** Muestra las restricciones y expresiones de clase por
  procedencia. Una restricción de objeto simple con una clase nombrada como destino
  se representa mediante una flecha discontinua. El rótulo combina `sub` (subclase)
  o `eq` (equivalencia) con `some` (existencial) o `all` (universal).
  Si el OWL declara ambos axiomas, se conservan las dos flechas.
  Incluye un enlace de vuelta a la jerarquía.
- **Propiedades · Experimental.** Reúne las flechas en bloques por dominio.
  Las cajas con degradado representan parejas unívocas de clases. Las dos casillas
  indican qué OWL aporta cada recorrido, con Gold a la izquierda y Pred a la derecha.
  La columna derecha identifica cada propiedad o pareja y muestra los estados del
  informe cuando se han podido asociar. El enlace «Vista por filas» abre la vista
  anterior para contrastar las declaraciones.

La vista experimental comparte una flecha verde cuando la pareja de propiedades
es unívoca y tanto los dominios como los rangos nombrados forman parejas unívocas
en el mismo sentido. Los sentidos opuestos se dibujan por separado. Un bucle
indica que dominio y rango son la misma clase. Si falta un extremo en uno de los
OWL, se indican las declaraciones disponibles y se evita inventar una conexión.
Los bloques de dominio reúnen hasta cinco recorridos. Al repetirse un destino o
superarse ese límite se inicia otro bloque. Los atributos y las expresiones
complejas se agrupan por separado.

Las clases y propiedades con códigos como `SWO_9001002` muestran también su
`rdfs:label` cuando está disponible en esa ontología. Se priorizan las etiquetas
en español, luego en inglés, sin idioma y por último en otros idiomas.
En las cajas de clase se pueden consultar la IRI completa y la etiqueta
al pasar el cursor.

Las restricciones de objeto `some` y `all`, las uniones y las intersecciones tienen
representación gráfica para expresiones acotadas. Las uniones e intersecciones
simples con hasta diez clases se dibujan en filas de hasta cinco en los axiomas
de clase. En propiedades con ambos extremos declarados se distribuyen a los lados
de la flecha. Los casos fuera del alcance del dibujo se muestran como resumen.
En grafos densos, la disposición
puede requerir ajustes manuales.

## Generar AWO, SWO, VGO y ODRL

El repositorio incluye los archivos del ejemplo AWO. Para generar también SWO,
VGO y ODRL se necesita una copia local del benchmark CQ4OE. Desde el repositorio,
genera AWO con `poetry run python modelo_dos_vistas.py`. Para los otros tres,
cambia `C:\ruta\cq4oe-benchmark\CQ2Onto` por la ruta real de la carpeta `CQ2Onto`
y pega el bloque completo en PowerShell.

```powershell
$base = (Resolve-Path 'C:\ruta\cq4oe-benchmark\CQ2Onto' -ErrorAction Stop).Path
$modelo = 'agent/qwen_qwen3.6-27b'

foreach ($caso in 'swo', 'vgo', 'odrl') {
    $informes = "$base/03_evaluation_results/$modelo/$caso"
    $argumentos = @(
        '--referencia', "$base/00_gold_standard/$caso/ontology/sub_${caso}.owl"
        '--generada', "$base/01_predictions/$modelo/ontology/${caso}_cq2onto_agent_ontology.owl"
        '--clases', "$informes/01_class/class_best_matching.csv"
        '--propiedades', "$informes/02_property/property_best_matching.csv"
        '--dominios-rangos', "$informes/03_triple/triple_layer3_pairs.csv"
        '--salida', "salidas/modelo_dos_vistas-$caso.drawio"
    )
    poetry run python modelo_dos_vistas.py @argumentos
    if ($LASTEXITCODE -ne 0) { throw "Falló $caso." }
}
```

Las salidas son `modelo_dos_vistas.drawio` para AWO y los archivos con sufijo
`-swo`, `-vgo` y `-odrl` para los demás casos. Todos se guardan en `salidas/`.

## Organización del código

El comando `modelo_dos_vistas.py` recoge las rutas de la terminal y llama a
`exportar_comparacion()`. El paquete `comparador/` contiene la implementación.

| Módulo | Responsabilidad |
|---|---|
| [entradas.py](comparador/entradas.py) | Leer los OWL y comprobar las columnas y filas de los CSV. |
| [resolucion.py](comparador/resolucion.py) | Localizar las IRI por nombre local o etiqueta y detectar ambigüedades. |
| [comparacion.py](comparador/comparacion.py) | Construir el inventario, emparejar entidades y asociar las evaluaciones. |
| [drawio/](comparador/drawio/) | Crear las páginas, las figuras y los enlaces del documento. |
| [exportacion.py](comparador/exportacion.py) | Coordinar la comparación y guardar el XML generado. |

Cada pestaña tiene un módulo en `comparador/drawio/`. La disposición de las
clases está en `jerarquia.py`, las filas por dominio en `dominios.py`, los
axiomas en `axiomas.py` y la comparación por bloques en `experimental.py`.
Las vistas comparten las figuras de `elementos.py`, las expresiones OWL de
`expresiones.py` y la representación de extremos de `propiedades.py`.

## Uso desde Python

Desde la carpeta del repositorio, `exportar_comparacion` recibe las rutas de los
dos archivos de ontología, los tres CSV y el archivo de salida. Devuelve la ruta
del `.drawio` generado y una tupla con los avisos de la comparación.

```python
from comparador.exportacion import exportar_comparacion

ruta, avisos = exportar_comparacion(
    referencia="datos/awo/awo-referencia.owl",
    generada="datos/awo/awo-generada.owl",
    clases="datos/awo/class_best_matching.csv",
    propiedades="datos/awo/property_best_matching.csv",
    dominios_rangos="datos/awo/triple_layer3_pairs.csv",
    salida="salidas/modelo_dos_vistas.drawio",
)
```

La lectura usa RDF/XML por defecto. Para una entrada en Turtle, indica
`formato_referencia="turtle"` o `formato_generada="turtle"`, según corresponda.
Los errores de entrada o de escritura se propagan a quien llama a la función.
El comando de terminal usa la misma función y muestra sus opciones con `--help`.
Los programas anteriores también pueden seguir importando la función desde
`modelo_dos_vistas`.

## Propuestas anteriores

```powershell
poetry run python modelo_filas.py
poetry run python modelo_diferencias.py
poetry run python modelo_por_clase.py
```

Cada script genera su archivo homónimo `.drawio` en `salidas/`.

| Script | Vista | Qué permite examinar |
| --- | --- | --- |
| `modelo_filas.py` | Flechas en paralelo | Comparar ambos lados en la misma fila. |
| `modelo_diferencias.py` | Matriz de cambios | Localizar qué campo cambia, dominio o rango, en una vista compacta. |
| `modelo_por_clase.py` | Agrupación por rango | Examinar qué propiedades llegan a la misma clase. |

Las implementaciones anteriores se conservan en [prototipos/](prototipos/).
Los tres comandos reutilizan la lectura y comparación de `comparador/` y las
funciones de dibujo de `prototipos/libro.py`. La vista principal prioriza las
propiedades emparejadas que requieren revisión. La pestaña **Detalle** reúne los
resultados del informe, las expresiones complejas y las filas que quedan fuera
de la vista principal. Usa `--filas N` para ajustar el máximo de propiedades
visibles, de 2 a 60, o `--help` para consultar las opciones de entrada y salida.

El ejercicio histórico `practica_drawio.py` conserva su comparación por texto
para reproducir el primer dibujo de AWO. Para comparar por IRI utiliza el
generador actual.

## Datos e interpretación

Por defecto, los scripts utilizan el caso *African Wildlife Ontology* de [CQ4OE](datos/awo/ORIGEN.md).
El CSV de clases del ejemplo añade una correspondencia manual entre `PlantParts`
y `PlantPart`, identificada mediante `Method=manual` y sin puntuación.

| Entrada | Información que aporta |
| --- | --- |
| `awo-referencia.owl` y `awo-generada.owl` | Entidades y declaraciones explícitas de dominio y rango. |
| `class_best_matching.csv` | Correspondencias entre clases. |
| `property_best_matching.csv` | Correspondencias entre propiedades. |
| `triple_layer3_pairs.csv` | Estados publicados de la comparación de dominio y rango. |

El generador busca los nombres de ambos CSV de propiedades en cada OWL por
nombre local de la IRI o por `rdfs:label`, con coincidencia exacta. Para asociar
los estados utiliza la IRI Gold, la IRI Pred y el tipo de propiedad. Por ejemplo,
en AWO la etiqueta `is eaten by` y el nombre local `isEatenBy` identifican la misma
propiedad Pred. Si falta `PropertyType` o está vacío, el tipo se obtiene de las
declaraciones OWL de ambos lados.

Las filas con los mismos estados para una pareja se consolidan. Si los estados
se contradicen, el generador conserva la pareja sin asignarle una evaluación y
emite un aviso. También avisa si un nombre es ambiguo, no se puede resolver o
el tipo del informe es incompatible con las declaraciones OWL.

En las tres propuestas anteriores, el naranja y el azul identifican elementos de Gold y Pred sin pareja resuelta, respectivamente. El verde indica una correspondencia del CSV. El rosa indica una diferencia detectada al comparar declaraciones explícitas y el ámbar indica una expresión que requiere revisión.

Las propiedades de objeto con un dominio y un rango nombrados y únicos se muestran con una flecha. Las propiedades de datos se identifican como atributos o mediante el nombre de la propiedad y su tipo de dato, según la vista. Las expresiones complejas se muestran en **Axiomas de clase** o en **Propiedades por dominio**, según el axioma al que pertenecen. Las propuestas anteriores las muestran en **Detalle**. Las correspondencias del CSV no constituyen axiomas de equivalencia OWL. El prototipo compara declaraciones explícitas y conserva los estados del informe sin recalcularlos.

## Comprobaciones y ejecución con Docker

```powershell
poetry check --lock
poetry run python -m unittest discover -s tests -v
```

Para ejecutar solo los casos extremos de CSV, usa
`poetry run python -m unittest tests.test_csv.CasosCSVTest -v`.
Las pruebas de exportación escriben en un directorio temporal.

Si prefieres ejecutar el generador con Docker, arranca Docker Desktop y ejecuta el servicio `lector` con el script deseado.

```powershell
docker compose -p tfg-prototipo run --build --rm lector python modelo_dos_vistas.py
```

La imagen Docker instala las dependencias con `requirements.txt`, que mantiene
las mismas versiones declaradas en `pyproject.toml`.
