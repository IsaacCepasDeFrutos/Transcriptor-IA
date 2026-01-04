# main.py
from ui.main_tk import TranscriptorGUI
import tkinter as tk

if __name__ == "__main__":
    root = tk.Tk()
    app = TranscriptorGUI(root)
    root.mainloop()
