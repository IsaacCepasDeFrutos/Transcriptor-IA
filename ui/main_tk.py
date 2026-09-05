# ui/main_tk.py
import tkinter as tk
from tkinter import filedialog, ttk, scrolledtext, messagebox
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading
import json
import subprocess
import sys
from urllib.parse import unquote, urlparse

try:
    from tkinterdnd2 import DND_FILES
except Exception:
    DND_FILES = None

from transcribe.settings import TranscriptionSettings, OutputFormat, TranscriptStyle
from transcribe.job import TranscriptionJob
from transcribe.worker import TranscriptionWorker
from ui.event_bus import EventBus, EventType
from app_config import WHISPER_DEVICE, WHISPER_MODEL
import logging

logger = logging.getLogger(__name__)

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
    def __init__(self, parent_app, initial_config):
        # parent_app is the TranscriptorGUI instance; pass its root to Toplevel
        super().__init__(parent_app.root)
        self.parent_app = parent_app
        self.title("Configuración")
        self.geometry("600x750")
        self.resizable(False, False)
        self.configure(bg=COLORS['bg_main'])
        
        self.result = None
        self.model = initial_config.get('model', WHISPER_MODEL)
        self.format = initial_config.get('format', 'TXT')
        self.style = initial_config.get('style', 'PLAIN')
        self.fast_mode = initial_config.get('fast_mode', False)
        self.segment_videos = initial_config.get('segment_videos', False)
        self.language = initial_config.get('language', 'auto')
        self.temperature = initial_config.get('temperature', 0.0)
        self.beam_size = initial_config.get('beam_size', 5)
        
        # make modal relative to the main window
        self.transient(self.parent_app.root)
        self.grab_set()
        
        self._build_ui()
        
    def _build_ui(self):
        main = tk.Frame(self, bg=COLORS['bg_main'])
        main.pack(fill='both', expand=True, padx=0, pady=0)
        
        # HEADER
        header = tk.Frame(main, bg=COLORS['bg_card'], height=60)
        header.pack(fill='x', padx=0, pady=0)
        header.configure(highlightthickness=1, highlightbackground=COLORS['border'])
        
        tk.Label(header, text="⚙️  Configuración", font=('Segoe UI', 14, 'bold'),
                bg=COLORS['bg_card'], fg=COLORS['accent']).pack(padx=24, pady=16, anchor='w')
        
        # CONTENT - Frame expandible para opciones
        scroll_frame = tk.Frame(main, bg=COLORS['bg_main'])
        scroll_frame.pack(fill='both', expand=True, padx=24, pady=20)
        
        tk.Label(scroll_frame, text="Modelo Whisper", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 8))
        
        self.model_var = tk.StringVar(value=self.model)
        model_combo = ttk.Combobox(scroll_frame, textvariable=self.model_var,
                                   values=["tiny", "base", "small", "medium", "large"],
                                   state="readonly", font=('Segoe UI', 10), width=40)
        model_combo.pack(fill='x', pady=(0, 16))
        
        tk.Label(scroll_frame, text="Formato de Salida", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 8))
        
        self.format_var = tk.StringVar(value=self.format)
        format_combo = ttk.Combobox(scroll_frame, textvariable=self.format_var,
                                   values=["TXT", "SRT", "VTT", "DOCX", "ODT"],
                                   state="readonly", font=('Segoe UI', 10), width=40)
        format_combo.pack(fill='x', pady=(0, 16))
        
        tk.Label(scroll_frame, text="Estilo de Transcripción", font=('Segoe UI', 10, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['text_primary']).pack(anchor='w', pady=(0, 8))
        
        self.style_var = tk.StringVar(value=self.style)
        style_combo = ttk.Combobox(scroll_frame, textvariable=self.style_var,
                                  values=["PLAIN", "TIMESTAMPED"],
                                  state="readonly", font=('Segoe UI', 10), width=40)
        style_combo.pack(fill='x', pady=(0, 20))
        
        self.fast_var = tk.BooleanVar(value=self.fast_mode)
        tk.Checkbutton(scroll_frame, text="Modo rápido (CPU + GPU)", variable=self.fast_var,
                      font=('Segoe UI', 10), bg=COLORS['bg_main'], fg=COLORS['text_primary'],
                      selectcolor=COLORS['bg_main'], activebackground=COLORS['bg_main'],
                      activeforeground=COLORS['accent'], relief='flat', bd=0).pack(anchor='w', pady=(0, 12))

        self.segment_videos_var = tk.BooleanVar(value=self.segment_videos)
        tk.Checkbutton(scroll_frame, text="Segmentar archivos (audio y vídeo)", variable=self.segment_videos_var,
                      font=('Segoe UI', 10), bg=COLORS['bg_main'], fg=COLORS['text_primary'],
                      selectcolor=COLORS['bg_main'], activebackground=COLORS['bg_main'],
                      activeforeground=COLORS['accent'], relief='flat', bd=0).pack(anchor='w', pady=(0, 20))
        
        # Opciones avanzadas
        tk.Label(scroll_frame, text="Opciones Avanzadas", font=('Segoe UI', 11, 'bold'),
                bg=COLORS['bg_main'], fg=COLORS['accent']).pack(anchor='w', pady=(0, 12))
        
        # Idioma
        tk.Label(scroll_frame, text="Idioma (auto = detección automática)", font=('Segoe UI', 10),
                bg=COLORS['bg_main'], fg=COLORS['text_secondary']).pack(anchor='w', pady=(0, 4))
        
        self.language_var = tk.StringVar(value=self.language)
        language_combo = ttk.Combobox(scroll_frame, textvariable=self.language_var,
                                     values=["auto", "es", "en", "fr", "de", "it", "pt", "ru", "zh", "ja", "ko"],
                                     state="readonly", font=('Segoe UI', 10), width=40)
        language_combo.pack(fill='x', pady=(0, 12))
        
        # Temperatura
        tk.Label(scroll_frame, text="Temperatura (0.0 = determinista, 1.0 = creativo)", font=('Segoe UI', 10),
                bg=COLORS['bg_main'], fg=COLORS['text_secondary']).pack(anchor='w', pady=(0, 4))
        
        temp_frame = tk.Frame(scroll_frame, bg=COLORS['bg_main'])
        temp_frame.pack(fill='x', pady=(0, 12))
        
        self.temperature_var = tk.DoubleVar(value=self.temperature)
        temp_scale = tk.Scale(temp_frame, from_=0.0, to=1.0, resolution=0.1, orient='horizontal',
                             variable=self.temperature_var, bg=COLORS['bg_main'], fg=COLORS['text_primary'],
                             font=('Segoe UI', 9), length=450, sliderlength=30, troughcolor=COLORS['surface'])
        temp_scale.pack(side='left', fill='x', expand=True)
        
        # Beam size
        tk.Label(scroll_frame, text="Beam Size (1-10, mayor = más preciso pero lento)", font=('Segoe UI', 10),
                bg=COLORS['bg_main'], fg=COLORS['text_secondary']).pack(anchor='w', pady=(0, 4))
        
        beam_frame = tk.Frame(scroll_frame, bg=COLORS['bg_main'])
        beam_frame.pack(fill='x', pady=(0, 30))
        
        self.beam_size_var = tk.IntVar(value=self.beam_size)
        beam_scale = tk.Scale(beam_frame, from_=1, to=10, resolution=1, orient='horizontal',
                             variable=self.beam_size_var, bg=COLORS['bg_main'], fg=COLORS['text_primary'],
                             font=('Segoe UI', 9), length=450, sliderlength=30, troughcolor=COLORS['surface'])
        beam_scale.pack(side='left', fill='x', expand=True)
        
        # BUTTONS - Frame fijo al final
        btn_frame = tk.Frame(main, bg=COLORS['bg_main'])
        btn_frame.pack(fill='x', padx=24, pady=16, side='bottom')

        tk.Button(btn_frame, text="Guardar", command=self._on_apply,
                 bg=COLORS['success'], fg='white', font=('Segoe UI', 10, 'bold'),
                 relief='flat', bd=0, padx=24, pady=10, width=12,
                 activebackground='#1b5e20').pack(side='right', padx=(8, 0))

        tk.Button(btn_frame, text="Cancelar", command=self._on_cancel,
                 bg=COLORS['surface'], fg=COLORS['text_primary'], font=('Segoe UI', 10),
                 relief='flat', bd=0, padx=24, pady=10, width=12,
                 activebackground=COLORS['border']).pack(side='right')
    def _on_save(self):
        self.result = {
            'model': self.model_var.get(),
            'format': self.format_var.get(),
            'style': self.style_var.get(),
            'fast_mode': self.fast_var.get(),
            'segment_videos': self.segment_videos_var.get()
        }
        self.destroy()
    
    def _on_cancel(self):
        self.result = None
        self.destroy()

    def _on_apply(self):
        """Guardar la configuración, aplicarla y cerrar el diálogo."""
        cfg = {
            'model': self.model_var.get(),
            'format': self.format_var.get(),
            'style': self.style_var.get(),
            'fast_mode': self.fast_var.get(),
            'segment_videos': self.segment_videos_var.get(),
            'language': self.language_var.get(),
            'temperature': self.temperature_var.get(),
            'beam_size': self.beam_size_var.get()
        }
        try:
            self.parent_app.config.update(cfg)
            try:
                self.parent_app._save_user_config()
            except Exception:
                messagebox.showwarning("Configuración", "No se pudo guardar la configuración en disco.")
            self.result = cfg
            self.destroy()
        except Exception:
            messagebox.showwarning("Configuración", "No se pudo aplicar la configuración.")


class TranscriptorGUI:
    def __init__(self, root, startup_paths=None, startup_paths_file=None, openwith_queue_file=None):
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
            'fast_mode': False,
            'segment_videos': False,
            'language': 'auto',
            'temperature': 0.0,
            'beam_size': 5
        }

        # Ruta para persistir la configuración del usuario
        from app_config import get_user_data_dir
        self._config_path = get_user_data_dir() / 'user_config.json'

        # Cargar configuración persistida si existe
        self._load_user_config()
        logger.info(f"[GUI] Config cargada: modelo={self.config['model']}, formato={self.config['format']}, device={WHISPER_DEVICE}")
        
        # Cola de transcripción
        self.queue = []  # Lista de rutas de archivo
        self.queue_items = {}  # {file_path: tree_id} para tracking en la tabla
        self.queue_items_lock = threading.Lock()  # Lock para acceso thread-safe a queue_items
        self.processing = False
        self.current_job = None
        self.current_worker = None  # Mantener referencia al worker actual para cancelación
        self._startup_paths = list(startup_paths or [])
        self._startup_paths_file = Path(startup_paths_file) if startup_paths_file else None
        self._openwith_queue_file = Path(openwith_queue_file) if openwith_queue_file else None
        self._startup_queue_poll_attempts = 0
        self._max_startup_queue_poll_attempts = 12
        
        # Extensiones multimedia soportadas (audio y video populares)
        self.AUDIO_EXTENSIONS = {
            # Audio
            '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.wma', '.aiff', '.aif',
            '.amr', '.ac3', '.mka', '.mpa', '.mp2', '.caf',
            # Video
            '.mp4', '.m4v', '.mov', '.mkv', '.avi', '.wmv', '.flv', '.webm', '.mpeg', '.mpg',
            '.3gp', '.3g2', '.ts', '.m2ts', '.mts'
        }
        
        # EventBus
        self.event_bus = EventBus()
        self.executor = ThreadPoolExecutor(max_workers=1)

        self._build_ui()
        self._setup_drag_and_drop()
        self._enqueue_startup_inputs()
        self._poll_startup_queue_files()
        self._poll_events()

    def _consume_startup_paths_file(self, queue_file: Path):
        """Carga y consume un archivo JSON con rutas de inicio."""
        if not queue_file or not queue_file.exists():
            return []

        try:
            # PowerShell 5.1 puede escribir UTF-8 con BOM en archivos existentes.
            raw = queue_file.read_text(encoding='utf-8-sig')
            logger.info(f"[GUI] Leyendo startup queue file: {queue_file} raw={raw!r}")
            parsed = json.loads(raw) if raw else []
            if not isinstance(parsed, list):
                logger.warning(f"[GUI] startup queue file no contiene lista: {queue_file}")
                return []
            queue_file.unlink(missing_ok=True)
            logger.info(f"[GUI] startup queue file consumido: {queue_file} items={parsed}")
            return [str(item) for item in parsed if item]
        except Exception as e:
            logger.warning(f"[GUI] No se pudo consumir archivo de rutas de inicio {queue_file}: {e}")
            return []

    def _poll_startup_queue_files(self):
        """Reintenta durante unos segundos la cola de OpenWith para evitar carreras al arrancar."""
        self._startup_queue_poll_attempts += 1
        logger.info(
            f"[GUI] Poll startup queue attempt={self._startup_queue_poll_attempts} "
            f"startup_paths_file={self._startup_paths_file} exists={self._startup_paths_file.exists() if self._startup_paths_file else False} "
            f"openwith_queue_file={self._openwith_queue_file} exists={self._openwith_queue_file.exists() if self._openwith_queue_file else False}"
        )

        collected_paths = []
        for candidate in (self._startup_paths_file, self._openwith_queue_file):
            for path_value in self._consume_startup_paths_file(candidate):
                if path_value not in collected_paths:
                    collected_paths.append(path_value)

        if collected_paths:
            logger.info(f"[GUI] collected_paths desde archivos de arranque={collected_paths}")
            self.log(f"📥 Recibidos {len(collected_paths)} elemento(s) desde OpenWith")
            added_count, invalid_files, unsupported_files = self._enqueue_paths(collected_paths, interactive=False)
            if added_count > 0:
                self.log(f"✅ Auto-cola OpenWith: {added_count} archivo(s) listo(s) para transcribir")
            if unsupported_files:
                self.log(f"⚠️ Omitidos {len(unsupported_files)} archivo(s) por extensión no soportada")
            if invalid_files:
                self.log(f"⚠️ Omitidos {len(invalid_files)} archivo(s) inválido(s)")

        if self._startup_queue_poll_attempts < self._max_startup_queue_poll_attempts:
            self.root.after(350, self._poll_startup_queue_files)

    def _set_drop_zone_state(self, active: bool):
        """Actualiza el estilo visual de la zona de drop."""
        if not hasattr(self, 'drop_target_widget'):
            return

        if active:
            self.drop_target_widget.configure(
                bg='#e3f2fd',
                highlightthickness=2,
                highlightbackground=COLORS['accent_light']
            )
            if hasattr(self, 'drop_hint_label'):
                self.drop_hint_label.configure(
                    text="🧲 Suelta aquí archivos o carpetas para agregarlos a la cola",
                    fg=COLORS['accent']
                )
        else:
            self.drop_target_widget.configure(
                bg=COLORS['bg_card'],
                highlightthickness=1,
                highlightbackground=COLORS['border']
            )
            if hasattr(self, 'drop_hint_label'):
                self.drop_hint_label.configure(
                    text="Tip: también puedes arrastrar y soltar archivos/carpeta",
                    fg=COLORS['text_secondary']
                )

    def _setup_drag_and_drop(self):
        """Activa arrastrar/soltar si tkinterdnd2 está disponible."""
        if DND_FILES is None:
            logger.info("[GUI] Drag & Drop no disponible: falta tkinterdnd2")
            return

        if not hasattr(self.root, 'drop_target_register') or not hasattr(self.root, 'dnd_bind'):
            logger.info("[GUI] Drag & Drop no disponible: root sin soporte DnD")
            return

        try:
            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind('<<DropEnter>>', self._on_drop_enter)
            self.root.dnd_bind('<<DropLeave>>', self._on_drop_leave)
            self.root.dnd_bind('<<DropPosition>>', self._on_drop_position)
            self.root.dnd_bind('<<Drop>>', self._on_drop_files)
            self.log("🧲 Arrastra y suelta archivos/carpetas en la ventana para agregarlos a la cola")
            logger.info("[GUI] Drag & Drop habilitado")
        except Exception as e:
            logger.warning(f"[GUI] No se pudo habilitar Drag & Drop: {e}")

    def _on_drop_enter(self, event):
        self._set_drop_zone_state(True)
        return getattr(event, 'action', 'copy')

    def _on_drop_position(self, event):
        return getattr(event, 'action', 'copy')

    def _on_drop_leave(self, event):
        self._set_drop_zone_state(False)
        return getattr(event, 'action', 'copy')

    def _parse_drop_data(self, data: str):
        """Convierte `event.data` de tkdnd en lista de rutas."""
        if not data:
            return []

        try:
            items = list(self.root.tk.splitlist(data))
        except Exception:
            items = [data]

        parsed = []
        for item in items:
            if not item:
                continue
            # Limpieza típica de tkdnd: llaves alrededor de rutas con espacios
            if item.startswith('{') and item.endswith('}'):
                item = item[1:-1]
            parsed.append(item)
        return parsed

    def _on_drop_files(self, event):
        """Maneja archivos/carpetas soltados sobre la ventana principal."""
        self._set_drop_zone_state(False)
        paths = self._parse_drop_data(getattr(event, 'data', ''))
        if not paths:
            return

        added_count, invalid_files, unsupported_files = self._enqueue_paths(paths, interactive=False)

        if added_count > 0:
            self.log(f"📥 Drop: {added_count} archivo(s) agregado(s) a la cola")
        if unsupported_files:
            self.log(f"⚠️ Drop: {len(unsupported_files)} archivo(s) omitido(s) por formato")
        if invalid_files:
            self.log(f"⚠️ Drop: {len(invalid_files)} archivo(s) inválido(s)")
        return getattr(event, 'action', 'copy')

    def _enqueue_startup_inputs(self):
        """Agrega a la cola el array de rutas recibido al arrancar la app."""
        args = list(self._startup_paths)
        if not args:
            args = [a for a in sys.argv[1:] if a and not a.startswith('-')]
        if not args:
            return

        args = [self._normalize_input_path(a) for a in args]
        args = [a for a in args if a]
        logger.info(f"[GUI] startup_paths normalizados={args}")
        if not args:
            return

        self.log(f"📥 Recibidos {len(args)} elemento(s) desde apertura del sistema")
        added_count, invalid_files, unsupported_files = self._enqueue_paths(args, interactive=False)

        if added_count > 0:
            self.log(f"✅ Auto-cola: {added_count} archivo(s) listo(s) para transcribir")

        if unsupported_files:
            self.log(f"⚠️ Omitidos {len(unsupported_files)} archivo(s) por extensión no soportada")
        if invalid_files:
            self.log(f"⚠️ Omitidos {len(invalid_files)} archivo(s) inválido(s)")

    def _enqueue_paths(self, paths, interactive=True):
        """Agrega una lista de rutas (archivos o carpetas) a la cola.

        Retorna: (added_count, invalid_files, unsupported_files)
        invalid_files: [(name, error)]
        unsupported_files: [name]
        """
        added_count = 0
        invalid_files = []
        unsupported_files = []

        from transcribe.worker import validate_audio_file

        for raw_path in paths:
            normalized_path = self._normalize_input_path(raw_path)
            logger.info(f"[GUI] enqueue raw_path={raw_path!r} normalized_path={normalized_path!r}")
            if not normalized_path:
                continue
            path_obj = Path(normalized_path)
            logger.info(f"[GUI] enqueue exists={path_obj.exists()} is_file={path_obj.is_file()} is_dir={path_obj.is_dir()} suffix={path_obj.suffix.lower()}")

            if path_obj.is_file():
                if path_obj.suffix.lower() not in self.AUDIO_EXTENSIONS:
                    unsupported_files.append(path_obj.name)
                    continue

                validation = validate_audio_file(path_obj)
                if validation['valid']:
                    file_str = str(path_obj)
                    if file_str not in self.queue:
                        self.queue.append(file_str)
                        self._add_to_queue_table(file_str, duration=validation['duration'])
                        added_count += 1
                else:
                    invalid_files.append((path_obj.name, validation['error']))
                continue

            if path_obj.is_dir():
                files = self._find_audio_files(str(path_obj))
                for file_path in files:
                    validation = validate_audio_file(file_path)
                    if validation['valid']:
                        if file_path not in self.queue:
                            self.queue.append(file_path)
                            self._add_to_queue_table(file_path, duration=validation['duration'])
                            added_count += 1
                    else:
                        invalid_files.append((Path(file_path).name, validation['error']))
                continue

            # Ruta inexistente o no válida
            invalid_files.append((str(path_obj), "Ruta no válida o inexistente"))

        if added_count > 0:
            self._update_queue_label()

        if interactive and invalid_files:
            invalid_list = "\n".join([f"- {name}: {error}" for name, error in invalid_files[:3]])
            if len(invalid_files) > 3:
                invalid_list += f"\n... y {len(invalid_files) - 3} más"
            messagebox.showwarning("Archivos inválidos omitidos", 
                                 f"Los siguientes archivos no pudieron validarse:\n\n{invalid_list}")

        return added_count, invalid_files, unsupported_files

    def _normalize_input_path(self, raw_path):
        """Normaliza rutas recibidas por CLI/Drop (comillas, llaves y file://)."""
        if raw_path is None:
            return None

        p = str(raw_path).strip()
        if not p:
            return None

        # Formato de tkdnd para paths con espacios
        if p.startswith('{') and p.endswith('}'):
            p = p[1:-1]

        # Comillas envolventes
        if (p.startswith('"') and p.endswith('"')) or (p.startswith("'") and p.endswith("'")):
            p = p[1:-1]

        # URL tipo file:///...
        if p.lower().startswith('file://'):
            parsed = urlparse(p)
            p = unquote(parsed.path)
            # En Windows file:///C:/... -> /C:/...
            if sys.platform.startswith('win') and len(p) >= 3 and p[0] == '/' and p[2] == ':':
                p = p[1:]

        return p.strip()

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
                 activebackground=COLORS['accent']).pack(side='right')
        
        # CONTENT
        content = tk.Frame(main, bg=COLORS['bg_main'])
        content.pack(fill='both', expand=True, padx=16, pady=16)
        
        # INPUT CARD (entrada manual)
        input_card = tk.Frame(content, bg=COLORS['bg_card'], relief='flat')
        input_card.pack(fill='x', pady=(0, 12))
        input_card.configure(highlightthickness=1, highlightbackground=COLORS['border'])
        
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
        

        tk.Button(file_frame, text="📄 Archivo", command=self.browse_file,
             font=('Segoe UI', 9, 'bold'), bg=COLORS['accent_light'], fg='white',
             relief='flat', bd=0, cursor='hand2', padx=10, pady=6,
             activebackground=COLORS['accent']).pack(side='left', padx=(8, 0))

        tk.Button(file_frame, text="📂 Carpeta", command=self.browse_dir,
             font=('Segoe UI', 9, 'bold'), bg=COLORS['accent_light'], fg='white',
             relief='flat', bd=0, cursor='hand2', padx=10, pady=6,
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
        
        self.queue_eta_label = tk.Label(queue_frame, text="ETA cola: -",
                        font=('Segoe UI', 8), bg=COLORS['bg_card'], fg=COLORS['text_secondary'])
        self.queue_eta_label.pack(side='left', padx=(12,0))
        
        tk.Button(queue_frame, text="🗑️  Limpiar cola", command=self.clear_queue,
                 font=('Segoe UI', 8), bg='#ef5350', fg='white',
                 relief='flat', bd=0, cursor='hand2', padx=8, pady=2,
                 activebackground='#e53935').pack(side='left', padx=(12, 0))
        
        # STATE TABLE CARD
        table_card = tk.Frame(content, bg=COLORS['bg_card'], relief='flat')
        table_card.pack(fill='both', expand=True, pady=(0, 12))
        table_card.configure(highlightthickness=1, highlightbackground=COLORS['border'])
        self.drop_target_widget = table_card
        
        table_label = tk.Frame(table_card, bg=COLORS['bg_card'])
        table_label.pack(fill='x', padx=16, pady=(12, 8))
        
        tk.Label(table_label, text="Estado de Transcripciones", font=('Segoe UI', 9, 'bold'),
                bg=COLORS['bg_card'], fg=COLORS['text_primary']).pack(anchor='w')

        self.drop_hint_label = tk.Label(
            table_label,
            text="Tip: arrastra y suelta aquí archivos/carpetas para añadir a la cola",
            font=('Segoe UI', 8),
            bg=COLORS['bg_card'],
            fg=COLORS['text_secondary']
        )
        self.drop_hint_label.pack(anchor='e')
        
        table_inner = tk.Frame(table_card, bg=COLORS['bg_card'])
        table_inner.pack(fill='both', expand=True, padx=16, pady=(0, 14))
        
        cols = ("file", "duration", "percent", "status", "eta")
        self.jobs_tree = ttk.Treeview(table_inner, columns=cols, show='headings', height=8)
        self.jobs_tree.heading('file', text='Archivo')
        self.jobs_tree.heading('duration', text='Duración')
        self.jobs_tree.heading('percent', text='%')
        self.jobs_tree.heading('status', text='Estado')
        self.jobs_tree.heading('eta', text='ETA')
        self.jobs_tree.column('file', width=350)
        self.jobs_tree.column('duration', width=80, anchor='center')
        self.jobs_tree.column('percent', width=60, anchor='center')
        self.jobs_tree.column('status', width=180)
        self.jobs_tree.column('eta', width=100, anchor='center')
        
        scrollbar = ttk.Scrollbar(table_inner, orient='vertical', command=self.jobs_tree.yview)
        self.jobs_tree.configure(yscroll=scrollbar.set)
        self.jobs_tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        # Menú contextual con clic derecho en la tabla
        self.jobs_tree.bind('<Button-3>', self._on_tree_right_click)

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
        self.transcribe_btn.pack(side='left', padx=(0, 8))

        self.pause_btn = tk.Button(
            right_btn, text="⏸  Pausar", command=self._pause_current,
            bg='#f57c00', fg='white', font=('Segoe UI', 10, 'bold'),
            relief='flat', bd=0, cursor='hand2', padx=20, pady=8,
            activebackground='#e65100', activeforeground='white',
            state='disabled'
        )
        self.pause_btn.pack(side='left', padx=(0, 8))

        self.cancel_btn = tk.Button(
            right_btn, text="⏹  Cancelar", command=self.cancel_current,
            bg='#ef5350', fg='white', font=('Segoe UI', 10, 'bold'),
            relief='flat', bd=0, cursor='hand2', padx=20, pady=8,
            activebackground='#e53935', activeforeground='white',
            state='disabled'
        )
        self.cancel_btn.pack(side='left')
        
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

    def browse_file(self):
        """Abre diálogo para seleccionar un archivo de audio/video."""
        file_path = filedialog.askopenfilename(
            title="Selecciona archivo de audio/video",
            filetypes=[
                ("Archivos de audio/video", " ".join(f"*{ext}" for ext in sorted(self.AUDIO_EXTENSIONS))),
                ("Todos", "*.*")
            ]
        )
        if file_path:
            self.folder_entry.delete(0, tk.END)
            self.folder_entry.insert(0, file_path)

    def browse_dir(self):
        """Abre diálogo para seleccionar una carpeta con archivos de audio/video."""
        folder_path = filedialog.askdirectory(
            title="Selecciona una carpeta con archivos de audio/video"
        )
        if folder_path:
            self.folder_entry.delete(0, tk.END)
            self.folder_entry.insert(0, folder_path)
    
    def _find_audio_files(self, folder):
        """Busca recursivamente archivos de audio/video (case-insensitive)."""
        folder_path = Path(folder)
        audio_files = []
        for file_path in folder_path.rglob('*'):
            if file_path.is_file():
                ext = file_path.suffix.lower()
                if ext in self.AUDIO_EXTENSIONS:
                    audio_files.append(str(file_path))
        return sorted(audio_files)
    
    def add_to_queue(self):
        """Agrega archivo(s) o archivos de una carpeta a la cola."""
        path = self.folder_entry.get()
        if not path:
            messagebox.showwarning("Advertencia", "Selecciona un archivo o carpeta primero.")
            return

        path_obj = Path(path)
        if not path_obj.exists():
            messagebox.showwarning("Advertencia", "La ruta no existe o no es válida.")
            return

        added_count, invalid_files, unsupported_files = self._enqueue_paths([path], interactive=True)

        if path_obj.is_file() and path_obj.suffix.lower() not in self.AUDIO_EXTENSIONS:
            messagebox.showwarning("Advertencia", f"Archivo no soportado: {path_obj.suffix}")
            return

        if added_count > 0:
            if path_obj.is_file():
                self.log(f"📄 Se agregó: {path_obj.name}")
            else:
                self.log(f"📂 Se agregaron {added_count} archivo(s) válido(s) de la carpeta")
            self.folder_entry.delete(0, tk.END)
        elif not invalid_files and not unsupported_files:
            messagebox.showinfo("Info", "Los archivos seleccionados ya estaban en la cola.")
    
    def _add_to_queue_table(self, file_path, duration=None):
        """Agrega un archivo a la tabla con estado 'En cola'.
        
        Se puede pasar 'duration' directamente para evitar recargar el audio.
        """
        file_name = Path(file_path).name
        # Normalizar ruta para ID único (lowercase para evitar problemas en Windows)
        normalized_path = str(Path(file_path)).lower()
        tree_id = normalized_path

        if not self.jobs_tree.exists(tree_id):
            # Detectar si hay un checkpoint (transcripción interrumpida, se puede reanudar)
            _initial_status = 'En cola'
            _initial_pct = '0%'
            if TranscriptionJob.has_checkpoint(file_path):
                try:
                    _ckpt = TranscriptionJob.from_checkpoint(
                        TranscriptionJob.get_checkpoint_path(file_path)
                    )
                    _n_done = _ckpt.start_segment_idx
                    _n_total = max(len(_ckpt.segments), 1)
                    _initial_pct = f'{int(_n_done / _n_total * 100)}%'
                    _initial_status = '↩ Reanudar'
                except Exception:
                    pass
            self.jobs_tree.insert('', 'end', iid=tree_id, values=(
                file_name, self._format_duration(duration), _initial_pct, _initial_status, "-"
            ))
            # Guardar metadata para este item
            with self.queue_items_lock:
                self.queue_items[normalized_path] = {
                    'tree_id': tree_id,
                    'duration': duration,
                    'state': 'queued',
                    'output_path': None,
                    'file_path': file_path,
                }

    def _update_queue_label(self):
        self.queue_label.config(text=f"Cola: {len(self.queue)} archivo(s)")
        # Calcular ETA estimada de la cola sumando duraciones conocidas
        try:
            multiplier = 1.1  # factor heurístico (por modelo/overhead)
            overhead_per_file = 8  # segundos de overhead por archivo
            total_sec = 0
            for p in self.queue:
                normalized = str(Path(p)).lower()
                with self.queue_items_lock:
                    entry = self.queue_items.get(normalized)
                dur = None
                if isinstance(entry, dict):
                    dur = entry.get('duration')
                # fallback a cero
                if not dur:
                    dur = 0
                total_sec += dur * multiplier + overhead_per_file
            self.queue_eta_label.config(text=f"ETA cola: {self._format_eta(total_sec)}")
        except Exception:
            self.queue_eta_label.config(text="ETA cola: -")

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
        dialog = ConfigDialog(self, self.config)
        self.root.wait_window(dialog)
        if dialog.result:
            self.config = dialog.result
            logger.info(f"[GUI] Config actualizada: modelo={self.config['model']}, formato={self.config['format']}, lang={self.config.get('language','auto')}, temp={self.config.get('temperature',0.0)}, beam={self.config.get('beam_size',5)}")
            self.log(f"⚙️  Config: modelo={self.config['model']} | formato={self.config['format']} | lang={self.config.get('language','auto')} | temp={self.config.get('temperature',0.0)} | beam={self.config.get('beam_size',5)}")
            # persistir en disco
            try:
                self._save_user_config()
            except Exception:
                self.log("⚠️ No se pudo guardar la configuración en disco")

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
                
                # Solo procesar si es del worker actual (evitar actualizaciones de workers cancelados)
                should_process = False
                if self.current_worker and self.current_worker.job:
                    current_file = str(self.current_worker.job.file_path).lower()
                    event_file = str(Path(file_path)).lower() if file_path else None
                    should_process = (event_file == current_file)
                
                if should_process:
                    fname = payload.get('file_name')
                    progress = payload.get('progress', 0.0)
                    status = payload.get('status', '')
                    eta = payload.get('eta', None)
                    file_duration = payload.get('file_duration', None)

                    # Normalizar ruta para sincronizar con la cola
                    tree_id = str(Path(file_path)).lower() if file_path else jid

                    # Si no tenemos duration desde el evento, intentar leer de metadata en queue_items
                    if not file_duration and tree_id in self.queue_items:
                        entry = self.queue_items.get(tree_id)
                        if isinstance(entry, dict):
                            file_duration = entry.get('duration')

                    # Insertar o actualizar fila con la columna de duración
                    if not self.jobs_tree.exists(tree_id):
                        self.jobs_tree.insert('', 'end', iid=tree_id, values=(
                            fname, self._format_duration(file_duration), f"{progress*100:.0f}%", status, self._format_eta(eta)
                        ))
                        # guardar metadata si no existía
                        if tree_id not in self.queue_items:
                            self.queue_items[tree_id] = {'tree_id': tree_id, 'duration': file_duration}
                    else:
                        self.jobs_tree.item(tree_id, values=(
                            fname, self._format_duration(file_duration), f"{progress*100:.0f}%", status, self._format_eta(eta)
                        ))
                    # Actualizar ETA de la cola incluyendo el archivo en curso
                    try:
                        multiplier = 1.1
                        overhead_per_file = 8
                        queued_sec = 0
                        for p in self.queue:
                            n = str(Path(p)).lower()
                            e = self.queue_items.get(n)
                            dur = None
                            if isinstance(e, dict):
                                dur = e.get('duration')
                            if not dur:
                                dur = 0
                            queued_sec += dur * multiplier + overhead_per_file
                        current_eta = eta if eta and eta > 0 else 0
                        total_eta = current_eta + queued_sec
                        self.queue_eta_label.config(text=f"ETA cola: {self._format_eta(total_eta)}")
                    except Exception:
                        pass
            elif event.type == EventType.ERROR:
                error_msg = event.payload
                # Solo procesar si NO hay un worker actual o si es del worker que está corriendo
                # Esto evita que eventos de workers cancelados afecten al worker nuevo
                if not self.current_worker:
                    self.log(f"❌ Error de worker anterior (ignorado): {error_msg}")
                else:
                    is_cancel_event = isinstance(error_msg, str) and "cancelad" in error_msg.lower()
                    # Mostrar error específico al usuario
                    if is_cancel_event:
                        # No mostrar diálogo para cancelaciones intencionales
                        self.log(f"⚠️ {error_msg}")
                    elif "no encontrado" in error_msg.lower():
                        messagebox.showerror("Archivo no encontrado", error_msg)
                    elif "permisos" in error_msg.lower() or "permission" in error_msg.lower():
                        messagebox.showerror("Error de permisos", error_msg)
                    elif "inválido" in error_msg.lower() or "invalid" in error_msg.lower():
                        messagebox.showerror("Archivo inválido", error_msg)
                    else:
                        messagebox.showerror("Error", error_msg)
                        self.log(f"❌ {error_msg}")
                    
                    # Marcar estado final en la tabla
                    if self.current_worker.job:
                        file_path = str(self.current_worker.job.file_path)
                        tree_id = str(Path(file_path)).lower()
                        duration = None
                        final_state = 'cancelled' if is_cancel_event else 'error'
                        final_status = "Cancelado" if is_cancel_event else "Error"
                        with self.queue_items_lock:
                            if tree_id in self.queue_items and isinstance(self.queue_items[tree_id], dict):
                                duration = self.queue_items[tree_id].get('duration')
                            if tree_id in self.queue_items:
                                self.queue_items[tree_id]['state'] = final_state
                        if self.jobs_tree.exists(tree_id):
                            self.jobs_tree.item(tree_id, values=(
                                Path(file_path).name, self._format_duration(duration), "0%", final_status, "-"
                            ))
                    # Continuar con siguiente archivo
                    self.current_worker = None
                    self._update_pause_btn()
                    self.root.after(500, self._process_queue)
            elif event.type == EventType.DONE:
                # Solo procesar si hay un worker actual
                # Esto evita que eventos de workers cancelados afecten al worker nuevo
                if self.current_worker:
                    job = event.payload
                    try:
                        self.progress_var.set(100)
                        self.progress_label.config(text="100%")
                    except Exception:
                        pass
                    # Guardar output_path y marcar estado 'done'
                    try:
                        out_path = job.get_output_path()
                        file_key = str(job.file_path).lower()
                        with self.queue_items_lock:
                            if file_key in self.queue_items:
                                self.queue_items[file_key]['state'] = 'done'
                                self.queue_items[file_key]['output_path'] = str(out_path)
                    except Exception:
                        pass
                    self.log(f"✅ {Path(job.get_output_path()).name}")
                    # Limpiar worker actual
                    self.current_worker = None
                    self._update_pause_btn()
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

    def _format_duration(self, seconds):
        if seconds is None or seconds <= 0:
            return "-"
        try:
            s = int(seconds)
            m, sec = divmod(s, 60)
            if m:
                return f"{m}m {sec}s"
            return f"{sec}s"
        except Exception:
            return "-"

    def _load_user_config(self):
        try:
            if self._config_path.exists():
                with open(self._config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # Merge defaults with persisted
                    for k, v in data.items():
                        self.config[k] = v
                logger.info(f"[GUI] Configuración cargada desde: {self._config_path}")
        except Exception:
            # no bloquear si falla la carga
            pass

    def _save_user_config(self):
        try:
            with open(self._config_path, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            logger.info(f"[GUI] Configuración guardada: {self._config_path}")
        except Exception:
            raise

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
        self.pause_btn.config(state='normal')
        self.cancel_btn.config(state='normal')
        logger.info(f"[GUI] Iniciando cola: {len(self.queue)} archivo(s) | modelo={self.config['model']} | device={WHISPER_DEVICE} | formato={self.config['format']} | lang={self.config.get('language','auto')}")
        self.log(f"🚀 Iniciando transcripción de {len(self.queue)} archivo(s) | modelo={self.config['model']} | device={WHISPER_DEVICE} | formato={self.config['format']}")
        self._process_queue()
    
    def cancel_current(self):
        """Cancela la transcripción actual (con diálogo de confirmación)."""
        if not self.processing or not self.current_worker:
            messagebox.showinfo("Info", "No hay ninguna transcripción en progreso.")
            return

        if messagebox.askyesno("Confirmar cancelación", "¿Deseas cancelar la transcripción actual?"):
            logger.info(f"[GUI] Cancelación solicitada por usuario: {self.current_worker.job.file_path.name if self.current_worker and self.current_worker.job else 'desconocido'}")
            self.log("⚠️ Cancelando transcripción actual...")
            self.current_worker.cancel()
            if self.current_worker.job:
                file_path = str(self.current_worker.job.file_path)
                tree_id = str(Path(file_path)).lower()
                dur = None
                with self.queue_items_lock:
                    if tree_id in self.queue_items:
                        self.queue_items[tree_id]['state'] = 'cancelled'
                        dur = self.queue_items[tree_id].get('duration')
                if self.jobs_tree.exists(tree_id):
                    self.jobs_tree.item(tree_id, values=(
                        Path(file_path).name, self._format_duration(dur), "0%", "Cancelado", "-"
                    ))
            self.pause_btn.config(state='disabled', text='⏸  Pausar', command=self._pause_current)
            self.cancel_btn.config(state='disabled')
            self.log("⏳ Esperando a que el proceso actual termine de cancelar...")

    def _process_queue(self):
        """Procesa el siguiente archivo de la cola."""
        if self.current_worker:
            if self.current_worker.is_alive():
                return
            self.current_worker = None

        if not self.queue or not self.processing:
            if not self.queue and self.processing:
                self.log("✨ Cola completada")
                self.processing = False
                self.current_worker = None
                self.transcribe_btn.config(state='normal')
                self.pause_btn.config(state='disabled', text='⏸  Pausar')
                self.cancel_btn.config(state='disabled')
            return
        
        file_path = self.queue.pop(0)
        self._update_queue_label()
        logger.info(f"[GUI] Procesando siguiente archivo: {Path(file_path).name} (quedan {len(self.queue)} en cola)")
        self.log(f"📁 Procesando: {Path(file_path).name} (quedan {len(self.queue)} en cola)")
        normalized_path = str(Path(file_path)).lower()
        if normalized_path in self.queue_items:
            entry = self.queue_items.get(normalized_path)
            tree_id = entry['tree_id'] if isinstance(entry, dict) else entry
            duration = entry.get('duration') if isinstance(entry, dict) else None
            if isinstance(entry, dict):
                entry['state'] = 'processing'
            self.jobs_tree.item(tree_id, values=(
                Path(file_path).name, self._format_duration(duration), "0%", "Cargando modelo...", "-"
            ))
        
        try:
            self.progress_var.set(0)
            self.progress_label.config(text="0%")
            
            segments = None
            # Segmentación inteligente: dividir por 1 minuto si está activado
            try:
                # Si el usuario activó la segmentación, usar segmentación por duración
                if self.config.get('segment_videos', False):
                    try:
                        from transcribe.worker import generate_segments_by_duration
                        segments = generate_segments_by_duration(file_path, segment_duration_seconds=60)
                    except (ImportError, Exception):
                        # Fallback a split_audio si está disponible
                        try:
                            from transcribe.audio_splitter import split_audio
                            segments = split_audio(file_path)
                        except (ImportError, Exception):
                            segments = [None]
                else:
                    # Si no se solicita segmentación por el usuario, respetar fast_mode como antes
                    if self.config.get('fast_mode', False):
                        try:
                            from transcribe.audio_splitter import split_audio
                            segments = split_audio(file_path)
                        except ImportError:
                            segments = [None]
                        except Exception:
                            segments = [None]
                    else:
                        segments = [None]
            except Exception:
                segments = [None]

            # ── CHECKPOINT: intentar reanudar transcripción previa ────────────────
            job = None
            _ckpt_path = TranscriptionJob.get_checkpoint_path(file_path)
            if _ckpt_path.exists():
                try:
                    job = TranscriptionJob.from_checkpoint(_ckpt_path)
                    _cs = job.checkpoint_settings or {}
                    _lang = _cs.get('language', self.config.get('language', 'auto'))
                    if _lang == 'auto':
                        _lang = None
                    job.settings = TranscriptionSettings(
                        output_format=OutputFormat[_cs.get('output_format', self.config['format'])],
                        style=TranscriptStyle[_cs.get('style', self.config['style'])],
                        language=_lang,
                        temperature=_cs.get('temperature', self.config.get('temperature', 0.0)),
                        beam_size=_cs.get('beam_size', self.config.get('beam_size', 5)),
                    )
                    _n_done = job.start_segment_idx
                    _n_total = len(job.segments)
                    self.log(f"↩ Reanudando '{Path(file_path).name}' desde segmento {_n_done}/{_n_total}")
                    logger.info(f"[GUI] Checkpoint restaurado: {_ckpt_path}, seg {_n_done}/{_n_total}")
                except Exception as _ckpt_err:
                    logger.warning(f"[GUI] Checkpoint inválido, iniciando desde cero: {_ckpt_err}")
                    job = None
            # ─────────────────────────────────────────────────────────────────────
            if job is None:
                # Trabajo nuevo (sin checkpoint o checkpoint inválido)
                language = self.config.get('language', 'auto')
                if language == 'auto':
                    language = None  # None = auto-detección en Whisper
                settings = TranscriptionSettings(
                    output_format=OutputFormat[self.config['format']],
                    style=TranscriptStyle[self.config['style']],
                    language=language,
                    temperature=self.config.get('temperature', 0.0),
                    beam_size=self.config.get('beam_size', 5)
                )
                job = TranscriptionJob(file_path, self.config['model'], WHISPER_DEVICE, segments)
                job.settings = settings
            logger.info(f"[GUI] Job listo: modelo={job.model_name}, device={job.device}, segs={len(job.segments)}, formato={job.settings.output_format.name}, lang={job.settings.language or 'auto'}, temp={job.settings.temperature}, beam={job.settings.beam_size}, start_idx={job.start_segment_idx}")

            worker = TranscriptionWorker(job, self.event_bus)
            self.current_worker = worker  # Guardar referencia para cancelación
            worker.start()
        except Exception as e:
            logger.error(f"[GUI] Error al crear/lanzar worker: {type(e).__name__}: {e}", exc_info=True)
            self.log(f"❌ Error al iniciar: {str(e)}")
            self.current_worker = None
            self.root.after(500, self._process_queue)

    # ─────────────────────────────────────────────────────────────────────────
    # CONTROLES POR TRANSCRIPCIÓN: Pausar / Reanudar / Cancelar / Eliminar / Carpeta
    # ─────────────────────────────────────────────────────────────────────────

    def _update_pause_btn(self):
        """Sincroniza el botón Pausar/Reanudar con el estado real del worker."""
        if not self.processing or not self.current_worker:
            self.pause_btn.config(state='disabled', text='⏸  Pausar',
                                  command=self._pause_current, bg='#f57c00')
        elif self.current_worker.is_paused():
            self.pause_btn.config(state='normal', text='▶  Reanudar',
                                  command=self._resume_current, bg=COLORS['accent_light'])
        else:
            self.pause_btn.config(state='normal', text='⏸  Pausar',
                                  command=self._pause_current, bg='#f57c00')

    def _pause_current(self):
        """Pausa la transcripción activa y guarda checkpoint."""
        if not self.processing or not self.current_worker:
            return
        
        # Calcular metadata de pausa: índice del segmento y progreso actual
        current_seg_idx = self.current_worker.job.start_segment_idx if self.current_worker.job else 0
        progress_pct = (self.current_worker.job.progress * 100.0) if self.current_worker.job else 0.0
        
        # Pausar y guardar checkpoint con metadata
        self.current_worker.pause_with_checkpoint(current_segment_idx=current_seg_idx, progress_pct=progress_pct)
        
        tree_id = str(self.current_worker.job.file_path).lower() if self.current_worker.job else None
        with self.queue_items_lock:
            if tree_id and tree_id in self.queue_items:
                self.queue_items[tree_id]['state'] = 'paused'
        
        if tree_id and self.jobs_tree.exists(tree_id):
            vals = self.jobs_tree.item(tree_id, 'values')
            self.jobs_tree.item(tree_id, values=(vals[0], vals[1], vals[2], '⏸ Pausado', vals[4]))
        
        self.pause_btn.config(text='▶  Reanudar', command=self._resume_current,
                              bg=COLORS['accent_light'])
        self.log("⏸ Transcripción pausada")
        logger.info(f"[GUI] Pausado: {self.current_worker.job.file_path.name if self.current_worker.job else '?'}")

    def _resume_current(self):
        """Reanuda la transcripción pausada."""
        if not self.processing or not self.current_worker:
            return
        self.current_worker.resume()
        tree_id = str(self.current_worker.job.file_path).lower() if self.current_worker.job else None
        with self.queue_items_lock:
            if tree_id and tree_id in self.queue_items:
                self.queue_items[tree_id]['state'] = 'processing'
        if tree_id and self.jobs_tree.exists(tree_id):
            vals = self.jobs_tree.item(tree_id, 'values')
            self.jobs_tree.item(tree_id, values=(vals[0], vals[1], vals[2], 'Transcribiendo...', vals[4]))
        self.pause_btn.config(text='⏸  Pausar', command=self._pause_current, bg='#f57c00')
        self.log("▶ Transcripción reanudada")
        logger.info(f"[GUI] Reanudado: {self.current_worker.job.file_path.name if self.current_worker.job else '?'}")

    def _cancel_item(self, tree_id):
        """Cancela el item activo desde el menú contextual (sin diálogo)."""
        if not self.current_worker or not self.current_worker.job:
            return
        current_tid = str(self.current_worker.job.file_path).lower()
        if current_tid != tree_id:
            return
        self.log("⚠️ Cancelando transcripción (menú contextual)...")
        logger.info(f"[GUI] Cancelación por menú contextual: {tree_id}")
        self.current_worker.cancel()
        
        dur = None
        with self.queue_items_lock:
            if tree_id in self.queue_items:
                self.queue_items[tree_id]['state'] = 'cancelled'
                dur = self.queue_items[tree_id].get('duration')
        
        if self.jobs_tree.exists(tree_id):
            fname = Path(self.current_worker.job.file_path).name
            self.jobs_tree.item(tree_id, values=(fname, self._format_duration(dur), "0%", "Cancelado", "-"))
        self.pause_btn.config(state='disabled', text='⏸  Pausar', command=self._pause_current)
        self.cancel_btn.config(state='disabled')
        self.log("⏳ Esperando a que el proceso actual termine de cancelar...")

    def _move_to_front(self, tree_id, file_path):
        """Mueve un item en espera al principio de la cola (se procesará el siguiente)."""
        if file_path not in self.queue:
            return
        self.queue.remove(file_path)
        self.queue.insert(0, file_path)
        # Reordenar también en la tabla Treeview: mover la fila al principio
        try:
            self.jobs_tree.move(tree_id, '', 0)
        except Exception:
            pass
        name = Path(file_path).name
        self.log(f"⬆ Movido al inicio de la cola: {name}")
        logger.info(f"[GUI] Movido al inicio: {tree_id}")

    def _remove_from_queue(self, tree_id, file_path):
        """Elimina un item en espera ('En cola') sin haberlo iniciado."""
        if file_path and file_path in self.queue:
            self.queue.remove(file_path)
        if self.jobs_tree.exists(tree_id):
            self.jobs_tree.delete(tree_id)
        with self.queue_items_lock:
            if tree_id in self.queue_items:
                del self.queue_items[tree_id]
        self._update_queue_label()
        name = Path(file_path).name if file_path else tree_id
        self.log(f"🗑 Eliminado de la cola: {name}")
        logger.info(f"[GUI] Eliminado de la cola: {tree_id}")

    def _open_folder(self, path_str):
        """Abre el explorador en la carpeta que contiene el archivo indicado."""
        try:
            p = Path(path_str)
            if sys.platform == 'win32':
                if p.exists():
                    subprocess.Popen(['explorer', '/select,', str(p)])
                else:
                    subprocess.Popen(['explorer', str(p.parent)])
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', str(p.parent)])
            else:
                subprocess.Popen(['xdg-open', str(p.parent)])
            logger.info(f"[GUI] Abriendo carpeta: {p.parent}")
        except Exception as e:
            logger.warning(f"[GUI] No se pudo abrir carpeta: {e}")
            messagebox.showwarning("Aviso", f"No se pudo abrir la carpeta:\n{e}")

    def _on_tree_right_click(self, event):
        """Menú contextual al hacer clic derecho en un item de la tabla."""
        row_id = self.jobs_tree.identify_row(event.y)
        if not row_id:
            return
        self.jobs_tree.selection_set(row_id)

        entry = self.queue_items.get(row_id, {})
        if not isinstance(entry, dict):
            entry = {}
        state = entry.get('state', 'queued')
        output_path = entry.get('output_path')
        file_path = entry.get('file_path')

        is_current = (
            self.current_worker is not None
            and self.current_worker.job is not None
            and str(self.current_worker.job.file_path).lower() == row_id
        )

        menu = tk.Menu(self.root, tearoff=0)
        has_items = False

        # Acciones según estado del item
        if is_current and state == 'processing':
            menu.add_command(label="⏸  Pausar", command=self._pause_current)
            menu.add_command(label="⏹  Cancelar", command=lambda: self._cancel_item(row_id))
            has_items = True
        elif is_current and state == 'paused':
            menu.add_command(label="▶  Reanudar", command=self._resume_current)
            menu.add_command(label="⏹  Cancelar", command=lambda: self._cancel_item(row_id))
            has_items = True
        elif state == 'queued':
            fp = file_path or row_id
            # Solo mostrar "Mover al inicio" si no es ya el primero de la cola
            _queue_pos = self.queue.index(fp) if fp and fp in self.queue else -1
            if _queue_pos > 0:
                menu.add_command(label="⬆  Mover al inicio de la cola",
                                 command=lambda: self._move_to_front(row_id, fp))
            menu.add_command(label="🗑  Eliminar de la cola",
                             command=lambda: self._remove_from_queue(row_id, fp))
            has_items = True

        # Abrir carpeta: resultado si terminó, origen en cualquier otro caso
        folder_src = output_path if (state == 'done' and output_path) else file_path
        if folder_src:
            if has_items:
                menu.add_separator()
            label = ("📂  Abrir carpeta del resultado"
                     if (state == 'done' and output_path)
                     else "📂  Abrir carpeta del archivo")
            menu.add_command(label=label, command=lambda p=folder_src: self._open_folder(p))
            has_items = True

        if has_items:
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()


if __name__ == "__main__":
    root = tk.Tk()
    app = TranscriptorGUI(root)
    root.mainloop()
