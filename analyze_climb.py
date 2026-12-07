"""Draw a climber's pose and coaching tips on a local video.

Command-line wrapper: the work happens in the climbing package.
"""
import argparse
import sys
from pathlib import Path

import cv2

from climbing.replay import analyze


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("video", nargs="?", help="the climb; a file picker opens if left out")
    parser.add_argument("--holds", help="the .holds.json labelled on this clip's first frame")
    args = parser.parse_args()
    filename = args.video
    if not filename:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            filename = filedialog.askopenfilename(title="Choose a climbing video")
        finally:
            root.destroy()
    if filename:
        holds = Path(args.holds).expanduser() if args.holds else None
        analyze(Path(filename).expanduser().resolve(), holds)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, cv2.error) as error:
        sys.exit(str(error))
