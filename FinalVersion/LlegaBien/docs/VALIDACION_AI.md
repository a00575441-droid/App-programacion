# Validación de LlegaBien AI

Entrega: 19 de noviembre de 2026. Entorno: Windows, Python 3.14.10, Tkinter,
SDK oficial OpenAI 2.54.0, python-dotenv 1.2.4 y ReportLab 4.5.1 en `.venv`.

## Resultado verificado

- **68 pruebas aprobadas**, incluyendo las 27 originales, 38 de IA/análisis y 3 de escritorio.
- Compilación de `src`, `scripts` y `tests` sin errores (`compileall`).
- `pip check`: sin dependencias incompatibles.
- Una única solicitud real de conexión a Responses API con **gpt-5.4-mini** respondió
  correctamente. Máximo configurado de salida: 32 tokens, razonamiento `none`, `store=False`,
  sin reintentos y sin mostrar credenciales. No se cambió de modelo.
- El resto de las pruebas usa mocks; una de ellas recorre la serialización HTTP real del SDK
  con `httpx.MockTransport`, incluyendo llamadas y resultados de herramientas.
- PDF local generado en `output/pdf/diagnostico_llegabien.pdf`, renderizado con Poppler y
  revisado visualmente en sus tres páginas: tablas, acentos, márgenes y numeración legibles.
- Revisión visual del asistente abierto y prueba por clic de consulta local y reporte.

## Evidencia numérica de los CSV de esta entrega

| Indicador | Resultado |
|---|---:|
| Registros válidos totales | 37 |
| Registros ficticios del ejemplo | 36 |
| Registros de captura del usuario | 1 |
| Riesgo alto | 16 (43.24 %) |
| Riesgo medio | 15 (40.54 %) |
| Riesgo bajo | 6 (16.22 %) |
| Traslado promedio | 51.11 minutos |
| Retardos mensuales acumulados | 67 |
| Colonia con mayor conteo en riesgo alto | Las Joyas (11 de 12) |
| Traslado promedio en Las Joyas | 74.17 minutos |

Son descripciones de los archivos, incluyendo los datos ficticios, no resultados comprobados
de una empresa. Los datos del CSV se vuelven a leer en cada consulta. La casilla de fuentes
permite excluir la demostración.

## Cobertura

- Configuración, límites, prioridad del entorno y representación sin credenciales.
- CSV con BOM, campos ausentes, números negativos, horas inválidas y archivos inexistentes.
- Filtros combinados por colonia, medio y hora; grupos sin registros y colonia desconocida.
- Riesgo, porcentajes, promedios, colonias y diferencia entre retardos totales y promedio.
- F4 y F6, validación de parámetros económicos y equilibrio sin rentabilidad garantizada.
- Simulación con minutos limitados a cero y transbordos preservados, sin escritura de CSV.
- Memoria de colonia entre preguntas, reinicio e historial acotado.
- Herramientas permitidas, argumentos inválidos e intento de invocar borrado desde el modelo.
- Ausencia de identificadores en agregados, herramientas y reportes.
- Rechazo de cifras de la redacción que no aparecen en los resultados calculados.
- Límites de solicitudes, herramientas y sesión, incluyendo intentos fallidos.
- Manejo de 401, 429, cuota insuficiente, modelo no disponible, conexión y timeout.
- Reportes filtrados, escenarios y parámetros económicos personalizados; PDF/TXT/Markdown.
- Apertura y retorno de Inicio, Registro, Plantilla, Diagnóstico y Plan de acción.
- Chat → reporte → diálogo de exportación simulado → archivo PDF válido.
- Temporizador de Tk activo mientras trabaja el hilo; cierre seguro durante una operación.

## Reproducir la suite

Desde la raíz del proyecto, en PowerShell:

```powershell
$env:LLEGABIEN_TEST_UI='1'
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q src scripts tests
.\.venv\Scripts\python.exe -m pip check
```

Sin `LLEGABIEN_TEST_UI=1`, se ejecutan las 65 pruebas sin escritorio y se omiten las 3 de Tk.
Ninguna prueba automatizada usa la clave ni consume tokens.

## Qué no se verificó en vivo

- El ciclo completo de herramientas con el servidor real de OpenAI se verificó con mocks,
  para respetar la instrucción de efectuar únicamente una prueba real mínima. La prueba real
  confirma autenticación, acceso al modelo y Responses API; no garantiza cualquier consulta.
- No se hicieron solicitudes reales a TomTom ni se comprobaron de nuevo las fuentes históricas.
- No se verificaron datos empresariales, cotizaciones ni eficacia de rutas o cambios de turno.
  Los costos y ahorros hipotéticos no son pérdidas ni beneficios observados.
- El guardarraíl de cifras y la evidencia reducen errores, pero no prueban que toda interpretación
  de IA sea correcta; una recomendación requiere revisión humana y medición del piloto.

## Archivos de la implementación

Ventana y menú: `src/app/win_ia.py`, `src/app/main.py`.

Nuevos módulos: `src/core/ai_config.py`, `ai_analytics.py`, `ai_tools.py`, `ai_assistant.py`,
`ai_format.py`, `ai_reports.py`. Reutilizan `logic.py` y las referencias existentes.

Validación de lectura: `src/core/data_io.py`. `src/core/tomtom.py` solo actualiza una referencia
obsoleta en su documentación; no cambia la integración.

Configuración y ejecución: `.env.example`, `.gitignore`, `requirements.txt`,
`.vscode/settings.json`, `.vscode/launch.json`, `scripts/check_openai.py`.

Pruebas y documentación: `tests/test_ai.py`, `tests/test_ui.py`, `README.md`,
`docs/README_EQUIPO.md`, este informe. Los CSV y `.env` originales no se modificaron.

## Ejecutar LlegaBien

```powershell
.\.venv\Scripts\python.exe src/app/main.py
```

Entra a Asistente con IA, consulta el total, genera el reporte y pulsa Exportar.
