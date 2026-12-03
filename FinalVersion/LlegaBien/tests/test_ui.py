"""Pruebas Tk opcionales en escritorio: LLEGABIEN_TEST_UI=1. Sin red ni cambios CSV."""
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.getenv("LLEGABIEN_TEST_UI") == "1", "Requiere escritorio: LLEGABIEN_TEST_UI=1")
class WindowTests(unittest.TestCase):
    def setUp(self):
        from src.app.estilo import configurar_estilos_ttk
        self.root = tk.Tk()
        configurar_estilos_ttk(self.root)
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args)

    def tearDown(self):
        for win in self.root.winfo_children():
            if isinstance(win, tk.Toplevel):
                win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        self.root.destroy()
        self.assertFalse(self.errors, "Excepción en callback Tk")

    def pump(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if condition():
                return
            time.sleep(0.01)
        self.fail("Tiempo de espera de interfaz agotado")

    def buttons(self, widget):
        result = []
        for child in widget.winfo_children():
            if isinstance(child, tk.Button):
                result.append(child)
            result.extend(self.buttons(child))
        return result

    def test_all_original_windows_open_and_return(self):
        from src.app.win_home import open_win_home
        from src.app.win_form import open_win_form
        from src.app.win_table import open_win_table
        from src.app.win_dashboard import open_win_dashboard
        from src.app.win_plan import open_win_plan
        with patch("tkinter.messagebox.showerror") as error:
            for opener in (open_win_home, open_win_form, open_win_table, open_win_dashboard, open_win_plan):
                with self.subTest(window=opener.__name__):
                    opener(self.root)
                    self.root.update()
                    windows = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]
                    self.assertEqual(len(windows), 1)
                    win = windows[0]
                    self.assertGreater(win.winfo_width(), 500)
                    win.tk.call(win.protocol("WM_DELETE_WINDOW"))
                    self.root.update()
                    self.assertEqual(self.root.state(), "normal")
            error.assert_not_called()

    def test_chat_report_export_reset_and_close(self):
        from src.app.win_ia import open_win_ia
        win = open_win_ia(self.root)
        win.send_question("¿Cuántos trabajadores tenemos?")
        self.pump(lambda: "DATOS CSV" in win.chat.get("1.0", "end"))
        self.assertEqual(win.assistant.request_count, 0)
        win.send_question("Genera un reporte completo")
        self.pump(lambda: "CONCLUSIONES Y DATOS FALTANTES" in win.chat.get("1.0", "end"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "diagnostico.pdf"
            with patch("src.app.win_ia.filedialog.asksaveasfilename", return_value=str(path)):
                next(b for b in self.buttons(win) if b.cget("text") == "Exportar").invoke()
                self.pump(lambda: "Archivo exportado correctamente" in win.chat.get("1.0", "end"))
            self.assertTrue(path.read_bytes().startswith(b"%PDF"))
        next(b for b in self.buttons(win) if b.cget("text") == "Nueva conversación").invoke()
        self.assertEqual(win.assistant.history, [])
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        self.root.update()

    def test_slow_worker_leaves_tk_responsive_and_close_safe(self):
        from src.app.win_ia import open_win_ia
        from src.core.ai_assistant import Answer
        win = open_win_ia(self.root)

        def slow(*args, **kwargs):
            time.sleep(0.3)
            return Answer("Trabajo terminado")

        ticks = []
        with patch.object(win.assistant, "ask", side_effect=slow):
            win.send_question("Pregunta local")
            self.root.after(25, lambda: ticks.append(True))
            self.pump(lambda: bool(ticks))
            self.assertNotIn("Trabajo terminado", win.chat.get("1.0", "end"))
            win.tk.call(win.protocol("WM_DELETE_WINDOW"))
            deadline = time.monotonic() + 0.4
            while time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)


if __name__ == "__main__":
    unittest.main()
