"""Chat LlegaBien. Solo el hilo principal toca Tk; los trabajos usan una cola."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText

from src.app.estilo import (BLANCO, FUENTE, GRIS, GRIS_BORDE, GRIS_FONDO, ROJO,
                            TINTA, VERDE, VERDE_CLARO, VERDE_OSCURO, boton_primario,
                            cargar_imagen, crear_ventana, linea, titulo_grande)
from src.core.ai_assistant import Assistant, AssistantError, Answer
from src.core.ai_analytics import Analytics
from src.core.data_io import RUTA_EJEMPLO, RUTA_USUARIO


def open_win_ia(parent):
    win, frm, back = crear_ventana(parent, "Asistente LlegaBien AI", "Asistente / Datos y decisiones",
                                   1000, 780, con_scroll=False)
    win.minsize(820, 650)
    assistant = Assistant()
    win.assistant = assistant
    results = queue.Queue()
    busy = False
    closed = False
    poll_id = None
    last_answer = None

    header = tk.Frame(frm, bg=GRIS_FONDO)
    header.pack(fill="x")
    win.mascota = cargar_imagen("mascota_chat.png")
    if win.mascota:
        win.mascota = win.mascota.subsample(max(1, (win.mascota.width() + 95) // 96))
        tk.Label(header, image=win.mascota, bg=GRIS_FONDO).pack(side="left", padx=(0, 16))
    intro = tk.Frame(header, bg=GRIS_FONDO)
    intro.pack(side="left", fill="x", expand=True)
    titulo_grande(intro, "Tus datos. ", "Mejores decisiones.", tamano=22).pack(anchor="w")
    tk.Label(intro, text="Riesgo, traslados y escenarios con cálculos verificables.",
             bg=GRIS_FONDO, fg=GRIS, font=(FUENTE, 11)).pack(anchor="w", pady=(3, 0))
    connection = tk.Label(intro, text=assistant.config_error or assistant.connection_state,
                          bg=GRIS_FONDO, fg=VERDE_OSCURO, font=(FUENTE, 9), wraplength=650, justify="left")
    connection.pack(anchor="w", pady=(5, 0))
    linea(frm, VERDE, 2).pack(fill="x", pady=10)

    toolbar = tk.Frame(frm, bg=GRIS_FONDO)
    toolbar.pack(fill="x", pady=(0, 6))
    controls = []

    def button(frame, text, command):
        b = tk.Button(frame, text=text, command=command, font=(FUENTE, 10), bg=BLANCO,
                      fg=VERDE_OSCURO, relief="flat", bd=0, padx=10, pady=6, cursor="hand2")
        controls.append(b)
        return b

    local_only = tk.BooleanVar(value=False)
    examples = tk.BooleanVar(value=True)
    local_check = tk.Checkbutton(toolbar, text="Solo local (sin tokens)", variable=local_only,
                                bg=GRIS_FONDO, fg=GRIS, font=(FUENTE, 9))
    local_check.pack(side="right")
    controls.append(local_check)

    bottom = tk.Frame(frm, bg=GRIS_FONDO)
    bottom.pack(side="bottom", fill="x")
    status = tk.Label(bottom, text="Listo · las consultas sencillas se resuelven localmente.",
                      bg=GRIS_FONDO, fg=GRIS, font=(FUENTE, 9), anchor="w")
    status.pack(fill="x", pady=(6, 2))
    progress = ttk.Progressbar(bottom, mode="indeterminate")
    progress.pack(fill="x", pady=(0, 6))
    entry_row = tk.Frame(bottom, bg=GRIS_FONDO)
    entry_row.pack(fill="x")
    entry = tk.Text(entry_row, height=3, wrap="word", font=(FUENTE, 11), bg=BLANCO, fg=TINTA,
                    relief="flat", padx=10, pady=8, highlightthickness=1, highlightbackground=GRIS_BORDE)
    entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
    controls.append(entry)

    chat = ScrolledText(frm, state="disabled", wrap="word", bg=BLANCO, fg=TINTA,
                        font=(FUENTE, 11), relief="flat", padx=18, pady=12)
    chat.pack(fill="both", expand=True)
    chat.tag_configure("user_name", foreground=VERDE_OSCURO, font=(FUENTE, 10, "bold"), spacing1=12)
    chat.tag_configure("assistant_name", foreground=TINTA, font=(FUENTE, 10, "bold"), spacing1=12)
    chat.tag_configure("user", background=VERDE_CLARO, lmargin1=24, lmargin2=24, rmargin=12, spacing3=10)
    chat.tag_configure("assistant", lmargin1=4, lmargin2=4, spacing3=10)
    chat.tag_configure("error", foreground=ROJO, spacing3=10)
    chat.tag_configure("source", foreground=GRIS, font=(FUENTE, 9), spacing3=8)

    def append(role, text, source="", error=False):
        chat.config(state="normal")
        start = chat.index("end-1c")
        chat.insert("end", ("TÚ" if role == "user" else "LLEGABIEN") + "\n", role + "_name")
        chat.insert("end", text + "\n", "error" if error else role)
        if source:
            chat.insert("end", source + "\n", "source")
        chat.config(state="disabled")
        chat.see(start)

    def set_busy(value):
        nonlocal busy
        busy = value
        for control in controls:
            control.config(state="disabled" if value else "normal")
        export_btn.config(state="normal" if not value and last_answer is not None else "disabled")
        if value:
            progress.start(12)
            status.config(text="Procesando… puedes seguir desplazando el historial.", fg=GRIS)
        else:
            progress.stop()

    def worker(operation):
        try:
            results.put(("ok", operation()))
        except AssistantError as error:
            results.put(("error", str(error)))
        except (ValueError, OSError):
            results.put(("error", "No se pudo completar la operación. Revisa filtros, permisos del archivo y datos locales."))
        except Exception:
            results.put(("error", "Ocurrió un error inesperado. Revisa las dependencias y prueba el reporte local."))

    def run(operation):
        if busy or closed:
            return
        set_busy(True)
        threading.Thread(target=worker, args=(operation,), daemon=True).start()

    def poll():
        nonlocal poll_id, last_answer
        if closed:
            return
        try:
            kind, value = results.get_nowait()
        except queue.Empty:
            pass
        else:
            if kind == "ok":
                if isinstance(value, Answer):
                    last_answer = value
                    append("assistant", value.text, value.source)
                else:
                    append("assistant", "Archivo exportado correctamente: " + str(value))
                status.config(text=f"Listo · solicitudes OpenAI: {assistant.request_count}/{assistant.config.max_requests_per_session}", fg=GRIS)
            else:
                append("assistant", value, error=True)
                status.config(text="La operación no terminó. Puedes continuar con el modo local.", fg=ROJO)
            connection.config(text=assistant.config_error or assistant.connection_state)
            set_busy(False)
        poll_id = win.after(100, poll)

    def send(question=None):
        if busy:
            return
        question = question or entry.get("1.0", "end").strip()
        if assistant.config.api_key:
            question = question.replace(assistant.config.api_key, "[credencial omitida]")
        if not question:
            status.config(text="Escribe una pregunta.")
            return
        local = local_only.get()
        entry.delete("1.0", "end")
        append("user", question)
        run(lambda: assistant.ask(question, local_only=local))

    def new_chat():
        nonlocal last_answer
        if busy:
            return
        assistant.reset()
        last_answer = None
        chat.config(state="normal")
        chat.delete("1.0", "end")
        chat.config(state="disabled")
        append("assistant", "¡Hola! Pregúntame por tu plantilla o genera un reporte. Las cifras las calcula Python. "
               "Los datos de ejemplo son ficticios; puedes excluirlos abajo.")
        export_btn.config(state="disabled")

    def change_sources():
        assistant.analytics = Analytics([RUTA_EJEMPLO, RUTA_USUARIO] if examples.get() else [RUTA_USUARIO])
        assistant.registry.analytics = assistant.analytics
        new_chat()
        append("assistant", "Fuentes: " + ("ejemplo ficticio + registros del usuario" if examples.get() else "solo registros del usuario"))

    def export():
        if not last_answer or busy:
            return
        report = last_answer.report
        path = filedialog.asksaveasfilename(parent=win, title="Exportar reporte" if report else "Exportar respuesta",
                                            defaultextension=".pdf" if report else ".txt",
                                            initialfile="diagnostico_llegabien.pdf" if report else "respuesta_llegabien.txt",
                                            filetypes=[("PDF", "*.pdf"), ("Texto", "*.txt"), ("Markdown", "*.md")] if report
                                            else [("Texto", "*.txt"), ("Markdown", "*.md")])
        if not path:
            return
        text = last_answer.text

        def save():
            if report:
                report.export(path)
            else:
                from pathlib import Path
                Path(path).write_text(text, encoding="utf-8")
            return path

        run(save)

    button(toolbar, "Nueva conversación", new_chat).pack(side="left", padx=(0, 6))
    button(toolbar, "Probar conexión", lambda: run(assistant.check_connection)).pack(side="left", padx=(0, 6))
    button(toolbar, "Generar reporte", lambda: send("Elabora un reporte completo del diagnóstico")).pack(side="left", padx=(0, 6))
    export_btn = button(toolbar, "Exportar", export)
    export_btn.pack(side="left")
    send_btn = boton_primario(entry_row, "Enviar", send)
    send_btn.pack(side="right")
    controls.append(send_btn)

    suggestions = tk.Frame(bottom, bg=GRIS_FONDO)
    suggestions.pack(fill="x", pady=(8, 0))
    for label, question in [
        ("Total y riesgo", "¿Cuántos trabajadores tenemos?"),
        ("Colonias", "¿Qué colonias tienen más problemas de transporte?"),
        ("Retardos", "¿Qué horario acumula más retardos?"),
        ("Simular −15 min", "¿Qué pasaría si reducimos los traslados 15 minutos?")]:
        button(suggestions, label, lambda q=question: send(q)).pack(side="left", padx=(0, 6))
    source_row = tk.Frame(bottom, bg=GRIS_FONDO)
    source_row.pack(fill="x", pady=(8, 0))
    example_check = tk.Checkbutton(source_row, text="Incluir CSV ficticio de demostración", variable=examples,
                                  command=change_sources, font=(FUENTE, 9), bg=GRIS_FONDO, fg=GRIS)
    example_check.pack(side="left")
    controls.append(example_check)
    button(source_row, "Volver al menú", lambda: close()).pack(side="right")

    def enter(event):
        if not event.state & 0x0001:
            send()
            return "break"

    entry.bind("<Return>", enter)

    def close():
        nonlocal closed
        closed = True
        if poll_id:
            win.after_cancel(poll_id)
        progress.stop()
        back()

    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda event: close())
    win.chat = chat
    win.send_question = send
    new_chat()
    poll()
    entry.focus_set()
    return win
