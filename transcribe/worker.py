# transcribe/worker.py
import threading
import sys
import io
from pathlib import Path
import whisper
from pydub import AudioSegment
from transcribe.whisper_local import transcribe_file, transcribe_with_model
from transcribe.media import load_audio_segment
import time
from transcribe.job import TranscriptionJob
from transcribe.settings import OutputFormat, TranscriptStyle
from ui.event_bus import EventBus, EventType
import logging

# Configurar logger
logger = logging.getLogger(__name__)

# Configurar pydub explícitamente con ffmpeg
try:
    from app_config import configure_ffmpeg
    configure_ffmpeg()
    logger.info(f"[worker] pydub ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
except Exception as e:
    logger.warning(f"[worker] No se pudo configurar pydub: {e}")

# Para generar DOCX y ODT
from docx import Document
from odf.opendocument import OpenDocumentText
from odf.text import P

def validate_audio_file(file_path):
    """Valida que el archivo sea de audio/video válido y retorna información."""
    try:
        audio = load_audio_segment(file_path)
        duration = len(audio) / 1000.0
        channels = audio.channels
        frame_rate = audio.frame_rate
        
        logger.info(f"Archivo válido: {file_path} - Duración: {duration:.2f}s, Canales: {channels}, Rate: {frame_rate}Hz")
        return {
            'valid': True,
            'duration': duration,
            'channels': channels,
            'frame_rate': frame_rate,
            'error': None
        }
    except Exception as e:
        logger.error(f"Archivo inválido {file_path}: {e}")
        return {
            'valid': False,
            'duration': None,
            'channels': None,
            'frame_rate': None,
            'error': str(e)
        }

def get_audio_duration(file_path):
    """Obtiene la duración del archivo en segundos usando pydub."""
    validation = validate_audio_file(file_path)
    return validation['duration'] if validation['valid'] else None


def generate_segments_by_duration(file_path, segment_duration_seconds=60):
    """
    Genera segmentos automáticos basados en la duración del archivo.
    Si el archivo dura menos de segment_duration_seconds: retorna [None] (sin segmentos)
    Si dura más: retorna lista de tuplas (start_time, end_time) en segundos
    """
    duration = get_audio_duration(file_path)
    if duration is None or duration < segment_duration_seconds:
        logger.info(f"[generate_segments] {Path(file_path).name}: {duration:.1f}s < {segment_duration_seconds}s → sin segmentación")
        return [None]
    
    segments = []
    for start in range(0, int(duration), segment_duration_seconds):
        end = min(start + segment_duration_seconds, duration)
        segments.append((start, end))
    
    logger.info(f"[generate_segments] {Path(file_path).name}: {duration:.1f}s → {len(segments)} segmentos de {segment_duration_seconds}s")
    return segments if segments else [None]


class TranscriptionWorker(threading.Thread):
    def __init__(self, job: TranscriptionJob, event_bus: EventBus):
        super().__init__()
        self.job = job
        self.event_bus = event_bus
        self._cancel_flag = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = corriendo, clear = pausado
        self.worker_id = id(self)  # ID único para este worker

    def cancel(self):
        """Solicita la cancelación de esta tarea."""
        logger.info(f"Cancelación solicitada para: {self.job.file_path}")
        self._cancel_flag.set()
        self._pause_event.set()  # desbloquear si estaba pausado

    def is_cancelled(self):
        """Verifica si se solicitó cancelación."""
        return self._cancel_flag.is_set()

    def pause(self):
        """Pausa el worker en el próximo punto de control entre segmentos."""
        logger.info(f"Pausa solicitada para: {self.job.file_path}")
        self._pause_event.clear()

    def resume(self):
        """Reanuda el worker si estaba pausado."""
        logger.info(f"Reanudación solicitada para: {self.job.file_path}")
        self._pause_event.set()

    def is_paused(self):
        """Retorna True si el worker está actualmente pausado."""
        return not self._pause_event.is_set()

    def pause_with_checkpoint(self, current_segment_idx: int = None, progress_pct: float = None):
        """Pausa y guarda checkpoint con metadata intra-segmento.
        
        Args:
            current_segment_idx: Índice del segmento actual siendo procesado
            progress_pct: Porcentaje de progreso dentro del segmento (0-100)
        """
        self.pause()  # Señalizar pausa
        # Guardar checkpoint con metadata de pausa
        try:
            paused_at = None
            if current_segment_idx is not None:
                paused_at = {
                    'segment_idx': current_segment_idx,
                    'progress_pct': min(100.0, max(0.0, progress_pct or 0.0))
                }
            _ckpt_settings = {}
            if hasattr(self.job, 'settings'):
                _ckpt_settings = {
                    'output_format': self.job.settings.output_format.name,
                    'style': self.job.settings.style.name,
                    'language': self.job.settings.language,
                    'temperature': self.job.settings.temperature,
                    'beam_size': self.job.settings.beam_size,
                }
            self.job.save_checkpoint(_ckpt_settings, paused_at=paused_at)
            logger.info(f"[Worker #{self.worker_id}] Checkpoint guardado con pausa en seg {current_segment_idx}: {paused_at}")
        except Exception as e:
            logger.warning(f"[Worker #{self.worker_id}] No se pudo guardar checkpoint en pausa: {e}")

    def _check_pause(self):
        """Bloquea mientras está pausado. Retorna False si se canceló durante la pausa."""
        while not self._pause_event.wait(timeout=0.3):
            if self.is_cancelled():
                return False
        return not self.is_cancelled()

    def run(self):
        job_start_time = time.time()
        logger.info(f"[Worker #{self.worker_id}] ─── INICIO ───────────────────────────────────")
        logger.info(f"[Worker #{self.worker_id}] Archivo  : {self.job.file_path}")
        logger.info(f"[Worker #{self.worker_id}] Modelo   : {self.job.model_name} | Device: {self.job.device}")
        logger.info(f"[Worker #{self.worker_id}] Job ID   : {self.job.job_id}")
        try:
            # Verificar cancelación antes de comenzar
            if self.is_cancelled():
                logger.info(f"[Worker #{self.worker_id}] Tarea cancelada antes de iniciar")
                self.event_bus.emit(EventType.LOG, f"Tarea cancelada antes de iniciar: {self.job.file_path.name}")
                self.job.update_status("Cancelado", 0.0, 0)
                self.event_bus.emit(EventType.ERROR, "Tarea cancelada por el usuario")
                return
                
            # Validar archivo antes de procesar
            logger.info(f"[Worker #{self.worker_id}] Validando archivo...")
            validation = validate_audio_file(self.job.file_path)
            if not validation['valid']:
                error_msg = f"Archivo inválido: {validation['error']}"
                logger.error(f"[Worker #{self.worker_id}] {error_msg}")
                self.event_bus.emit(EventType.LOG, f"❌ {error_msg}")
                self.event_bus.emit(EventType.ERROR, error_msg)
                self.job.update_status("Error", 0.0, 0)
                return

            file_duration = validation['duration']
            channels = validation['channels']
            frame_rate = validation['frame_rate']
            logger.info(f"[Worker #{self.worker_id}] Archivo válido: {file_duration:.2f}s, {channels}ch, {frame_rate}Hz")
            self.event_bus.emit(EventType.LOG, f"📋 Archivo: {self.job.file_path.name} ({file_duration:.1f}s, {channels}ch, {frame_rate}Hz)")
            
            self.event_bus.emit(EventType.LOG, f"🎬 Comenzando transcripción: {self.job.file_path.name}")
            logger.info(f"[Worker #{self.worker_id}] Comenzando transcripción: {self.job.file_path}")
            # Marcar job como iniciado
            try:
                self.job.start()
            except Exception:
                pass

            # Pesos para progreso: carga modelo, guardado, y reparto entre segmentos
            n_segments = len(self.job.segments) or 1
            seg_list = [f"{s[0]}-{s[1]}s" if s else "completo" for s in self.job.segments]
            logger.info(f"[Worker #{self.worker_id}] Segmentos ({n_segments}): {seg_list}")
            self.event_bus.emit(EventType.LOG, f"🔢 {n_segments} segmento(s) a procesar: {', '.join(seg_list)}")
            model_weight = 0.05
            save_weight = 0.05
            remaining = 1.0 - model_weight - save_weight
            per_segment_weight = remaining / n_segments
            # Dentro de cada segmento: prep 10%, transcribe 80%, post 10%
            prep_frac = 0.10
            transcribe_frac = 0.80
            post_frac = 0.10

            cumulative = 0.0

            # Cargar modelo una sola vez
            self.event_bus.emit(EventType.LOG, f"Cargando modelo '{self.job.model_name}' en {self.job.device}...")
            _model_load_t0 = time.time()
            logger.info(f"[Worker #{self.worker_id}] Cargando modelo '{self.job.model_name}' en {self.job.device} (puede descargar si es la primera vez)...")
            # En el .exe de PyInstaller sys.stdout/stderr son None; tqdm los necesita para
            # mostrar la barra de descarga del modelo. Si son None, los sustituimos por
            # un buffer descartable durante la carga para evitar el AttributeError.
            _stdout_patched = sys.stdout is None
            _stderr_patched = sys.stderr is None
            if _stdout_patched:
                sys.stdout = io.StringIO()
            if _stderr_patched:
                sys.stderr = io.StringIO()
            try:
                model = whisper.load_model(self.job.model_name, device=self.job.device)
            finally:
                if _stdout_patched:
                    sys.stdout = None
                if _stderr_patched:
                    sys.stderr = None
            _model_load_elapsed = time.time() - _model_load_t0
            logger.info(f"[Worker #{self.worker_id}] Modelo '{self.job.model_name}' cargado en {_model_load_elapsed:.1f}s")
            self.event_bus.emit(EventType.LOG, f"✅ Modelo '{self.job.model_name}' listo ({_model_load_elapsed:.1f}s)")
            cumulative += model_weight

            # registrar momento en que terminó la carga del modelo (útil para estimar velocidad)
            model_loaded_time = time.time()

            # acumulador de segundos del audio ya transcritos (medidos en duración de audio, no tiempo real)
            total_transcribed_seconds = 0.0

            # helper para estimar ETA en segundos basado en segundos transcritos y tiempo transcurrido
            def estimate_eta_seconds_by_time(transcribed_seconds):
                try:
                    if not file_duration:
                        return None
                    # Si no se ha transcrito nada, estimar como 1.2x la duración total + overhead
                    if transcribed_seconds <= 0:
                        return file_duration * 1.2 + 8.0
                    elapsed = max(0.001, time.time() - model_loaded_time)
                    speed = transcribed_seconds / elapsed
                    if speed <= 0:
                        return file_duration * 1.2 + 8.0
                    remaining_audio = max(0.0, file_duration - transcribed_seconds)
                    remaining_sec = remaining_audio / speed
                    overhead = 8.0
                    return remaining_sec + overhead
                except Exception:
                    return file_duration * 1.2 + 8.0

            # actualizar job status y emitir JOB_UPDATE indicando que el modelo ya está cargado
            try:
                eta_secs = estimate_eta_seconds_by_time(0)
                self.job.update_status("Modelo cargado", cumulative, eta_secs)
                self.event_bus.emit(EventType.JOB_UPDATE, {
                    'job_id': self.job.job_id,
                    'file_path': str(self.job.file_path),
                    'file_name': self.job.file_path.name,
                    'file_duration': file_duration,
                    'progress': cumulative,
                    'status': self.job.status_message,
                    'eta': eta_secs
                })
            except Exception:
                pass
            self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))

            # Inicializar resultados y estado desde checkpoint (o desde cero)
            start_idx = self.job.start_segment_idx
            results = list(self.job.results)          # pre-poblado desde checkpoint o ["",...]
            all_whisper_segments = list(self.job.all_whisper_segments)  # acumulado, o []

            # estado para progreso dinámico
            total_transcribed_seconds = 0.0
            prep_completed_weight = 0.0
            post_completed_weight = 0.0

            # Ajustar contadores si se está reanudando desde un checkpoint
            if start_idx > 0:
                for _i in range(start_idx):
                    _seg = self.job.segments[_i]
                    total_transcribed_seconds += max(0.0, float(_seg[1] - _seg[0])) if _seg else (file_duration or 0.0)
                _done_weight = start_idx * per_segment_weight
                cumulative += _done_weight
                prep_completed_weight = start_idx * per_segment_weight * prep_frac
                post_completed_weight = start_idx * per_segment_weight * post_frac
                self.event_bus.emit(EventType.LOG, f"↩ Retomando desde segmento {start_idx + 1}/{n_segments}")
                logger.info(f"[Worker #{self.worker_id}] Reanudando: start_idx={start_idx}, cumulative={cumulative:.3f}")

            # Transcribir cada segmento con pasos internos
            for idx, segment in enumerate(self.job.segments):
                # Saltar segmentos ya completados (reanudación desde checkpoint)
                if idx < start_idx:
                    continue

                # Verificar cancelación antes de cada segmento
                if self.is_cancelled():
                    self.event_bus.emit(EventType.LOG, f"Tarea cancelada durante procesamiento: {self.job.file_path}")
                    self.job.update_status("Cancelado", cumulative, 0)
                    self.event_bus.emit(EventType.ERROR, "Tarea cancelada por el usuario")
                    return

                # Esperar si hay una pausa activa (bloquea hasta resume o cancel)
                if not self._check_pause():
                    self.event_bus.emit(EventType.LOG, f"Tarea cancelada durante pausa: {self.job.file_path.name}")
                    self.job.update_status("Cancelado", cumulative, 0)
                    self.event_bus.emit(EventType.ERROR, "Tarea cancelada por el usuario")
                    return

                seg_info = f"{segment[0]}-{segment[1]}s" if segment else "archivo completo"
                logger.info(f"[Worker #{self.worker_id}] ── Segmento {idx+1}/{n_segments}: {seg_info}")
                self.event_bus.emit(EventType.LOG, f"[{self.job.device.upper()}] Procesando segmento {idx+1}/{n_segments} ({seg_info})...")
                _seg_t0 = time.time()

                seg_weight = per_segment_weight
                # Preparación (extracción) si aplica
                if segment:
                    try:
                        from app_config import get_temp_dir
                        # extraer temporalmente
                        start, end = segment
                        logger.info(f"[Worker] Extrayendo segmento {start}-{end}s de {self.job.file_path}")
                        
                        audio = load_audio_segment(self.job.file_path)
                        logger.info(f"[Worker] Audio cargado: {len(audio)/1000}s")
                        
                        audio_segment = audio[start*1000:end*1000]
                        logger.info(f"[Worker] Segmento extraido: {len(audio_segment)/1000}s")
                        
                        # Asegurar que el directorio temporal existe
                        temp_dir = get_temp_dir()
                        logger.info(f"[Worker] Temp dir: {temp_dir} (tipo: {type(temp_dir)})")
                        
                        temp_file = temp_dir / "temp_segment.wav"
                        logger.info(f"[Worker] Temp file: {temp_file} (tipo: {type(temp_file)})")
                        
                        temp_file.parent.mkdir(parents=True, exist_ok=True)
                        logger.info(f"[Worker] Directorio verificado: {temp_file.parent.exists()}")
                        
                        # Exportar con path como string y validaciones robustas
                        temp_file_str = str(temp_file)
                        logger.info(f"[Worker] Exportando a: {temp_file_str} (tipo: {type(temp_file_str)})")
                        logger.info(f"[Worker] audio_segment: len={len(audio_segment)}ms, type={type(audio_segment)}")
                        logger.info(f"[Worker] pydub ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
                        
                        # Validar que audio_segment es válido
                        if not audio_segment or len(audio_segment) == 0:
                            raise ValueError("El segmento de audio está vacío")
                        
                        # Exportar con parámetros explícitos y manejo de errores
                        try:
                            audio_segment.export(
                                temp_file_str,
                                format="wav",
                                codec="pcm_s16le",
                                parameters=["-ar", "16000", "-ac", "1"]
                            )
                            logger.info(f"[Worker] Export completado exitosamente")
                        except Exception as export_error:
                            logger.error(f"[Worker] Error en export: {type(export_error).__name__}: {export_error}", exc_info=True)
                            # Intentar export simple como fallback
                            logger.info(f"[Worker] Intentando export fallback con file handle...")
                            with open(temp_file_str, 'wb') as f:
                                audio_segment.export(f, format="wav")
                            logger.info(f"[Worker] Export fallback exitoso")
                        
                        logger.info(f"[Worker] Archivo creado: {Path(temp_file_str).exists()}")
                        
                        file_to_transcribe = temp_file_str
                        
                    except Exception as e:
                        logger.error(f"[Worker] Error en extraccion de segmento: {type(e).__name__}: {str(e)}", exc_info=True)
                        raise
                    cumulative += seg_weight * prep_frac
                    prep_completed_weight += seg_weight * prep_frac
                    # Emitir JOB_UPDATE prep (usar ETA basado en transcribed seconds si disponible)
                    try:
                        eta_secs = estimate_eta_seconds_by_time(total_transcribed_seconds)
                        # calcular progreso dinámico aproximado
                        transcription_total_weight = remaining * transcribe_frac
                        transcription_progress_weight = 0.0
                        if file_duration and file_duration > 0:
                            transcription_progress_weight = transcription_total_weight * (total_transcribed_seconds / file_duration)
                        progress_value = min(1.0, model_weight + prep_completed_weight + transcription_progress_weight + post_completed_weight)
                        self.job.update_status(f"Preparando segmento {idx+1}/{n_segments}", progress_value, eta_secs)
                        self.event_bus.emit(EventType.JOB_UPDATE, {
                            'job_id': self.job.job_id,
                            'file_path': str(self.job.file_path),
                            'file_name': self.job.file_path.name,
                            'file_duration': file_duration,
                            'progress': progress_value,
                            'status': self.job.status_message,
                            'eta': eta_secs
                        })
                    except Exception:
                        pass
                    self.event_bus.emit(EventType.PROGRESS, min(progress_value, 1.0))
                else:
                    file_to_transcribe = str(self.job.file_path)

                # Transcribir
                # Transcribe the prepared file (if we created a temp file, pass no segment)
                # calcular duración del segmento en segundos
                segment_duration = None
                if segment:
                    try:
                        segment_duration = max(0.0, float(segment[1] - segment[0]))
                    except Exception:
                        segment_duration = None
                else:
                    segment_duration = file_duration

                language = getattr(self.job.settings, 'language', None)
                temperature = getattr(self.job.settings, 'temperature', 0.0)
                beam_size = getattr(self.job.settings, 'beam_size', 5)
                logger.info(f"[Worker #{self.worker_id}] Transcribiendo con: lang={language or 'auto'}, temp={temperature}, beam={beam_size}")
                self.event_bus.emit(EventType.LOG, f"🎙️  Transcribiendo segmento {idx+1}/{n_segments} (lang={language or 'auto'}, temp={temperature}, beam={beam_size})...")
                t0 = time.time()
                
                result = transcribe_with_model(
                    model, 
                    file_to_transcribe, 
                    None,
                    language=language,
                    temperature=temperature,
                    beam_size=beam_size
                )
                t1 = time.time()
                _transcribe_elapsed = t1 - t0

                # obtener texto y segmentos del resultado
                text = result.get("text", "") if isinstance(result, dict) else str(result)
                whisper_segments = result.get("segments", []) if isinstance(result, dict) else []
                _word_count = len(text.split()) if text else 0
                _char_count = len(text) if text else 0
                logger.info(f"[Worker #{self.worker_id}] Segmento {idx+1} transcrito en {_transcribe_elapsed:.1f}s → {_char_count} chars, {_word_count} palabras, {len(whisper_segments)} subsegmentos Whisper")
                self.event_bus.emit(EventType.LOG, f"✏️  Segmento {idx+1}/{n_segments}: {_word_count} palabras en {_transcribe_elapsed:.1f}s")
                
                # Guardar segmentos de Whisper para timestamps reales
                if whisper_segments:
                    # Ajustar timestamps si estamos procesando un segmento específico
                    segment_offset = segment[0] if segment else 0
                    for ws in whisper_segments:
                        adjusted_segment = {
                            'start': ws.get('start', 0.0) + segment_offset,
                            'end': ws.get('end', 0.0) + segment_offset,
                            'text': ws.get('text', '')
                        }
                        all_whisper_segments.append(adjusted_segment)

                # Si Whisper devolvió segmentos, emitir actualizaciones por cada segmento
                if whisper_segments:
                    try:
                        for seg in whisper_segments:
                            seg_start = float(seg.get('start', 0.0))
                            seg_end = float(seg.get('end', 0.0))
                            seg_dur = max(0.0, seg_end - seg_start)
                            total_transcribed_seconds += seg_dur

                            # recalcular progreso y ETA
                            transcription_total_weight = remaining * transcribe_frac
                            transcription_progress_weight = 0.0
                            if file_duration and file_duration > 0:
                                transcription_progress_weight = transcription_total_weight * min(1.0, total_transcribed_seconds / file_duration)
                            progress_value = min(1.0, model_weight + prep_completed_weight + transcription_progress_weight + post_completed_weight)
                            eta_secs = estimate_eta_seconds_by_time(total_transcribed_seconds)

                            self.job.update_status(f"Transcribiendo segmento {idx+1}/{n_segments}", progress_value, eta_secs)
                            self.event_bus.emit(EventType.JOB_UPDATE, {
                                'job_id': self.job.job_id,
                                'file_path': str(self.job.file_path),
                                'file_name': self.job.file_path.name,
                                'file_duration': file_duration,
                                'progress': progress_value,
                                'status': self.job.status_message,
                                'eta': eta_secs
                            })
                            # pequeña pausa para que la UI pueda refrescar (no para el modelo)
                            time.sleep(0.02)
                    except Exception:
                        pass
                    # emitir progreso agregado al EventType.PROGRESS también
                    try:
                        self.event_bus.emit(EventType.PROGRESS, min(progress_value, 1.0))
                    except Exception:
                        pass
                else:
                    # Si no hay segmentos, usar la duración estimada del bloque transcrito
                    if segment_duration and segment_duration > 0:
                        total_transcribed_seconds += segment_duration
                    try:
                        transcription_total_weight = remaining * transcribe_frac
                        transcription_progress_weight = 0.0
                        if file_duration and file_duration > 0:
                            transcription_progress_weight = transcription_total_weight * min(1.0, total_transcribed_seconds / file_duration)
                        progress_value = min(1.0, model_weight + prep_completed_weight + transcription_progress_weight + post_completed_weight)
                        eta_secs = estimate_eta_seconds_by_time(total_transcribed_seconds)
                        self.job.update_status(f"Transcribiendo segmento {idx+1}/{n_segments}", progress_value, eta_secs)
                        self.event_bus.emit(EventType.JOB_UPDATE, {
                            'job_id': self.job.job_id,
                            'file_path': str(self.job.file_path),
                            'file_name': self.job.file_path.name,
                            'file_duration': file_duration,
                            'progress': progress_value,
                            'status': self.job.status_message,
                            'eta': eta_secs
                        })
                    except Exception:
                        pass
                    self.event_bus.emit(EventType.PROGRESS, min(progress_value, 1.0))

                # Verificar cancelación después de transcribir este segmento
                if self.is_cancelled():
                    self.event_bus.emit(EventType.LOG, f"Tarea cancelada durante segmento {idx+1}: {self.job.file_path}")
                    self.job.update_status("Cancelado", cumulative, 0)
                    return  # Salir sin continuar
                
                # Post-proceso: aplicar estilo, agregar al resultado
                if self.job.settings.style == TranscriptStyle.TIMESTAMPED and segment:
                    text = f"[{segment[0]}s - {segment[1]}s] {text}"
                results[idx] = text
                # Guardar resultado parcial en el job
                try:
                    self.job.set_result(idx, text)
                    # actualizar progreso en el job (por compatibilidad)
                    self.job.set_progress(idx + 1)
                except Exception:
                    pass

                cumulative += seg_weight * post_frac
                post_completed_weight += seg_weight * post_frac
                try:
                    # recalcular progreso dinámico tras post-proceso
                    transcription_total_weight = remaining * transcribe_frac
                    transcription_progress_weight = 0.0
                    if file_duration and file_duration > 0:
                        transcription_progress_weight = transcription_total_weight * min(1.0, total_transcribed_seconds / file_duration)
                    progress_value = min(1.0, model_weight + prep_completed_weight + transcription_progress_weight + post_completed_weight)
                    eta_secs = estimate_eta_seconds_by_time(total_transcribed_seconds)
                    self.job.update_status(f"Procesando resultado segmento {idx+1}/{n_segments}", progress_value, eta_secs)
                    self.event_bus.emit(EventType.JOB_UPDATE, {
                        'job_id': self.job.job_id,
                        'file_path': str(self.job.file_path),
                        'file_name': self.job.file_path.name,
                        'file_duration': file_duration,
                        'progress': progress_value,
                        'status': self.job.status_message,
                        'eta': eta_secs
                    })
                except Exception:
                    pass
                self.event_bus.emit(EventType.PROGRESS, min(progress_value, 1.0))

                _seg_elapsed = time.time() - _seg_t0
                logger.info(f"[Worker #{self.worker_id}] Segmento {idx+1} completado en {_seg_elapsed:.1f}s totales")
                # limpiar archivo temporal si existió
                if segment:
                    try:
                        temp_file.unlink(missing_ok=True)
                        logger.info(f"[Worker #{self.worker_id}] Temporal eliminado: {temp_file}")
                    except Exception:
                        pass

                # ── CHECKPOINT ─────────────────────────────────────────────────────
                # Guardar progreso a disco tras cada segmento: si el programa se cierra
                # o el PC se apaga, al día siguiente la transcripción se reanudará aquí.
                try:
                    self.job.start_segment_idx = idx + 1
                    self.job.all_whisper_segments = all_whisper_segments
                    _ckpt_settings = {}
                    if hasattr(self.job, 'settings'):
                        _ckpt_settings = {
                            'output_format': self.job.settings.output_format.name,
                            'style': self.job.settings.style.name,
                            'language': self.job.settings.language,
                            'temperature': self.job.settings.temperature,
                            'beam_size': self.job.settings.beam_size,
                        }
                    self.job.save_checkpoint(_ckpt_settings)
                    logger.info(f"[Worker #{self.worker_id}] Checkpoint guardado: {idx + 1}/{n_segments} seg.")
                except Exception as _ckpt_err:
                    logger.warning(f"[Worker #{self.worker_id}] No se pudo guardar checkpoint: {_ckpt_err}")
                # ───────────────────────────────────────────────────────────────────
            
            # Verificar cancelación después de procesar todos los segmentos
            if self.is_cancelled():
                self.event_bus.emit(EventType.LOG, f"Tarea cancelada después de transcripción: {self.job.file_path}")
                self.job.update_status("Cancelado", cumulative, 0)
                return  # Salir sin guardar ni emitir DONE

            # Guardar archivo final — emitir progreso parcial durante el guardado
            final_text = "\n".join(results)
            _final_words = len(final_text.split()) if final_text else 0
            _final_chars = len(final_text) if final_text else 0
            fmt_name = self.job.settings.output_format.name if hasattr(self.job, 'settings') else 'TXT'
            logger.info(f"[Worker #{self.worker_id}] Texto final: {_final_chars} chars, {_final_words} palabras → guardando como {fmt_name}")
            self.event_bus.emit(EventType.LOG, f"💾 Guardando transcripción ({fmt_name}) — {_final_words} palabras en total...")
            try:
                eta = None
                if cumulative > 0 and self.job.start_time:
                    elapsed = time.time() - self.job.start_time
                    eta = elapsed * (1 - cumulative) / cumulative
                self.job.update_status("Guardando archivo", cumulative, eta)
                self.event_bus.emit(EventType.JOB_UPDATE, {
                    'job_id': self.job.job_id,
                    'file_path': str(self.job.file_path),
                    'file_name': self.job.file_path.name,
                    'file_duration': file_duration,
                    'progress': cumulative + save_weight * 0.3,
                    'status': self.job.status_message,
                    'eta': eta
                })
            except Exception:
                pass

            self.event_bus.emit(EventType.PROGRESS, min(cumulative + save_weight * 0.3, 1.0))
            # Pasar los segmentos de Whisper al método de guardado
            output_path = self.save_transcription(final_text, all_whisper_segments)
            cumulative += save_weight
            # Guardar ruta real en el job
            try:
                self.job.output_path = output_path
                self.job.finish()
                # job final update
                self.job.update_status("Completado", 1.0, 0)
                self.event_bus.emit(EventType.JOB_UPDATE, {
                    'job_id': self.job.job_id,
                    'file_path': str(self.job.file_path),
                    'file_name': self.job.file_path.name,
                    'file_duration': file_duration,
                    'progress': 1.0,
                    'status': self.job.status_message,
                    'eta': 0
                })
            except Exception:
                pass

            _total_elapsed = time.time() - job_start_time
            logger.info(f"[Worker #{self.worker_id}] ─── DONE ────────────────────────────────────")
            logger.info(f"[Worker #{self.worker_id}] Tiempo total: {_total_elapsed:.1f}s | Salida: {output_path}")
            self.event_bus.emit(EventType.LOG, f"✅ Completado en {_total_elapsed:.1f}s → {output_path.name}")
            # Eliminar checkpoint al completar exitosamente
            try:
                self.job.delete_checkpoint()
                logger.info(f"[Worker #{self.worker_id}] Checkpoint eliminado tras completar")
            except Exception:
                pass
            # Emitir progreso final y DONE
            self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))
            self.event_bus.emit(EventType.DONE, self.job)

        except FileNotFoundError as e:
            error_msg = f"Archivo no encontrado: {self.job.file_path}"
            logger.error(f"[Worker #{self.worker_id}] {error_msg}", exc_info=True)
            self.event_bus.emit(EventType.LOG, f"❌ {error_msg}")
            self.event_bus.emit(EventType.ERROR, error_msg)
            self.job.update_status("Error: Archivo no encontrado", 0.0, 0)
        except PermissionError as e:
            error_msg = f"Sin permisos para acceder al archivo: {self.job.file_path}"
            logger.error(f"[Worker #{self.worker_id}] {error_msg}", exc_info=True)
            self.event_bus.emit(EventType.LOG, f"❌ {error_msg}")
            self.event_bus.emit(EventType.ERROR, error_msg)
            self.job.update_status("Error: Sin permisos", 0.0, 0)
        except ValueError as e:
            error_msg = f"Error de validación: {str(e)}"
            logger.error(f"[Worker #{self.worker_id}] {error_msg}", exc_info=True)
            self.event_bus.emit(EventType.LOG, f"❌ {error_msg}")
            self.event_bus.emit(EventType.ERROR, error_msg)
            self.job.update_status(f"Error: {str(e)}", 0.0, 0)
        except Exception as e:
            error_msg = f"Error inesperado: {type(e).__name__}: {str(e)}"
            logger.error(f"[Worker #{self.worker_id}] {error_msg}", exc_info=True)
            self.event_bus.emit(EventType.LOG, f"❌ Error inesperado: {type(e).__name__}: {str(e)}")
            self.event_bus.emit(EventType.ERROR, error_msg)
            self.job.update_status(f"Error: {type(e).__name__}", 0.0, 0)

    def save_transcription(self, text: str, whisper_segments: list = None) -> Path:
        """Guarda la transcripción en el formato elegido"""
        base_path = Path(self.job.file_path).with_suffix("")
        fmt = self.job.settings.output_format
        logger.info(f"[Worker #{self.worker_id}] save_transcription: formato={fmt.name}, {len(text)} chars, {len(whisper_segments or [])} segmentos Whisper")

        if fmt == OutputFormat.TXT:
            out_file = base_path.with_suffix(".txt")
            out_file.write_text(text, encoding="utf-8")

        elif fmt == OutputFormat.SRT:
            out_file = base_path.with_suffix(".srt")
            srt_content = self._to_srt(text, whisper_segments)
            out_file.write_text(srt_content, encoding="utf-8")

        elif fmt == OutputFormat.VTT:
            out_file = base_path.with_suffix(".vtt")
            vtt_content = self._to_vtt(text, whisper_segments)
            out_file.write_text(vtt_content, encoding="utf-8")

        elif fmt == OutputFormat.DOCX:
            out_file = base_path.with_suffix(".docx")
            doc = Document()
            doc.add_paragraph(text)
            doc.save(out_file)

        elif fmt == OutputFormat.ODT:
            out_file = base_path.with_suffix(".odt")
            doc = OpenDocumentText()
            p = P(text=text)
            doc.text.addElement(p)
            doc.save(out_file)

        else:
            # Por defecto, TXT
            out_file = base_path.with_suffix(".txt")
            out_file.write_text(text, encoding="utf-8")

        logger.info(f"[Worker #{self.worker_id}] Archivo guardado: {out_file}")
        self.event_bus.emit(EventType.LOG, f"📄 Transcripción guardada: {out_file}")
        return out_file
    
    def _format_timestamp_srt(self, seconds: float) -> str:
        """Convierte segundos a formato SRT: HH:MM:SS,mmm"""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"
    
    def _format_timestamp_vtt(self, seconds: float) -> str:
        """Convierte segundos a formato VTT: HH:MM:SS.mmm"""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds % 1) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"

    def _to_srt(self, text: str, whisper_segments: list = None) -> str:
        """Genera un archivo SRT con timestamps reales de Whisper"""
        if whisper_segments and len(whisper_segments) > 0:
            # Usar timestamps reales de Whisper
            srt_lines = []
            for idx, segment in enumerate(whisper_segments, 1):
                start_time = self._format_timestamp_srt(segment['start'])
                end_time = self._format_timestamp_srt(segment['end'])
                text_line = segment['text'].strip()
                srt_lines.append(f"{idx}\n{start_time} --> {end_time}\n{text_line}\n")
            return "\n".join(srt_lines)
        else:
            # Fallback a timestamps ficticios si no hay segmentos
            lines = text.split("\n")
            srt_lines = []
            for idx, line in enumerate(lines, 1):
                start = idx - 1
                end = idx
                srt_lines.append(f"{idx}\n00:00:{start:02d},000 --> 00:00:{end:02d},000\n{line}\n")
            return "\n".join(srt_lines)

    def _to_vtt(self, text: str, whisper_segments: list = None) -> str:
        """Genera un archivo VTT con timestamps reales de Whisper"""
        if whisper_segments and len(whisper_segments) > 0:
            # Usar timestamps reales de Whisper
            vtt_lines = ["WEBVTT\n"]
            for segment in whisper_segments:
                start_time = self._format_timestamp_vtt(segment['start'])
                end_time = self._format_timestamp_vtt(segment['end'])
                text_line = segment['text'].strip()
                vtt_lines.append(f"{start_time} --> {end_time}\n{text_line}\n")
            return "\n".join(vtt_lines)
        else:
            # Fallback a timestamps ficticios si no hay segmentos
            lines = text.split("\n")
            vtt_lines = ["WEBVTT\n"]
            for idx, line in enumerate(lines):
                start = idx
                end = idx + 1
                vtt_lines.append(f"00:00:{start:02d}.000 --> 00:00:{end:02d}.000\n{line}\n")
            return "\n".join(vtt_lines)
