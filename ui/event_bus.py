# ui/event_bus.py
from queue import Queue, Empty
from enum import Enum, auto

class EventType(Enum):
    LOG = auto()
    PROGRESS = auto()
    DONE = auto()
    ERROR = auto()
    JOB_UPDATE = auto()

class Event:
    def __init__(self, event_type: EventType, payload=None):
        self.type = event_type
        self.payload = payload

class EventBus:
    """
    Cola thread-safe para comunicación entre workers y GUI
    """
    def __init__(self):
        self._queue = Queue()

    def emit(self, event_type: EventType, payload=None):
        self._queue.put(Event(event_type, payload))

    def poll(self):
        """
        Devuelve un evento o None si no hay eventos
        """
        try:
            return self._queue.get_nowait()
        except Empty:
            return None
