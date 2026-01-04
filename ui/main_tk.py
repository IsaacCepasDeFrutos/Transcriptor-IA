# ui/main_tk.py
import tkinter as tk
from tkinter import filedialog, ttk, scrolledtext, messagebox
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading

from transcribe.settings import TranscriptionSettings, OutputFormat, TranscriptStyle
from transcribe.job import TranscriptionJob
from transcribe.worker import TranscriptionWorker
from ui.event_bus import EventBus, EventType
from app_config import WHISPER_DEVICE, WHISPER_MODEL

# Colores modernos
COLORS = {
    'bg_main': '#fafafa',
    'bg_card': '#ffffff',
    'border': '#e0e0e0',
    'text_primary': '#212121',
    'text_secondary': '#757575',
    'accent': '#0d47a1',
    'accent_light': '#1976d2',
    'success': '#2e7d32',
    'surface': '#f5f5f5',
}

class ConfigDialog(tk.Toplevel):
    """Ventana modal de configuración."""
    def __init__(self, parent, initial_config):
        super().__init__(parent)
        self.title("Configuración")
        self.geometry("500x400")
        self.resizable(False, False)
        self.configure(bg=COLORS['bg_main'])
        
        self.result = None
        self.model = initial_config.get('model', WHISPER_MODEL)
        self.format = initial_config.get('format', 'TXT')
        self.style = initial_config.get('style', 'PLAIN')
        self.fast_mode = initial_config.get('fast_mode', False)
        
        self.transient(parent)
        self.grab_set()
        
        self._build_ui()
        
    def _build_ui(self):
        main = tk.Frame(self, bg=COLORS['bg_main'])
        main.pack(fill='both', expand=True, padx=0, pady=0)
        
        header = tk.Frame(main, bg=COLORS['bg_card'], height=60)
        header.pack(fill='x')
        header.configure(highlightthickness=1, highlightbackground=COLORS['border'])
        
        tk.Label(header, text="⚙️  Configuración", font=('Segoe UI', 14, 'bold'),
                bg=COLORS['bg_card'], fg=COLORS['accent']).pack(padx=24, pady=16, anchor='w')
        
        content = tk.Frame(main, bg=COLORS['bg_main'])
        content.pack(fill='both', expand=True, padx=24, pady=20)
        
        tk.Label(content, text="Modelo Whisper", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 8))
        
        self.model_var = tk.StringVar(value=self.model)
        model_combo = ttk.Combobox(content, textvariable=self.model_var,
                                   values=["tiny", "base", "small", "medium", "large"],
                                   state="readonly", font=('Segoe UI', 10), width=30)
        model_combo.pack(fill='x', pady=(0, 16))
        
        tk.Label(content, text="Formato de Salida", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 8))
        
        self.format_var = tk.StringVar(value=self.format)
        format_combo = ttk.Combobox(content, textvariable=self.format_var,
                                   values=["TXT", "SRT", "VTT", "DOCX", "ODT"],
                                   state="readonly", font=('Segoe UI', 10), width=30)
        format_combo.pack(fill='x', pady=(0, 16))
        
        tk.Label(content, text="Estilo de Transcripción", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 8))
        
        self.style_var = tk.StringVar(value=self.style)
        style_combo = ttk.Combobox(content, textvariable=self.style_var,
                                  values=["PLAIN", "TIMESTAMPED"],
                                  state="readonly", font=('Segoe UI', 10), width=30)
        style_combo.pack(fill='x', pady=(0, 16))
        
        self.fast_var = tk.BooleanVar(value=self.fast_mode)
        tk.Checkbutton(content, text="Modo rápido (CPU + GPU)", variable=self.fast_var,
                      font=('Segoe UI', 10), bg=COLORS['bg_main'], fg=COLORS['text_primary'],
                      selectcolor=COLORS['bg_main'], activebackground=COLORS['bg_main'],
                      activeforeground=COLORS['accent'], relief='flat', bd=0).pack(anchor='w', pady=(0, 24))
        
        btn_frame = tk.Frame(content, bg=COLORS['bg_main'])
        btn_frame.pack(fill='x')
        
        tk.Button(btn_frame, text="Guardar", command=self._on_save,
                 bg=COLORS['success'], fg='white', font=('Segoe UI', 10, 'bold'),
                 relief='flat', bd=0, padx=20, pady=10,
                 activebackground='#1b5e20').pack(side='right', padx=(8, 0))
        
        tk.Button(btn_frame, text="Cancelar", command=self._on_cancel,
                 bg=COLORS['surface'], fg=COLORS['text_primary'], font=('Segoe UI', 10),
                 relief='flat', bd=0, padx=20, pady=10,
                 activebackground=COLORS['border']).pack(side='right')
    
    def _on_save(self):
        self.result = {
            'model': self.model_var.get(),
            'format': self.format_var.get(),
            'style': self.style_var.get(),
            'fast_mode': self.fast_var.get()
        }
        self.destroy()
    
    def _on_cancel(self):
        self.result = None
        self.destroy()


class TranscriptorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Transcriptor IA")
        self.root.geometry("1100x750")
        self.root.resizable(True, True)
        self.root.configure(bg=COLORS['bg_main'])
        
        # Configuración
        self.config = {
            'model': WHISPER_MODEL,
            'format': 'TXT',
            'style': 'PLAIN',
            'fast_mode': False
        }
        
        # Cola de transcripción
        self.queue = []  # Lista de rutas de archivo
        self.queue_items = {}  # {file_path: tree_id} para tracking en la tabla
        self.processing = False
        self.current_job = None
        
        # Extensiones de audio soportadas
        self.AUDIO_EXTENSIONS = {'.wav', '.mp3', '.mp4', '.mov', '.flac', '.ogg', '.m4a', '.aac', '.wma'}
        
        # EventBus
        self.event_bus = EventBus()
        self.executor = ThreadPoolExecutor(max_workers=1)

        self._build_ui()
        self._poll_events()

    def _build_ui(self):
        main = tk.Frame(self.root, bg=COLORS['bg_main'])
        main.pack(fill='both', expand=True, padx=0, pady=0)
        
        # HEADER
        header = tk.Frame(main, bg=COLORS['bg_card'])
        header.pack(fill='x', padx=0, pady=0)
        header.configure(highlightthickness=1, highlightbackground=COLORS['border'])
        
        header_inner = tk.Frame(header, bg=COLORS['bg_card'])
        header_inner.pack(fill='both', expand=True, padx=20, pady=14)
        
        left = tk.Frame(header_inner, bg=COLORS['bg_card'])
        left.pack(side='left')
        
        tk.Label(left, text="Transcriptor IA", font=('Segoe UI', 16, 'bold'),
                bg=COLORS['bg_card'], fg=COLORS['accent']).pack(side='left')
        
        right = tk.Frame(header_inner, bg=COLORS['bg_card'])
        right.pack(side='right')
        
        tk.Button(right, text="⚙️  Configuración", command=self._open_config,
                 bg=COLORS['accent_light'], fg='white', font=('Segoe UI', 9, 'bold'),
                 relief='flat', bd=0, cursor='hand2', padx=14, pady=6,
                 activebackground=COLORS['accent']).pack()
        
        # CONTENT
        content = tk.Frame(main, bg=COLORS['bg_main'])
        content.pack(fill='both', expand=True, padx=16, pady=16)
        
        # INPUT CARD
        input_card = tk.Frame(content, bg=COLORS['bg_card'], relief='flat')
        input_card.pack(fill='x', pady=(0, 12))
        input_card.configure(highlightthickness=0)
        
        input_inner = tk.Frame(input_card, bg=COLORS['bg_card'])
        input_inner.pack(side='top', fill='both', expand=True, padx=16, pady=14)
        
        tk.Label(input_inner, text="Carpeta o archivo", font=('Segoe UI', 9, 'bold'),
                bg=COLORS['bg_card'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 6))
        
        file_frame = tk.Frame(input_inner, bg=COLORS['bg_card'])
        file_frame.pack(fill='x', pady=(0, 8))
        
        self.folder_entry = tk.Entry(file_frame, font=('Segoe UI', 10), bg=COLORS['surface'],
                                     fg=COLORS['text_primary'], relief='flat', bd=0,
                                     insertbackground=COLORS['accent'])
        self.folder_entry.pack(side='left', fill='both', expand=True, ipady=6)
        
        tk.Button(file_frame, text="  📁  ", command=self.browse_folder,
                 font=('Segoe UI', 9, 'bold'), bg=COLORS['accent_light'], fg='white',
                 relief='flat', bd=0, cursor='hand2', padx=12, pady=6,
                 activebackground=COLORS['accent']).pack(side='left', padx=(8, 0))
        
        tk.Button(file_frame, text="  ➕  Agregar a cola  ", command=self.add_to_queue,
                 font=('Segoe UI', 9, 'bold'), bg=COLORS['accent'], fg='white',
                 relief='flat', bd=0, cursor='hand2', padx=12, pady=6,
                 activebackground=COLORS['accent_light']).pack(side='left', padx=(8, 0))
        
        # Contador de cola y botón limpiar
        queue_frame = tk.Frame(input_inner, bg=COLORS['bg_card'])
        queue_frame.pack(anchor='w', pady=(4, 0), fill='x')
        
        self.queue_label = tk.Label(queue_frame, text="Cola: 0 archivo(s)", 
                                   font=('Segoe UI', 8), bg=COLORS['bg_card'], fg=COLORS['text_secondary'])
        self.queue_label.pack(side='left')
        
        tk.Button(queue_frame, text="🗑️  Limpiar cola", command=self.clear_queue,
                 font=('Segoe UI', 8), bg='#ef5350', fg='white',
                 relief='flat', bd=0, cursor='hand2', padx=8, pady=2,
                 activebackground='#e53935').pack(side='left', padx=(12, 0))
        
        # STATE TABLE CARD
        table_card = tk.Frame(content, bg=COLORS['bg_card'], relief='flat')
        table_card.pack(fill='both', expand=True, pady=(0, 12))
        table_card.configure(highlightthickness=0)
        
        table_label = tk.Frame(table_card, bg=COLORS['bg_card'])
        table_label.pack(fill='x', padx=16, pady=(12, 8))
        
        tk.Label(table_label, text="Estado de Transcripciones", font=('Segoe UI', 9, 'bold'),
                bg=COLORS['bg_card'], fg=COLORS['text_primary']).pack(anchor='w')
        
        table_inner = tk.Frame(table_card, bg=COLORS['bg_card'])
        table_inner.pack(fill='both', expand=True, padx=16, pady=(0, 14))
        
        cols = ("file", "percent", "status", "eta")
        self.jobs_tree = ttk.Treeview(table_inner, columns=cols, show='headings', height=8)
        self.jobs_tree.heading('file', text='Archivo')
        self.jobs_tree.heading('percent', text='%')
        self.jobs_tree.heading('status', text='Estado')
        self.jobs_tree.heading('eta', text='ETA')
        self.jobs_tree.column('file', width=430)
        self.jobs_tree.column('percent', width=60, anchor='center')
        self.jobs_tree.column('status', width=200)
        self.jobs_tree.column('eta', width=100, anchor='center')
        
        scrollbar = ttk.Scrollbar(table_inner, orient='vertical', command=self.jobs_tree.yview)
        self.jobs_tree.configure(yscroll=scrollbar.set)
        self.jobs_tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        
        # PROGRESS & BUTTON CARD
        progress_card = tk.Frame(content, bg=COLORS['bg_card'], relief='flat')
        progress_card.pack(fill='x')
        progress_card.configure(highlightthickness=0)
        
        progress_inner = tk.Frame(progress_card, bg=COLORS['bg_card'])
        progress_inner.pack(fill='both', expand=True, padx=16, pady=12)
        
        left_progress = tk.Frame(progress_inner, bg=COLORS['bg_card'])
        left_progress.pack(side='left', fill='both', expand=True, padx=(0, 16))
        
        progress_label = tk.Label(left_progress, text="Progreso", font=('Segoe UI', 8, 'bold'),
                                 bg=COLORS['bg_card'], fg=COLORS['text_secondary'])
        progress_label.pack(anchor='w', pady=(0, 4))
        
        progress_row = tk.Frame(left_progress, bg=COLORS['bg_card'])
        progress_row.pack(fill='x')
        
        self.progress_var = tk.DoubleVar(value=0.0)
        self.progress_bar = ttk.Progressbar(progress_row, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side='left', fill='both', expand=True, padx=(0, 8))
        
        self.progress_label = tk.Label(progress_row, text="0%", font=('Segoe UI', 8, 'bold'),
                                      bg=COLORS['bg_card'], fg=COLORS['accent'], width=5)
        self.progress_label.pack(side='left')
        
        right_btn = tk.Frame(progress_inner, bg=COLORS['bg_card'])
        right_btn.pack(side='right')
        
        self.transcribe_btn = tk.Button(
            right_btn, text="▶  Iniciar Cola", command=self.start_queue,
            bg=COLORS['success'], fg='white', font=('Segoe UI', 10, 'bold'),
            relief='flat', bd=0, cursor='hand2', padx=20, pady=8,
            activebackground='#1b5e20', activeforeground='white'
        )
        self.transcribe_btn.pack()
        
        # LOG SECTION
        log_frame = tk.Frame(main, bg=COLORS['bg_main'], height=80)
        log_frame.pack(fill='x', padx=16, pady=(0, 16))
        
        log_label = tk.Label(log_frame, text="Log", font=('Segoe UI', 8, 'bold'),
                            bg=COLORS['bg_main'], fg=COLORS['text_secondary'])
        log_label.pack(anchor='w', pady=(0, 4))
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=3, width=120,
                                                 font=('Consolas', 7), bg=COLORS['surface'],
                                                 fg=COLORS['text_secondary'], relief='flat', bd=0,
                                                 insertbackground=COLORS['accent'], state='disabled')
        self.log_text.pack(fill='both', expand=True)

    def browse_folder(self):
        """Abre diálogo para seleccionar archivos o carpetas."""
        # Primero intenta abrir como selección de archivo
        file_path = filedialog.askopenfilename(
            title="Selecciona archivo(s) de audio/video o una carpeta",
            filetypes=[
                ("Archivos de audio/video", " ".join(f"*{ext}" for ext in self.AUDIO_EXTENSIONS)),
                ("Todos", "*.*")
            ]
        )
        
        if file_path:
            self.folder_entry.delete(0, tk.END)
            self.folder_entry.insert(0, file_path)
        else:
            # Si no seleccionó archivo, intenta con carpeta
            folder_path = filedialog.askdirectory(
                title="Selecciona una carpeta con archivos de audio/video"
            )
            if folder_path:
                self.folder_entry.delete(0, tk.END)
                self.folder_entry.insert(0, folder_path)
    
    def _find_audio_files(self, folder):
        """Busca recursivamente archivos de audio/video."""
        folder_path = Path(folder)
        audio_files = []
        
        for file_path in folder_path.rglob('*'):
            if file_path.is_file() and file_path.suffix.lower() in self.AUDIO_EXTENSIONS:
                audio_files.append(str(file_path))
        
        return sorted(audio_files)
    
    def add_to_queue(self):
        """Agrega archivo(s) o archivos de una carpeta a la cola."""
        path = self.folder_entry.get()
        if not path:
            messagebox.showwarning("Advertencia", "Selecciona un archivo o carpeta primero.")
            return
        
        path_obj = Path(path)
        added_count = 0
        
        # Si es un archivo
        if path_obj.is_file():
            if path_obj.suffix.lower() in self.AUDIO_EXTENSIONS:
                if str(path_obj) not in self.queue:
                    self.queue.append(str(path_obj))
                    self._add_to_queue_table(str(path_obj))
                    added_count = 1
                    self.log(f"📄 Se agregó: {path_obj.name}")
            else:
                messagebox.showwarning("Advertencia", f"Archivo no soportado: {path_obj.suffix}")
                return
        
        # Si es una carpeta
        elif path_obj.is_dir():
            files = self._find_audio_files(path)
            if not files:
                messagebox.showinfo("Info", "No se encontraron archivos de audio/video en la carpeta.")
                return
            
            for file_path in files:
                if file_path not in self.queue:
                    self.queue.append(file_path)
                    self._add_to_queue_table(file_path)
                    added_count += 1
            
            self.log(f"📂 Se agregaron {added_count} archivo(s) de la carpeta")
        
        else:
            messagebox.showwarning("Advertencia", "La ruta no existe o no es válida.")
            return
        
        if added_count > 0:
            self.folder_entry.delete(0, tk.END)
            self._update_queue_label()
        else:
            messagebox.showinfo("Info", "Los archivos seleccionados ya estaban en la cola.")
    
    def _add_to_queue_table(self, file_path):
        """Agrega un archivo a la tabla con estado 'En cola'."""
        file_name = Path(file_path).name
        # Normalizar ruta para ID único (lowercase para evitar problemas en Windows)
        normalized_path = str(Path(file_path)).lower()
        tree_id = normalized_path
        if not self.jobs_tree.exists(tree_id):
            self.jobs_tree.insert('', 'end', iid=tree_id, values=(
                file_name, "0%", "En cola", "-"
            ))
            self.queue_items[normalized_path] = tree_id

    def _update_queue_label(self):
        self.queue_label.config(text=f"Cola: {len(self.queue)} archivo(s)")

    def clear_queue(self):
        """Limpia la cola y el estado de todas las transcripciones."""
        if self.processing:
            messagebox.showwarning("Advertencia", "No se puede limpiar la cola mientras se está procesando.")
            return
        
        if not self.queue and len(self.jobs_tree.get_children()) == 0:
            messagebox.showinfo("Info", "No hay nada que limpiar.")
            return
        
        # Confirmar limpieza
        if messagebox.askyesno("Confirmar", "¿Limpiar toda la cola y el estado de transcripciones?"):
            # Limpiar tabla completa (incluyendo transcripciones completadas)
            for item in self.jobs_tree.get_children():
                self.jobs_tree.delete(item)
            
            # Limpiar estructura de datos
            self.queue.clear()
            self.queue_items.clear()
            self._update_queue_label()
            self.log("🗑️ Cola y estado de transcripciones limpiados")

    def _open_config(self):
        dialog = ConfigDialog(self.root, self.config)
        self.root.wait_window(dialog)
        if dialog.result:
            self.config = dialog.result

    def log(self, message: str):
        self.log_text.configure(state='normal')
        self.log_text.insert(tk.END, f"{message}\n")
        self.log_text.yview(tk.END)
        self.log_text.configure(state='disabled')

    def _poll_events(self):
        event = self.event_bus.poll()
        while event:
            if event.type == EventType.LOG:
                self.log(event.payload)
            elif event.type == EventType.PROGRESS:
                try:
                    progress_pct = event.payload * 100
                    self.progress_var.set(progress_pct)
                    self.progress_label.config(text=f"{int(progress_pct)}%")
                except Exception:
                    pass
            elif event.type == EventType.JOB_UPDATE:
                payload = event.payload or {}
                jid = payload.get('job_id')
                file_path = payload.get('file_path')
                fname = payload.get('file_name')
                progress = payload.get('progress', 0.0)
                status = payload.get('status', '')
                eta = payload.get('eta', None)
                
                # Normalizar ruta para sincronizar con la cola (same normalization as in add_to_queue_table)
                tree_id = str(Path(file_path)).lower() if file_path else jid
                
                if not self.jobs_tree.exists(tree_id):
                    self.jobs_tree.insert('', 'end', iid=tree_id, values=(
                        fname, f"{progress*100:.0f}%", status, self._format_eta(eta)
                    ))
                else:
                    self.jobs_tree.item(tree_id, values=(
                        fname, f"{progress*100:.0f}%", status, self._format_eta(eta)
                    ))
            elif event.type == EventType.ERROR:
                messagebox.showerror("Error", event.payload)
                self.log(f"❌ {event.payload}")
            elif event.type == EventType.DONE:
                job = event.payload
                try:
                    self.progress_var.set(100)
                    self.progress_label.config(text="100%")
                except Exception:
                    pass
                self.log(f"✅ {Path(job.get_output_path()).name}")
                # Procesar siguiente archivo en la cola
                self.root.after(500, self._process_queue)
            event = self.event_bus.poll()
        self.root.after(200, self._poll_events)

    def _format_eta(self, eta_seconds):
        if eta_seconds is None or eta_seconds <= 0:
            return "-"
        try:
            s = int(eta_seconds)
            h, rem = divmod(s, 3600)
            m, sec = divmod(rem, 60)
            if h:
                return f"{h}h {m}m"
            if m:
                return f"{m}m {sec}s"
            return f"{sec}s"
        except Exception:
            return "-"

    def start_queue(self):
        """Inicia la transcripción de la cola."""
        if not self.queue:
            messagebox.showwarning("Advertencia", "La cola está vacía. Agrega archivos primero.")
            return
        
        if self.processing:
            messagebox.showinfo("Info", "Ya hay una transcripción en progreso.")
            return
        
        self.processing = True
        self.transcribe_btn.config(state='disabled')
        self.log(f"🚀 Iniciando transcripción de {len(self.queue)} archivo(s)")
        self._process_queue()

    def _process_queue(self):
        """Procesa el siguiente archivo de la cola."""
        if not self.queue or not self.processing:
            if not self.queue and self.processing:
                self.log("✨ Cola completada")
                self.processing = False
                self.transcribe_btn.config(state='normal')
            return
        
        file_path = self.queue.pop(0)
        self._update_queue_label()
        
        # Actualizar estado a "Procesando" en la tabla
        normalized_path = str(Path(file_path)).lower()
        if normalized_path in self.queue_items:
            tree_id = self.queue_items[normalized_path]
            self.jobs_tree.item(tree_id, values=(
                Path(file_path).name, "0%", "Cargando modelo...", "-"
            ))
        
        try:
            self.progress_var.set(0)
            self.progress_label.config(text="0%")
            
            segments = None
            if self.config['fast_mode']:
                try:
                    from transcribe.audio_splitter import split_audio
                    segments = split_audio(file_path)
                except ImportError:
                    segments = [None]
            else:
                segments = [None]

            job = TranscriptionJob(file_path, self.config['model'], WHISPER_DEVICE, segments)
            settings = TranscriptionSettings(
                output_format=OutputFormat[self.config['format']],
                style=TranscriptStyle[self.config['style']]
            )
            job.settings = settings

            worker = TranscriptionWorker(job, self.event_bus)
            worker.start()
            
            self.log(f"📁 Procesando: {Path(file_path).name}")
        except Exception as e:
            self.log(f"❌ Error: {str(e)}")
            self.root.after(500, self._process_queue)


if __name__ == "__main__":
    root = tk.Tk()
    app = TranscriptorGUI(root)
    root.mainloop()
