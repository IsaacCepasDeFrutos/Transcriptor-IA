# main.py
# Importante: importar app_config PRIMERO para configurar FFmpeg
import app_config
from ui.main_tk import TranscriptorGUI
import tkinter as tk

if __name__ == "__main__":
    root = tk.Tk()
    app = TranscriptorGUI(root)
    root.mainloop()
