import whisper
from pathlib import Path
from pydub import AudioSegment
import uuid

_models = {}

def get_model(model_name, device):
    key = f"{model_name}_{device}"
    if key not in _models:
        _models[key] = whisper.load_model(model_name, device=device)
    return _models[key]

def transcribe_file(model_name, device, file_path, segment=None):
    model = get_model(model_name, device)

    if segment:
        start, end = segment
        audio = AudioSegment.from_file(file_path)
        audio_segment = audio[start*1000:end*1000]
        temp_file = Path(f"temp_{uuid.uuid4().hex}.wav")
        audio_segment.export(temp_file, format="wav")
        file_to_transcribe = str(temp_file)
    else:
        file_to_transcribe = file_path

    result = model.transcribe(file_to_transcribe)
    text = result["text"]

    if segment:
        temp_file.unlink(missing_ok=True)

    return text
