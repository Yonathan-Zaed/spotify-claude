"""Desktop app: two buttons to run the Wrapped and the playlist builder without a terminal.

Open it by double-clicking the shortcut (created by `python create_shortcut.py`).
"""
import contextlib
import queue
import threading
import traceback
import tkinter as tk
import webbrowser
from tkinter import messagebox

# Sharp rendering on Windows displays with scaling
try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

BG, SURFACE, RAISED, TEXT, MUTED, ACC = "#101e2d", "#1a2a3c", "#233953", "#f0f7ff", "#9cb2cc", "#5cc6f2"
FONT = "Segoe UI"


class QueueWriter:
    """Sends whatever the scripts print to the window instead of a terminal."""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(s)

    def flush(self):
        pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Spotify + Claude")
        self.configure(bg=BG)
        self.geometry("620x660")
        self.minsize(520, 520)
        self.q = queue.Queue()
        self.busy = False
        try:
            self.iconbitmap(default=str(__import__("pathlib").Path(__file__).with_name("app.ico")))
        except Exception:
            pass

        wrap = tk.Frame(self, bg=BG, padx=24, pady=20)
        wrap.pack(fill="both", expand=True)

        tk.Label(wrap, text="Spotify + Claude", bg=BG, fg=TEXT, font=(FONT, 22, "bold")).pack(anchor="w")
        self.spent = tk.Label(wrap, text="", bg=BG, fg=MUTED, font=(FONT, 10))
        self.spent.pack(anchor="w", pady=(0, 16))

        row = tk.Frame(wrap, bg=BG)
        row.pack(fill="x")
        row.columnconfigure((0, 1), weight=1, uniform="b")
        self.btn_wrapped = self._button(row, "Generar mi Wrapped", self.run_wrapped)
        self.btn_wrapped.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.btn_playlist = self._button(row, "Crear una playlist", self.ask_playlist)
        self.btn_playlist.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        self.add_recs = tk.BooleanVar(value=True)
        self._check(wrap, "Sumar las recomendaciones del Wrapped a «Descubrimientos de Claude»",
                    self.add_recs).pack(anchor="w", pady=(10, 14))

        box = tk.Frame(wrap, bg=SURFACE)
        box.pack(fill="both", expand=True)
        self.log = tk.Text(box, bg=SURFACE, fg=TEXT, insertbackground=TEXT, relief="flat", wrap="word",
                           font=(FONT, 10), padx=14, pady=12, state="disabled", highlightthickness=0)
        sb = tk.Scrollbar(box, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

        self.status = tk.Label(wrap, text="Listo.", bg=BG, fg=MUTED, font=(FONT, 10), anchor="w")
        self.status.pack(fill="x", pady=(8, 0))

        self._refresh_spent()
        self._write("Elegí qué querés hacer. Lo que vaya pasando aparece acá.\n")
        self.after(100, self._poll)

    # ---------- UI helpers ----------
    def _button(self, parent, text, cmd):
        b = tk.Button(parent, text=text, command=cmd, bg=ACC, fg=BG, activebackground="#8ad8f7",
                      activeforeground=BG, relief="flat", font=(FONT, 13, "bold"), pady=14, cursor="hand2",
                      disabledforeground="#3e5d7a", bd=0)
        return b

    def _check(self, parent, text, var):
        return tk.Checkbutton(parent, text=text, variable=var, bg=parent["bg"], fg=TEXT, selectcolor=RAISED,
                              activebackground=parent["bg"], activeforeground=TEXT, font=(FONT, 10),
                              highlightthickness=0, bd=0, cursor="hand2")

    def _write(self, s):
        self.log.configure(state="normal")
        self.log.insert("end", s)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _poll(self):
        while not self.q.empty():
            self._write(self.q.get())
        self.after(100, self._poll)

    def _refresh_spent(self):
        try:
            from common import total_spent
            self.spent.configure(text=f"Gastado en Claude hasta ahora: US$ {total_spent():.2f}")
        except Exception:
            self.spent.configure(text="")

    def _set_busy(self, busy, msg):
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.btn_wrapped.configure(state=state)
        self.btn_playlist.configure(state=state)
        self.status.configure(text=msg)

    # ---------- Tasks ----------
    def _run(self, label, fn, on_done=None):
        if self.busy:
            return
        self._set_busy(True, f"{label}... (puede tardar un minuto)")
        self._write(f"\n— {label} —\n")

        def worker():
            w = QueueWriter(self.q)
            try:
                with contextlib.redirect_stdout(w), contextlib.redirect_stderr(w):
                    result = fn()
                self.after(0, lambda: self._finish("Listo.", on_done, result))
            except Exception as ex:
                self.q.put(traceback.format_exc())
                self.after(0, lambda err=ex: self._fail(err))

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, msg, on_done, result):
        self._set_busy(False, msg)
        self._refresh_spent()
        if on_done:
            on_done(result)

    def _fail(self, ex):
        self._set_busy(False, "Hubo un error. El detalle está arriba.")
        self._refresh_spent()
        messagebox.showerror("Algo falló", f"{type(ex).__name__}: {ex}\n\nEl detalle completo quedó en la ventana.")

    def run_wrapped(self):
        import wrapped
        self._run("Generando tu Wrapped",
                  lambda: wrapped.main(use_claude=True, open_file=True, playlist=self.add_recs.get()))

    def ask_playlist(self):
        if self.busy:
            return
        PlaylistDialog(self, self.run_playlist)

    def run_playlist(self, request, n, use_taste):
        import mood_playlist

        def opened(result):
            url = result[2] if result else None
            if url:
                self._write("\nAbriendo la playlist en Spotify...\n")
                webbrowser.open(url)

        self._run(f"Creando playlist: «{request[:60]}»",
                  lambda: mood_playlist.build(request, n, use_taste=use_taste), opened)


class PlaylistDialog(tk.Toplevel):
    def __init__(self, master, on_submit):
        super().__init__(master)
        self.on_submit = on_submit
        self.title("Nueva playlist")
        self.configure(bg=BG, padx=22, pady=18)
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()

        tk.Label(self, text="¿Qué querés escuchar?", bg=BG, fg=TEXT, font=(FONT, 15, "bold")).pack(anchor="w")
        tk.Label(self, text="Un mood, una actividad, una época, una persona, una peli... lo que se te ocurra.",
                 bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w", pady=(2, 10))

        self.text = tk.Text(self, width=52, height=4, bg=SURFACE, fg=TEXT, insertbackground=TEXT, relief="flat",
                            font=(FONT, 11), padx=10, pady=8, wrap="word", highlightthickness=1,
                            highlightbackground=RAISED, highlightcolor=ACC)
        self.text.pack(fill="x")
        self.text.focus_set()

        from common import weekly_suggestions
        examples = tk.Frame(self, bg=BG)
        examples.pack(fill="x", pady=(8, 12))
        rows = [tk.Frame(examples, bg=BG) for _ in range(2)]
        for r in rows:
            r.pack(fill="x", pady=(0, 6))
        for i, example in enumerate(weekly_suggestions()):   # 4 ideas, new ones every Monday
            l = tk.Label(rows[i // 2], text=example, bg=RAISED, fg=TEXT, font=(FONT, 9), padx=8, pady=3, cursor="hand2")
            l.pack(side="left", padx=(0, 6))
            l.bind("<Button-1>", lambda _e, t=example: (self.text.delete("1.0", "end"), self.text.insert("1.0", t)))

        opts = tk.Frame(self, bg=BG)
        opts.pack(fill="x")
        tk.Label(opts, text="Cantidad de temas", bg=BG, fg=TEXT, font=(FONT, 10)).pack(side="left")
        self.n = tk.Spinbox(opts, from_=10, to=50, increment=5, width=4, font=(FONT, 10), justify="center",
                            bg=SURFACE, fg=TEXT, buttonbackground=RAISED, relief="flat", insertbackground=TEXT)
        self.n.delete(0, "end")
        self.n.insert(0, "25")
        self.n.pack(side="left", padx=(8, 6))
        self.length = tk.Label(opts, bg=BG, fg=MUTED, font=(FONT, 10))
        self.length.pack(side="left", padx=(0, 20))
        self.n.configure(command=self._update_length)
        self.n.bind("<KeyRelease>", lambda _e: self._update_length())
        self._update_length()
        self.taste = tk.BooleanVar(value=True)
        master._check(opts, "Basarme en lo que escucho", self.taste).pack(side="left")

        btns = tk.Frame(self, bg=BG)
        btns.pack(fill="x", pady=(16, 0))
        tk.Button(btns, text="Crear playlist", command=self.submit, bg=ACC, fg=BG, relief="flat", bd=0,
                  font=(FONT, 11, "bold"), padx=18, pady=8, cursor="hand2").pack(side="right")
        tk.Button(btns, text="Cancelar", command=self.destroy, bg=BG, fg=MUTED, relief="flat", bd=0,
                  activebackground=BG, font=(FONT, 11), padx=12, pady=8, cursor="hand2").pack(side="right")
        tk.Label(btns, text="Ctrl+Enter para crear", bg=BG, fg=MUTED, font=(FONT, 9)).pack(side="left")

        self.bind("<Control-Return>", lambda _e: self.submit())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _update_length(self):
        from common import AVG_TRACK_MIN, fmt_duration
        try:
            self.length.configure(text=f"≈ {fmt_duration(int(self.n.get()) * AVG_TRACK_MIN)}")
        except ValueError:
            self.length.configure(text="")

    def submit(self):
        request = self.text.get("1.0", "end").strip()
        if not request:
            self.text.focus_set()
            return
        try:
            n = max(5, min(50, int(self.n.get())))
        except ValueError:
            n = 25
        self.destroy()
        self.on_submit(request, n, self.taste.get())


if __name__ == "__main__":
    App().mainloop()
