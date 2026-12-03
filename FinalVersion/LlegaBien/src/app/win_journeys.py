"""Open the worker or HR view of the local journey demo from Tkinter."""

from pathlib import Path
from sqlite3 import Error as DatabaseError
import tkinter as tk
from tkinter import messagebox
import webbrowser

from src.app.estilo import GRIS_FONDO, boton_primario, boton_secundario, subtitulo, titulo_grande
from src.app.journey_server import DEMO_WORKERS, start_monitor


def open_win_journeys(parent):
    win = tk.Toplevel(parent)
    win.title("LlegaBien — Traslados")
    win.configure(bg=GRIS_FONDO)
    win.transient(parent)
    win.resizable(False, False)

    content = tk.Frame(win, bg=GRIS_FONDO, padx=30, pady=24)
    content.pack(fill="both", expand=True)
    titulo_grande(content, "Traslados ", "de ida y vuelta", tamano=22).pack(anchor="w")
    subtitulo(
        content, "Abre ambas vistas para probar los avisos, la encuesta al llegar y el plan de acción.", ancho=525
    ).pack(anchor="w", pady=(6, 18))

    def open_view(worker=None):
        try:
            monitor = getattr(parent, "journey_monitor", None)
            if monitor is None:
                output = Path(__file__).resolve().parents[2] / "output"
                output.mkdir(exist_ok=True)
                monitor = parent.journey_monitor = start_monitor(output / "traslados_demo.sqlite3")
            opened = webbrowser.open_new_tab(monitor.launch_link(worker))
        except (OSError, DatabaseError, webbrowser.Error):
            opened = False
        if not opened:
            messagebox.showerror("Traslados", "No se pudo abrir la vista local en el navegador.", parent=win)

    boton_primario(content, "Abrir panel de Recursos Humanos", open_view).pack(anchor="w")
    for worker_id, name in DEMO_WORKERS.items():
        boton_secundario(
            content, f"Abrir vista de {name}", lambda worker=worker_id: open_view(worker)
        ).pack(anchor="w", pady=(10, 0))
    subtitulo(
        content, "Demostración con perfiles ficticios. Mantén LlegaBien abierto para usar las vistas.", ancho=525
    ).pack(anchor="w", pady=(18, 0))
    win.bind("<Escape>", lambda _event: win.destroy())
    win.focus_set()
    return win
