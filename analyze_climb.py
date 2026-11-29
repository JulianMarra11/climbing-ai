"""Draw a single climber's pose on a local video.

Command-line wrapper: the work happens in the climbing package.
"""
import sys
from pathlib import Path

import cv2

from climbing.replay import analyze


def main():
    if len(sys.argv) > 1:
        filename = sys.argv[1]
    else:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            filename = filedialog.askopenfilename(title="Choose a climbing video")
        finally:
            root.destroy()
    if filename:
        analyze(Path(filename).expanduser().resolve())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, cv2.error) as error:
        sys.exit(str(error))
