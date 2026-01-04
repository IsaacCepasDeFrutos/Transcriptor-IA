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
            # actualizar job status y emitir JOB_UPDATE
            try:
                elapsed = 0.0
                if self.job.start_time:
                    elapsed = time.time() - self.job.start_time
                # estimación inicial indeterminada hasta avance real
                eta = None
                self.job.update_status("Cargando modelo", cumulative, eta)
                self.event_bus.emit(EventType.JOB_UPDATE, {
                    'job_id': self.job.job_id,
                    'file_path': str(self.job.file_path),
                    'file_name': self.job.file_path.name,
                    'progress': cumulative,
                    'status': self.job.status_message,
                    'eta': eta
                })
            except Exception:
                pass
            self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))

            results = []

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
                    # Emitir JOB_UPDATE prep
                    try:
                        # Estimar ETA a partir del progreso si es posible
                        eta = None
                        if cumulative > 0 and self.job.start_time:
                            elapsed = time.time() - self.job.start_time
                            eta = elapsed * (1 - cumulative) / cumulative
                        self.job.update_status(f"Preparando segmento {idx+1}/{n_segments}", cumulative, eta)
                        self.event_bus.emit(EventType.JOB_UPDATE, {
                            'job_id': self.job.job_id,
                            'file_path': str(self.job.file_path),
                            'file_name': self.job.file_path.name,
                            'progress': cumulative,
                            'status': self.job.status_message,
                            'eta': eta
                        })
                    except Exception:
                        pass
                    self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))
                else:
                    file_to_transcribe = str(self.job.file_path)

                # Transcribir
                # Transcribe the prepared file (if we created a temp file, pass no segment)
                text = transcribe_with_model(model, file_to_transcribe, None)

                cumulative += seg_weight * transcribe_frac
                # Emitir JOB_UPDATE durante transcripción
                try:
                    eta = None
                    if cumulative > 0 and self.job.start_time:
                        elapsed = time.time() - self.job.start_time
                        eta = elapsed * (1 - cumulative) / cumulative
                    self.job.update_status(f"Transcribiendo segmento {idx+1}/{n_segments}", cumulative, eta)
                    self.event_bus.emit(EventType.JOB_UPDATE, {
                        'job_id': self.job.job_id,
                        'file_path': str(self.job.file_path),
                        'file_name': self.job.file_path.name,
                        'progress': cumulative,
                        'status': self.job.status_message,
                        'eta': eta
                    })
                except Exception:
                    pass
                self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))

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
                try:
                    eta = None
                    if cumulative > 0 and self.job.start_time:
                        elapsed = time.time() - self.job.start_time
                        eta = elapsed * (1 - cumulative) / cumulative
                    self.job.update_status(f"Procesando resultado segmento {idx+1}/{n_segments}", cumulative, eta)
                    self.event_bus.emit(EventType.JOB_UPDATE, {
                        'job_id': self.job.job_id,
                        'file_path': str(self.job.file_path),
                        'file_name': self.job.file_path.name,
                        'progress': cumulative,
                        'status': self.job.status_message,
                        'eta': eta
                    })
                except Exception:
                    pass
                self.event_bus.emit(EventType.PROGRESS, min(cumulative, 1.0))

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
