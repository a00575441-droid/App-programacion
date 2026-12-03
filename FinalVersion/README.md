# LlegaBien · Entrega final

Prototipo de movilidad laboral del proyecto integrador TC1038 del Tecnológico de Monterrey, Campus León.

## Archivos de la entrega

| Archivo | Contenido |
| --- | --- |
| [Presentación en PDF](LlegaBien_presentacion.pdf) | Las 12 diapositivas que se usaron en la exposición. |
| [Presentación en PowerPoint](LlegaBien_presentacion.pptx) | Archivo original de la presentación. |
| [Código fuente](LlegaBien/) | Aplicación, recursos gráficos, datos de ejemplo, documentación y pruebas. |
| [ZIP del proyecto](LlegaBien.zip) | Los mismos archivos de la carpeta `LlegaBien`, listos para descargar. |

## Ejecutar en Windows

Abre la carpeta `LlegaBien` en VS Code y usa una terminal de PowerShell con Python 3.10 o posterior.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/app/main.py
```

Consulta el [README de la aplicación](LlegaBien/README.md) para recorrer la demostración de traslados, ejecutar las pruebas y configurar las integraciones opcionales. El archivo `.env.example` indica las variables de configuración.
