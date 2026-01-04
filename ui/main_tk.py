# ui/main_tk.py
import tkinter as tk
from tkinter import filedialog, ttk, scrolledtext, messagebox
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from transcribe.settings import TranscriptionSettings, OutputFormat, TranscriptStyle
from transcribe.job import TranscriptionJob
from transcribe.worker import TranscriptionWorker
from ui.event_bus import EventBus, EventType
from app_config import WHISPER_DEVICE, WHISPER_MODEL

class TranscriptorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Transcriptor IA")

        # EventBus
        self.event_bus = EventBus()

        # Hilo pool (si queremos paralelismo futuro)
        self.executor = ThreadPoolExecutor(max_workers=2)

        # Construir UI
        self._build_ui()
        self._poll_events()

    # ---------------------------
    # Construcción UI
    # ---------------------------
    def _build_ui(self):
        # Archivo
        tk.Label(self.root, text="Archivo de audio/video:").grid(row=0, column=0, sticky="w")
        self.file_entry = tk.Entry(self.root, width=60)
        self.file_entry.grid(row=0, column=1, padx=5, pady=5)
        tk.Button(self.root, text="Buscar", command=self.browse_file).grid(row=0, column=2, padx=5)

        # Modelo
        tk.Label(self.root, text="Modelo Whisper:").grid(row=1, column=0, sticky="w")
        self.model_var = tk.StringVar(value=WHISPER_MODEL)
        self.model_combo = ttk.Combobox(
            self.root, textvariable=self.model_var,
            values=["tiny","base","small","medium","large"], state="readonly"
        )
        self.model_combo.grid(row=1, column=1, sticky="w", padx=5, pady=5)

        # Modo rápido (CPU + GPU alternando)
        self.fast_var = tk.BooleanVar(value=False)
        tk.Checkbutton(self.root, text="Modo rápido (CPU + GPU)", variable=self.fast_var).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=5
        )

        # Log
        self.log_text = scrolledtext.ScrolledText(self.root, width=80, height=20, state='disabled')
        self.log_text.grid(row=3, column=0, columnspan=3, padx=5, pady=5)

        # Barra de progreso
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(self.root, variable=self.progress_var, maximum=100)
        self.progress_bar.grid(row=4, column=0, columnspan=2, padx=5, pady=5, sticky='we')

        # Botones
        tk.Button(self.root, text="Transcribir", command=self.start_transcription).grid(row=5, column=0, padx=5, pady=10)
        tk.Button(self.root, text="Salir", command=self.root.destroy).grid(row=5, column=2, padx=5, pady=10)

        # ---------------------------
        # Configuración de salida
        # ---------------------------
        config_frame = tk.LabelFrame(self.root, text="Opciones de salida")
        config_frame.grid(row=6, column=0, columnspan=3, sticky="we", padx=5, pady=5)

        # Formato
        tk.Label(config_frame, text="Formato de salida:").grid(row=0, column=0, sticky="w")
        self.format_var = tk.StringVar(value="TXT")
        format_combo = ttk.Combobox(
            config_frame,
            textvariable=self.format_var,
            values=["TXT", "SRT", "VTT", "DOCX", "ODT"],
            state="readonly"
        )
        format_combo.grid(row=0, column=1, padx=5, pady=5)

        # Estilo
        tk.Label(config_frame, text="Estilo:").grid(row=1, column=0, sticky="w")
        self.style_var = tk.StringVar(value="PLAIN")
        style_combo = ttk.Combobox(
            config_frame,
            textvariable=self.style_var,
            values=["PLAIN", "TIMESTAMPED"],
            state="readonly"
        )
        style_combo.grid(row=1, column=1, padx=5, pady=5)

    # ---------------------------
    # Funciones auxiliares GUI
    # ---------------------------
    def browse_file(self):
        file_path = filedialog.askopenfilename(filetypes=[("Audio/Video", "*.wav *.mp4")])
        if file_path:
            self.file_entry.delete(0, tk.END)
            self.file_entry.insert(0, file_path)

    def log(self, message: str):
        self.log_text.configure(state='normal')
        self.log_text.insert(tk.END, f"{message}\n")
        self.log_text.yview(tk.END)
        self.log_text.configure(state='disabled')

    # ---------------------------
    # Event loop
    # ---------------------------
    def _poll_events(self):
        event = self.event_bus.poll()
        while event:
            if event.type == EventType.LOG:
                self.log(event.payload)
            elif event.type == EventType.PROGRESS:
                # Actualizar barra de progreso y log
                try:
                    self.progress_var.set(event.payload * 100)
                except Exception:
                    pass
                self.log(f"[PROGRESO] {event.payload*100:.1f}%")
            elif event.type == EventType.ERROR:
                messagebox.showerror("Error", event.payload)
                self.log(f"[ERROR] {event.payload}")
            elif event.type == EventType.DONE:
                job = event.payload
                # Asegurar barra al 100%
                try:
                    self.progress_var.set(100)
                except Exception:
                    pass
                self.log(f"[COMPLETADO] {job.get_output_path()}")
            event = self.event_bus.poll()
        self.root.after(200, self._poll_events)

    # ---------------------------
    # Start transcription
    # ---------------------------
    def start_transcription(self):
        file_path = self.file_entry.get()
        model_name = self.model_var.get()
        device = WHISPER_DEVICE
        fast_mode = self.fast_var.get()

        if not file_path:
            messagebox.showwarning("Advertencia", "Selecciona un archivo primero.")
            return

        # Segmentos
        segments = None
        if fast_mode:
            from transcribe.audio_splitter import split_audio  # futuro módulo escalable
            segments = split_audio(file_path)
        else:
            segments = [None]

        job = TranscriptionJob(file_path, model_name, device, segments)

        # Crear settings según GUI
        settings = TranscriptionSettings(
            output_format=OutputFormat[self.format_var.get()],
            style=TranscriptStyle[self.style_var.get()]
        )
        job.settings = settings

        # Lanzar worker
        worker = TranscriptionWorker(job, self.event_bus)
        worker.start()
        # Reiniciar barra de progreso
        try:
            self.progress_var.set(0)
        except Exception:
            pass
        self.log(f"Transcripción iniciada: {file_path}")


# ---------------------------
# Launch
# ---------------------------
if __name__ == "__main__":
    root = tk.Tk()
    app = TranscriptorGUI(root)
    root.mainloop()
