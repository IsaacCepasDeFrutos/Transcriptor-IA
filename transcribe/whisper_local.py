# transcribe/whisper_local.py
import whisper
from pathlib import Path
from pydub import AudioSegment
from transcribe.media import load_audio_segment
from typing import Optional
import logging
import time
import os

# Configurar logging
logger = logging.getLogger(__name__)

# Configurar pydub explícitamente con ffmpeg desde app_config
try:
    from app_config import configure_ffmpeg
    configure_ffmpeg()
    logger.info(f"[whisper_local] pydub ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
except Exception as e:
    logger.warning(f"[whisper_local] No se pudo configurar pydub explícitamente: {e}")

# Nivel de log más específico para diferentes tipos de eventos
LOG_LEVELS = {
    'MODEL_LOADING': logging.DEBUG,
    'TRANSCRIPTION': logging.INFO,
    'SEGMENT_PROCESSING': logging.DEBUG,
    'TEMPORARY_FILE': logging.DEBUG,
    'ERROR_HANDLING': logging.WARNING,
    'SYSTEM_CHECK': logging.INFO
}


def transcribe_file(model_name: str, device: str, file_path: str, segment: tuple = None, 
                    language: str = None, temperature: float = 0.0, beam_size: int = 5) -> str:
    """
    Transcribe un archivo de audio/video usando Whisper.
    
    Parámetros:
    - model_name: modelo Whisper ("tiny", "base", "small", "medium", "large")
    - device: "cpu" o "cuda"
    - file_path: ruta del archivo (str o Path)
    - segment: tuple (start_sec, end_sec) para transcribir solo un segmento
    - language: código ISO del idioma (e.g., 'es', 'en') o None para auto-detección
    - temperature: control de creatividad (0.0-1.0)
    - beam_size: tamaño del beam search para precisión
    
    Retorna:
    - Texto transcrito (str)
    """
    
    try:
        # Asegurarse de que file_path sea str
        file_path = str(file_path)
        logger.info(f"[transcribe_file] Iniciando transcripcion de: {file_path}")
        logger.info(f"[transcribe_file] Modelo: {model_name}, Device: {device}, Segment: {segment}")
        
        # Inicializar temp_file como None
        temp_file = None

        # Cargar modelo
        print(f"Cargando modelo '{model_name}' en {device}...")
        logger.info(f"[transcribe_file] Cargando modelo Whisper...")
        model = whisper.load_model(model_name, device=device)
        logger.info(f"[transcribe_file] Modelo cargado exitosamente")
        
        # Si se quiere un segmento, extraerlo temporalmente
        if segment:
            logger.info(f"[transcribe_file] Procesando segmento de audio...")
            from app_config import get_temp_dir
            start, end = segment
            print(f"Extrayendo segmento {start}s - {end}s...")
            logger.info(f"[transcribe_file] Cargando archivo de audio: {file_path}")
            audio = load_audio_segment(file_path)
            logger.info(f"[transcribe_file] Audio cargado, duracion: {len(audio)/1000}s")
            
            audio_segment = audio[start*1000:end*1000]  # convertir a milisegundos
            logger.info(f"[transcribe_file] Segmento extraido: {len(audio_segment)/1000}s")
            
            # Asegurar que el directorio temporal existe
            temp_dir = get_temp_dir()
            logger.info(f"[transcribe_file] Directorio temporal: {temp_dir}")
            logger.info(f"[transcribe_file] Tipo de temp_dir: {type(temp_dir)}")
            
            temp_file = temp_dir / "temp_segment.wav"
            logger.info(f"[transcribe_file] Archivo temporal: {temp_file}")
            logger.info(f"[transcribe_file] Tipo de temp_file: {type(temp_file)}")
            
            print(f"Exportando segmento temporal a: {temp_file}")
            # Asegurar que el directorio existe antes de exportar
            temp_file.parent.mkdir(parents=True, exist_ok=True)
            logger.info(f"[transcribe_file] Directorio temporal verificado: {temp_file.parent.exists()}")
            
            # Exportar con manejo explícito del file handle y validaciones
            temp_file_str = str(temp_file)
            logger.info(f"[transcribe_file] Exportando a: {temp_file_str} (tipo: {type(temp_file_str)})")
            logger.info(f"[transcribe_file] audio_segment: len={len(audio_segment)}ms, type={type(audio_segment)}")
            logger.info(f"[transcribe_file] pydub ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
            
            # Validar que audio_segment es válido
            if not audio_segment or len(audio_segment) == 0:
                raise ValueError("El segmento de audio está vacío")
            
            # Exportar con parámetros explícitos
            try:
                audio_segment.export(
                    temp_file_str,
                    format="wav",
                    codec="pcm_s16le",
                    parameters=["-ar", "16000", "-ac", "1"]
                )
                logger.info(f"[transcribe_file] Segmento exportado exitosamente")
            except Exception as export_error:
                logger.error(f"[transcribe_file] Error en export: {type(export_error).__name__}: {export_error}")
                # Intentar export simple como fallback
                logger.info(f"[transcribe_file] Intentando export simple...")
                with open(temp_file_str, 'wb') as f:
                    audio_segment.export(f, format="wav")
                logger.info(f"[transcribe_file] Export fallback exitoso")
            
            logger.info(f"[transcribe_file] Archivo existe: {Path(temp_file_str).exists()}")
            
            file_to_transcribe = temp_file_str
        else:
            file_to_transcribe = file_path
            logger.info(f"[transcribe_file] Transcribiendo archivo completo (sin segmentos)")

        # Transcribir
        print(f"Transcribiendo: {file_to_transcribe}")
        logger.info(f"[transcribe_file] Iniciando transcripcion de: {file_to_transcribe}")
        logger.info(f"[transcribe_file] Opciones: lang={language or 'auto'}, temp={temperature}, beam={beam_size}")
        
        # Construir opciones de transcripción
        transcribe_options = {}
        if language:
            transcribe_options['language'] = language
        if temperature is not None:
            transcribe_options['temperature'] = temperature
        if beam_size is not None:
            transcribe_options['beam_size'] = beam_size
        
        _t0 = time.time()
        try:
            result = model.transcribe(file_to_transcribe, **transcribe_options)
        except Exception as transcribe_error:
            logger.error(f"[transcribe_file] Error durante la transcripción: {type(transcribe_error).__name__}: {transcribe_error}")
            # Intentar recuperación con modelo base si el error es de formato
            if "format" in str(transcribe_error).lower() or "decode" in str(transcribe_error).lower():
                logger.info(f"[transcribe_file] Intentando recuperación con modelo base...")
                try:
                    fallback_model = whisper.load_model("base", device=device)
                    result = fallback_model.transcribe(file_to_transcribe, **transcribe_options)
                    logger.info(f"[transcribe_file] Recuperación exitosa con modelo base")
                except Exception as fallback_error:
                    logger.error(f"[transcribe_file] Recuperación fallida: {type(fallback_error).__name__}: {fallback_error}")
                    raise transcribe_error  # Re-lanzar el error original si la recuperación falla
            else:
                raise transcribe_error  # Re-lanzar el error original si no es un error recuperable
        
        _elapsed = time.time() - _t0
        text = result.get("text", "")
        logger.info(f"[transcribe_file] Transcripción completada en {_elapsed:.1f}s: {len(text)} chars, {len(text.split())} palabras")

        # Limpiar archivo temporal si existe
        if temp_file:
            logger.info(f"[transcribe_file] Limpiando archivo temporal: {temp_file}")
            try:
                if temp_file.exists():
                    temp_file.unlink(missing_ok=True)
                    logger.info(f"[transcribe_file] Archivo temporal eliminado")
                else:
                    logger.warning(f"[transcribe_file] Archivo temporal no existe para limpieza")
            except Exception as cleanup_error:
                logger.error(f"[transcribe_file] Error al limpiar archivo temporal: {type(cleanup_error).__name__}: {cleanup_error}")
                # No lanzar error de limpieza, solo registrar y continuar

        return text
        
    except Exception as e:
        logger.error(f"[transcribe_file] ERROR: {type(e).__name__}: {str(e)}", exc_info=True)
        raise


def transcribe_with_model(model, file_path, segment: Optional[tuple] = None,
                         language: str = None, temperature: float = 0.0, beam_size: int = 5):
    """Transcribe using an already-loaded `model`.

    Returns the full `result` dict returned by Whisper (includes `text` and `segments`).
    """
    
    try:
        if isinstance(file_path, (str, Path)):
            file_path = str(file_path)
            source_description = file_path
        else:
            source_description = "audio en memoria"
        logger.info(f"[transcribe_with_model] Iniciando transcripcion: {source_description}")
        logger.info(f"[transcribe_with_model] Segment: {segment}")
        
        # Inicializar temp_file como None
        temp_file = None

        if segment:
            logger.info(f"[transcribe_with_model] Procesando segmento...")
            from app_config import get_temp_dir
            start, end = segment
            
            logger.info(f"[transcribe_with_model] Cargando audio...")
            audio = load_audio_segment(file_path)
            logger.info(f"[transcribe_with_model] Audio cargado: {len(audio)/1000}s")
            
            audio_segment = audio[start * 1000:end * 1000]
            logger.info(f"[transcribe_with_model] Segmento extraido: {len(audio_segment)/1000}s")
            
            # Asegurar que el directorio temporal existe
            temp_dir = get_temp_dir()
            logger.info(f"[transcribe_with_model] Temp dir: {temp_dir} (tipo: {type(temp_dir)})")
            
            temp_file = temp_dir / "temp_segment.wav"
            logger.info(f"[transcribe_with_model] Temp file: {temp_file} (tipo: {type(temp_file)})")
            
            # Asegurar que el directorio existe antes de exportar
            temp_file.parent.mkdir(parents=True, exist_ok=True)
            logger.info(f"[transcribe_with_model] Directorio creado/verificado")
            
            # Exportar con path como string y validaciones
            temp_file_str = str(temp_file)
            logger.info(f"[transcribe_with_model] Exportando a: {temp_file_str}")
            logger.info(f"[transcribe_with_model] audio_segment: len={len(audio_segment)}ms, type={type(audio_segment)}")
            logger.info(f"[transcribe_with_model] pydub ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
            
            # Validar que audio_segment es válido
            if not audio_segment or len(audio_segment) == 0:
                raise ValueError("El segmento de audio está vacío")
            
            # Exportar con parámetros explícitos
            try:
                audio_segment.export(
                    temp_file_str,
                    format="wav",
                    codec="pcm_s16le",
                    parameters=["-ar", "16000", "-ac", "1"]
                )
                logger.info(f"[transcribe_with_model] Export completado")
            except Exception as export_error:
                logger.error(f"[transcribe_with_model] Error en export: {type(export_error).__name__}: {export_error}")
                # Intentar export simple como fallback
                logger.info(f"[transcribe_with_model] Intentando export fallback...")
                with open(temp_file_str, 'wb') as f:
                    audio_segment.export(f, format="wav")
                logger.info(f"[transcribe_with_model] Export fallback exitoso")
            
            logger.info(f"[transcribe_with_model] Archivo existe: {Path(temp_file_str).exists()}")
            
            file_to_transcribe = temp_file_str
        else:
            file_to_transcribe = file_path
            logger.info(f"[transcribe_with_model] Usando archivo completo")

        logger.info(f"[transcribe_with_model] Transcribiendo: {source_description}")
        logger.info(f"[transcribe_with_model] Opciones: lang={language or 'auto'}, temp={temperature}, beam={beam_size}")
        
        # Construir opciones de transcripción
        transcribe_options = {}
        if language:
            transcribe_options['language'] = language
        if temperature is not None:
            transcribe_options['temperature'] = temperature
        if beam_size is not None:
            transcribe_options['beam_size'] = beam_size
        
        _t0 = time.time()
        try:
            result = model.transcribe(file_to_transcribe, **transcribe_options)
        except Exception as transcribe_error:
            logger.error(f"[transcribe_with_model] Error durante la transcripción: {type(transcribe_error).__name__}: {transcribe_error}")
            # Intentar recuperación con modelo base si el error es de formato
            if "format" in str(transcribe_error).lower() or "decode" in str(transcribe_error).lower():
                logger.info(f"[transcribe_with_model] Intentando recuperación con modelo base...")
                try:
                    fallback_model = whisper.load_model("base", device=device)
                    result = fallback_model.transcribe(file_to_transcribe, **transcribe_options)
                    logger.info(f"[transcribe_with_model] Recuperación exitosa con modelo base")
                except Exception as fallback_error:
                    logger.error(f"[transcribe_with_model] Recuperación fallida: {type(fallback_error).__name__}: {fallback_error}")
                    raise transcribe_error  # Re-lanzar el error original si la recuperación falla
            else:
                raise transcribe_error  # Re-lanzar el error original si no es un error recuperable
        
        _elapsed = time.time() - _t0
        _text = result.get('text', '') if isinstance(result, dict) else str(result)
        _segs = len(result.get('segments', [])) if isinstance(result, dict) else 0
        logger.info(f"[transcribe_with_model] Transcripción completada en {_elapsed:.1f}s: {len(_text)} chars, {len(_text.split())} palabras, {_segs} subsegmentos")

        if temp_file:
            logger.info(f"[transcribe_with_model] Limpiando temporal: {temp_file}")
            try:
                if temp_file.exists():
                    temp_file.unlink(missing_ok=True)
                    logger.info(f"[transcribe_with_model] Temporal eliminado")
                else:
                    logger.warning(f"[transcribe_with_model] Temporal no existe para limpieza")
            except Exception as cleanup_error:
                logger.error(f"[transcribe_with_model] Error al limpiar temporal: {type(cleanup_error).__name__}: {cleanup_error}")
                # No lanzar error de limpieza, solo registrar y continuar

        return result
        
    except Exception as e:
        logger.error(f"[transcribe_with_model] ERROR: {type(e).__name__}: {str(e)}", exc_info=True)
        raise
