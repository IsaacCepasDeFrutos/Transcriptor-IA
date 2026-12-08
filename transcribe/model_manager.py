"""Single-model ownership for one sequential transcription queue."""
import gc
import threading


class QueueModelManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._model = None
        self._key = None

    def get_model(self, model_name, device, loader, backend="whisper", precision="default"):
        key = (backend, model_name, str(device), precision)
        with self._lock:
            if self._model is not None and self._key == key:
                return self._model
            self.release()
            # Publish only a fully loaded model. A failed load leaves no cached entry.
            model = loader(model_name, device=device)
            self._model, self._key = model, key
            return model

    def release(self):
        with self._lock:
            key = self._key
            self._model = self._key = None
            if key is not None:
                gc.collect()
                if key[2].startswith("cuda"):
                    import torch
                    with torch.cuda.device(key[2]):
                        torch.cuda.empty_cache()
