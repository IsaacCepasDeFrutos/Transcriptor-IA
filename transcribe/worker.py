# transcribe/worker.py
import threading
from pathlib import Path
import whisper
from pydub import AudioSegment
from transcribe.whisper_local import transcribe_file, transcribe_with_model
import time
from transcribe.job import TranscriptionJob
from transcribe.settings import OutputFormat, TranscriptStyle
from ui.event_bus import EventBus, EventType

# Para generar DOCX y ODT
from docx import Document
from odf.opendocument import OpenDocumentText
from odf.text import P

def get_audio_duration(file_path):
    """Obtiene la duración del archivo en segundos usando pydub."""
    try:
        audio = AudioSegment.from_file(str(file_path))
        return len(audio) / 1000.0
    except Exception:
        return None


def generate_segments_by_duration(file_path, segment_duration_seconds=60):
    """
    Genera segmentos automáticos basados en la duración del archivo.
    Si el archivo dura menos de segment_duration_seconds: retorna [None] (sin segmentos)
    Si dura más: retorna lista de tuplas (start_time, end_time) en segundos
    """
    duration = get_audio_duration(file_path)
    if duration is None or duration < segment_duration_seconds:
        return [None]
    
    segments = []
    for start in range(0, int(duration), segment_duration_seconds):
        end = min(start + segment_duration_seconds, duration)
        segments.append((start, end))
    
    return segments if segments else [None]


class TranscriptionWorker(threading.Thread):
    def __init__(self, job: TranscriptionJob, event_bus: EventBus):
        super().__init__()
        self.job = job
        self.event_bus = event_bus

    def run(self):
        try:
            self.event_bus.emit(EventType.LOG, f"Comenzando transcripción: {self.job.file_path}")
            # Marcar job como iniciado
            try:
                self.job.start()
            except Exception:
                pass

            # Obtener duración del archivo (segundos)
            file_duration = get_audio_duration(self.job.file_path)

            # Pesos para progreso: carga modelo, guardado, y reparto entre segmentos
            n_segments = len(self.job.segments) or 1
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
            model = whisper.load_model(self.job.model_name, device=self.job.device)
            cumulative += model_weight

            # registrar momento en que terminó la carga del modelo (útil para estimar velocidad)
            model_loaded_time = time.time()

            # acumulador de segundos del audio ya transcritos (medidos en duración de audio, no tiempo real)
            total_transcribed_seconds = 0.0

            # helper para estimar ETA en segundos basado en segundos transcritos y tiempo transcurrido
            def estimate_eta_seconds_by_time(transcribed_seconds):
                try:
                    if not file_duration or transcribed_seconds <= 0:
                        return None
                    elapsed = max(0.001, time.time() - model_loaded_time)
                    # velocidad observada: segundos de audio procesados por segundo real
                    speed = transcribed_seconds / elapsed
                    if speed <= 0:
                        return None
                    remaining_audio = max(0.0, file_duration - transcribed_seconds)
                    remaining_sec = remaining_audio / speed
                    # añadir overhead fijo para guardado y otros pasos
                    overhead = 5.0
                    return remaining_sec + overhead
                except Exception:
                    return None

            # actualizar job status y emitir JOB_UPDATE indicando que el modelo ya está cargado
            try:
                eta_secs = None
                if file_duration:
                    # antes de comenzar a transcribir no tenemos velocidad observada
                    eta_secs = file_duration + 5.0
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

            results = []

            # estado para progreso dinámico
            total_transcribed_seconds = 0.0
            prep_completed_weight = 0.0
            post_completed_weight = 0.0

            # Transcribir cada segmento con pasos internos
            for idx, segment in enumerate(self.job.segments):
                seg_info = f"{segment[0]}-{segment[1]}s" if segment else "archivo completo"
                self.event_bus.emit(EventType.LOG, f"[{self.job.device.upper()}] Procesando segmento {idx+1}/{n_segments} ({seg_info})...")

                seg_weight = per_segment_weight
                # Preparación (extracción) si aplica
                if segment:
                    # extraer temporalmente
                    start, end = segment
                    audio = AudioSegment.from_file(str(self.job.file_path))
                    audio_segment = audio[start*1000:end*1000]
                    temp_file = Path("temp_segment.wav")
                    audio_segment.export(temp_file, format="wav")
                    file_to_transcribe = str(temp_file)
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

                t0 = time.time()
                result = transcribe_with_model(model, file_to_transcribe, None)
                t1 = time.time()

                # obtener texto y segmentos del resultado
                text = result.get("text", "") if isinstance(result, dict) else str(result)
                whisper_segments = result.get("segments", []) if isinstance(result, dict) else []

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

                # Post-proceso: aplicar estilo, agregar al resultado
                if self.job.settings.style == TranscriptStyle.TIMESTAMPED and segment:
                    text = f"[{segment[0]}s - {segment[1]}s] {text}"
                results.append(text)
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

                # limpiar archivo temporal si existió
                if segment:
                    try:
                        temp_file.unlink(missing_ok=True)
                    except Exception:
                        pass

            # Guardar archivo final — emitir progreso parcial durante el guardado
            final_text = "\n".join(results)
            # Emitir inicio de guardado (parcial)
            self.event_bus.emit(EventType.LOG, "Guardando transcripción en disco...")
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
            output_path = self.save_transcription(final_text)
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

            # Emitir progreso final y DONE
            self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))
            self.event_bus.emit(EventType.DONE, self.job)

        except Exception as e:
            self.event_bus.emit(EventType.ERROR, str(e))

    def save_transcription(self, text: str) -> Path:
        """Guarda la transcripción en el formato elegido"""
        base_path = Path(self.job.file_path).with_suffix("")
        fmt = self.job.settings.output_format

        if fmt == OutputFormat.TXT:
            out_file = base_path.with_suffix(".txt")
            out_file.write_text(text, encoding="utf-8")

        elif fmt == OutputFormat.SRT:
            out_file = base_path.with_suffix(".srt")
            srt_content = self._to_srt(text)
            out_file.write_text(srt_content, encoding="utf-8")

        elif fmt == OutputFormat.VTT:
            out_file = base_path.with_suffix(".vtt")
            vtt_content = self._to_vtt(text)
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

        self.event_bus.emit(EventType.LOG, f"Transcripción guardada en: {out_file}")
        return out_file

    def _to_srt(self, text: str) -> str:
        """Genera un archivo SRT simple, separando por párrafos"""
        lines = text.split("\n")
        srt_lines = []
        for idx, line in enumerate(lines, 1):
            # Timestamps simples ficticios: 1s por línea (para ejemplo)
            start = idx - 1
            end = idx
            srt_lines.append(f"{idx}\n00:00:{start:02d},000 --> 00:00:{end:02d},000\n{line}\n")
        return "\n".join(srt_lines)

    def _to_vtt(self, text: str) -> str:
        """Genera un archivo VTT simple, separando por párrafos"""
        lines = text.split("\n")
        vtt_lines = ["WEBVTT\n"]
        for idx, line in enumerate(lines):
            start = idx
            end = idx + 1
            vtt_lines.append(f"00:00:{start:02d}.000 --> 00:00:{end:02d}.000\n{line}\n")
        return "\n".join(vtt_lines)
