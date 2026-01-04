# transcribe/worker.py
import threading
from pathlib import Path
from transcribe.whisper_local import transcribe_file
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
            results = []

            # Transcribir cada segmento
            for idx, segment in enumerate(self.job.segments):
                seg_info = f"{segment[0]}-{segment[1]}s" if segment else "archivo completo"
                self.event_bus.emit(EventType.LOG, f"[{self.job.device.upper()}] Procesando segmento {idx+1}/{len(self.job.segments)} ({seg_info})...")
                text = transcribe_file(self.job.model_name, self.job.device, self.job.file_path, segment)
                
                if self.job.settings.style == TranscriptStyle.TIMESTAMPED and segment:
                    text = f"[{segment[0]}s - {segment[1]}s] {text}"
                
                results.append(text)
                progress = (idx + 1) / len(self.job.segments)
                self.event_bus.emit(EventType.PROGRESS, progress)

            final_text = "\n".join(results)
            output_path = self.save_transcription(final_text)
            self.job.output_path = output_path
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
