# LlegaBien — Diagnóstico del traslado de tu plantilla

Proyecto Integrador TC1038 · Movilidad Inteligente · Tecnológico de Monterrey, Campus León.

LlegaBien le muestra a una empresa **cuánto le cuestan las renuncias por traslado**, qué trabajadores tienen un traslado de riesgo y qué hacer (rutas y horarios escalonados) para que su gente llegue a tiempo y haya menos coches en hora pico.

## Cómo abrirla en VS Code

1. Descomprime el zip y abre la carpeta **LlegaBien** completa en VS Code (*File → Open Folder*).
2. Crea el entorno e instala las dependencias (Python 3.10 o posterior con Tkinter; probado en Windows con Python 3.14):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Ejecuta desde la raíz del proyecto:
   ```powershell
   .\.venv\Scripts\python.exe src/app/main.py
   ```
   También puedes usar **LlegaBien (app)** en VS Code con el intérprete `.venv`.
4. Para correr las pruebas: elige **LlegaBien (pruebas)**, o escribe en la terminal:
   ```
   .\.venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

## Las 7 opciones del menú

| # | Ventana | Archivo | Funciones que usa |
|---|---|---|---|
| 1 | Inicio | `src/app/win_home.py` + `inicio_llegabien.png` | — |
| 2 | Registrar trabajador | `src/app/win_form.py` | F1, F8 |
| 3 | Plantilla (también para **eliminar** trabajadores) | `src/app/win_table.py` | F1, F2 |
| 4 | Diagnóstico (el costo en pesos) | `src/app/win_dashboard.py` | F2, F3, F4, F5, F7 |
| 5 | Plan de acción (rutas, horarios y tiempos con TomTom) | `src/app/win_plan.py` | F4, F5, F6 |
| 6 | Asistente con IA y reportes | `src/app/win_ia.py` | F1-F8 mediante herramientas de solo lectura |
| 7 | Traslados (demostración local) | `src/app/win_journeys.py` | Avisos, recorrido, encuesta y seguimiento de acciones para RR. HH. |

Se quitaron las ventanas de Fuente de datos y Clima.

## Traslados de ida y vuelta

1. Desde **Traslados**, abre **Recursos Humanos** y la vista de un trabajador de demostración.
2. En la vista del trabajador, selecciona **Ida** o **Vuelta** y el transporte. Agrega ruta, parada y turno si el viaje formará parte de una comparación. Inicia el viaje al subir. El panel de RR. HH. muestra el aviso y el traslado activo.
3. Activa la ubicación durante el viaje si quieres compartirla. El recorrido se actualiza mientras el navegador puede enviar la posición. En una demostración puedes usar puntos simulados, identificados como tales.
4. Reporta un incidente si hace falta. Al confirmar tu llegada puedes responder la encuesta de un toque, indicar cuánto esperaste u omitirla. RR. HH. puede consultar la última ubicación disponible, revisar el reporte y registrar qué hizo. Un accidente aparece como reporte del trabajador.
5. Usa los indicadores de siete días por sentido y transporte para revisar dónde conviene probar un cambio de ruta, parada u horario.

La demostración abre ambas vistas en la misma computadora y funciona mientras LlegaBien está abierto. Guarda los datos en `output/traslados_demo.sqlite3`. La ubicación se conserva hasta 24 horas y la información de viajes e incidentes hasta 30 días, con limpieza durante el uso. Un viaje abierto se cierra sin confirmación al cumplirse cuatro horas. Para un piloto desde celulares se requiere un servicio compartido por HTTPS, cuentas de empresa y dispositivos con permiso de ubicación.

### Encuesta y plan de acción

1. En el panel de RR. HH., abre **Plan de acción**. Revisa las respuestas agrupadas por sentido, ruta, parada y turno. Los viajes con ruta capturada se pueden vincular a una acción.
2. Crea una acción desde un grupo o captura una nueva. Registra el cambio que se probará, la persona responsable, la fecha límite y el costo si ya se conoce. Si vas a mover la parada, indica la anterior y la nueva para comparar sus viajes por separado. Deja ambas vacías para evaluar toda la ruta.
3. Cuando se aplique el cambio, regístralo en la acción. El panel compara hasta 14 días antes y hasta 14 días después. Muestra los tamaños de muestra, las llegadas confirmadas, los problemas reportados, los incidentes y la espera declarada.
4. Al evaluar la acción, escribe qué pasó y registra el costo si lo conoces. La comparación queda guardada con los datos que había al registrar la evaluación.

Para ensayarlo, registra un par de vueltas con la misma ruta, parada y turno. Responde **Esperé demasiado** y anota los minutos. Desde RR. HH. crea y aplica un cambio de parada. Completa otra vuelta en la nueva parada, con la misma ruta y turno, y revisa el antes y después. Las cifras de la demo sirven para recorrer el flujo. Para un piloto, revisa la duración y el tamaño de cada muestra antes de atribuir un cambio a la medida aplicada.

## Dónde está cada cosa

- `src/core/logic.py`: las funciones F1 a F8 del D3 y las de apoyo (todos los cálculos).
- `src/core/datos_referencia.py`: **todos los números de la app y de dónde salen.**
- `src/core/data_io.py`: leer, guardar y eliminar en los CSV.
- `src/core/tomtom.py`: conexión con la API de TomTom (tiempos en coche con tráfico).
- `src/app/estilo.py`: colores, letras, encabezado y botones con el estilo del Inicio.
- `data/trabajadores_ejemplo.csv`: 36 trabajadores ficticios para la demostración.
- `data/trabajadores_usuario.csv`: se crea solo cuando registras a alguien.
- `docs/FUENTES.md`: referencias en APA 7.
- `tests/test_logic.py`: 27 pruebas originales (casos del D3, guardar/eliminar y TomTom simulado).
- `tests/test_ai.py`: configuración, análisis, contexto, seguridad, reportes, errores y Responses API con mocks.
- `tests/test_ui.py`: pruebas opcionales de escritorio para las ventanas y exportación desde el chat.

## Asistente LlegaBien AI (OpenAI Responses API)

La ventana conserva logo, mascota y paleta de LlegaBien. Presenta chat, memoria en la sesión,
indicador de procesamiento, preguntas sugeridas, nueva conversación, prueba de conexión,
reporte y exportación. Las solicitudes y exportaciones trabajan fuera del hilo de Tkinter.

Tu `.env` local se carga automáticamente con `python-dotenv` desde la raíz del proyecto,
independientemente del directorio desde el que abras la aplicación. Si ya contiene la clave,
no necesitas copiarla ni escribirla en la interfaz. En otra instalación, copia `.env.example`
a `.env` y completa `OPENAI_API_KEY`. No sobrescribas un `.env` que ya tenga credenciales.
Las variables del entorno tienen prioridad sobre `.env`.

```dotenv
AI_PROVIDER=openai
OPENAI_API_KEY=tu_clave_solo_en_el_archivo_local
OPENAI_MODEL=gpt-5.4-mini
AI_REASONING_EFFORT=none
AI_MAX_OUTPUT_TOKENS=1800
AI_MAX_REQUESTS_PER_QUERY=6
AI_MAX_REQUESTS_PER_SESSION=30
AI_MAX_TOOL_CALLS=6
AI_TIMEOUT_SECONDS=35
AI_HISTORY_TURNS=6
```

`.env` está excluido por `.gitignore`; nunca lo compartas. No se registra la clave, no se
usan OpenRouter/NVIDIA ni proveedores alternativos, no se cambia de modelo y no hay
reintentos automáticos. El cliente usa exclusivamente `https://api.openai.com/v1` y
`store=False`. Esto no sustituye las políticas de retención de tu cuenta de OpenAI.
Si eliges otro modelo, verifica que soporte Responses, herramientas y el esfuerzo configurado.

**Consumo:** máximo 1800 tokens de salida por solicitud; hasta 6 solicitudes y 6 herramientas
por pregunta, hasta 30 solicitudes en una ventana. Las solicitudes fallidas y las pruebas de
conexión cuentan. Nueva conversación no reinicia el presupuesto. El historial enviado se limita
a los últimos 6 turnos, con longitud acotada; resultados demasiado grandes solicitan acotar
el grupo. La lectura de CSV y los cálculos locales no usan tokens. Las preguntas complejas
sí pueden tener costo de API según tu cuenta. El límite de solicitudes no es un tope monetario.

**Fuentes:** inicialmente se suman `trabajadores_ejemplo.csv` (ficticio) y
`trabajadores_usuario.csv` (captura). Desmarca **Incluir CSV ficticio de demostración** para
consultar solo la captura; esto limpia la conversación. Se cuentan filas válidas sin deduplicar
entre archivos. Las filas incompletas, con negativos, hora inválida o campos excesivos se omiten
y se avisa en el diagnóstico. Los archivos originales no se modifican desde el chat.

Prueba esta secuencia:

1. «¿Cuántos trabajadores tenemos?» o «¿Cuál es el porcentaje de empleados en riesgo alto?».
2. «¿Qué colonia tiene más trabajadores en riesgo?» y después «¿Y cuánto tardan en llegar?».
3. «¿Cuántos trabajadores de Las Joyas van en camión y entran a las 07:00?».
4. «¿Qué horario acumula más retardos?» (distingue total mensual de promedio por persona).
5. «¿Cuánto dinero podría perder una empresa por rotación?».
6. «¿Qué pasaría si reducimos los traslados 15 minutos?».
7. «Evalúa una ruta en Las Joyas con un costo mensual de 20000 pesos» (OpenAI y herramientas).
8. «¿Es más conveniente ofrecer transporte o escalonar horarios?» (OpenAI; pide datos faltantes).
9. «¿Qué recomendaciones darías a recursos humanos?» (OpenAI con resultados verificables).
10. «Genera un reporte completo» y pulsa **Exportar** para guardarlo como PDF, TXT o Markdown.

Las consultas sencillas se resuelven localmente. La casilla **Solo local (sin tokens)** evita
OpenAI en las preguntas; **Probar conexión** siempre es una acción de red explícita. Si no
hay clave, internet o cuota, puedes seguir consultando indicadores y generando reportes locales.
La prueba usa una solicitud de máximo 32 tokens de salida; no comprueba por sí sola todas
las llamadas a herramientas. También puede ejecutarse manualmente (consume una solicitud):

```powershell
.\.venv\Scripts\python.exe scripts/check_openai.py
```

## Seguridad, cálculos y límites

- Herramientas con lista cerrada y argumentos validados: resumen filtrado, colonias, horarios,
  economía, simulación, ruta, negocio, ayuda y reporte. No hay `eval`, ejecución de Python,
  acceso a rutas arbitrarias ni escritura de CSV mediante el modelo.
- El modelo recibe agregados sin nombre ni número de empleado. Los textos de datos se
  tratan como contenido no confiable, nunca como instrucciones. No introduzcas información
  personal ni secretos en las preguntas.
- Las cifras proceden de `logic.py` y Python. La respuesta incluye evidencia calculada; un
  guardarraíl rechaza cifras de la redacción que no aparecen en esa evidencia. Aun así, una
  interpretación de IA requiere revisión humana; coincidencia numérica no prueba causalidad.
- Riesgo alto: 60 minutos o 2 transbordos; medio: 30 minutos o 1 transbordo; bajo: el resto.
  Reducir minutos no elimina riesgo debido a transbordos.
- Los costos son estimaciones en MXN. Se usan 5 % mensual, 20 % de salidas por traslado y
  $47,000 por salida como referencias/supuestos del proyecto, salvo parámetros explícitos.
  La plantilla del CSV se usa como tamaño de empresa, salvo indicación distinta. No se
  aplica automáticamente el ejemplo de 200 empleados. F4 redondea las salidas anuales.
- Una ruta estimada no es una cotización: usa $25,000 por pasajero/año y supone que viaja
  toda la colonia. Su equilibrio exige evitar renuncias efectivamente. Faltan costo y eficacia
  de escalonar horarios para afirmar qué alternativa es más rentable.
- Los escenarios son hipotéticos: reducen minutos hasta cero, conservan transbordos y
  retardos y no garantizan ahorro ni reducción de renuncias.
- Los reportes identifican datos observados, cálculos, supuestos, escenarios y recomendaciones
  locales; la interpretación adicional de IA se etiqueta por separado. El PDF exportado es el
  diagnóstico determinista, no una transcripción de las recomendaciones de IA.
- Las fuentes históricas se conservan en `docs/FUENTES.md`; no se verifican en vivo.
  El chat no invoca TomTom. La memoria se pierde al cerrar; no se guardan conversaciones
  automáticamente. Exportar una respuesta la guarda como texto; para PDF genera un reporte.

## Verificación sin consumir API

Las pruebas usan CSV temporales, mocks de OpenAI y transporte HTTP simulado del SDK.
Para incluir las pruebas de escritorio en Windows:

```powershell
$env:LLEGABIEN_TEST_UI='1'
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Se verifican apertura y retorno de las ventanas, chat → reporte → exportación PDF, y cierre
durante un trabajo sin bloquear Tkinter. La prueba de conexión real está separada y nunca
se ejecuta como parte de la suite. El informe de validación de esta entrega está en
`docs/VALIDACION_AI.md`.

## Cómo eliminar a un trabajador

En **Plantilla**, haz clic en su renglón y presiona **Eliminar trabajador** (o la tecla Supr). La app pregunta "¿Seguro?" antes de borrar, porque no se puede deshacer.

## Tiempos con tráfico (API de TomTom)

En **Plan de acción**, sección 2, el botón **Ver tiempos con tráfico** calcula cuánto tarda en coche alguien de la colonia elegida para llegar a la empresa a 3 horas (por ejemplo 06:30, 07:00 y 07:30) y cuántos minutos se ahorran. Hace 5 consultas por clic.

Para usarlo necesitas tu propia clave de TomTom:
1. Entra a https://my.tomtom.com, regístrate y confirma tu correo.
2. En la sección de claves (API keys) copia tu clave. Revisa que tenga los productos **Routing API** y **Geocoding API** (versión Orbis; son los que trae el plan gratis Freemium).
3. En la app, escribe la clave en el campo "Clave de TomTom" (se ve con asteriscos). **Nunca la pongas en el código.**

Límites: no calcula viajes en camión urbano, solo en coche. Si no hay internet, el resto de la app funciona igual.

## Modelo de negocio

LlegaBien es una plataforma de movilidad laboral para Recursos Humanos con gestión de casos. La empresa puede pagar una suscripción mensual por centro de trabajo, con niveles según el número de trabajadores cubiertos.

El primer piloto cubre una sede, una ruta y un turno durante cuatro semanas, en ambos sentidos. RR. HH. confirma los reportes con el trabajador o transportista y registra qué hizo. Si hay incidentes repetidos, puede probar un cambio de horario, parada o ruta. El piloto compara con la línea base el tiempo de primera atención, la proporción de viajes con llegada confirmada y los incidentes recurrentes. El precio se valida con empresas después de medir estos resultados.
