"""Label one indoor climbing problem per image. Run: python hold_labeler.py"""
import json
import os
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

# "ground" is the mat, not a hold: the analysis uses it to tell climbing from walking.
HOLD_TYPES = ("jug", "edge", "sloper", "pinch", "pocket", "unsure", "ground")


def original_point(x, y, preview_size, image_size):
    """Convert preview coordinates to full-resolution, upright image pixels."""
    return tuple(
        round(max(0, min(value, preview)) * original / preview)
        for value, preview, original in zip((x, y), preview_size, image_size)
    )


def write_labels(path, data):
    # Write a complete copy before replacing the previous save.
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as temporary:
        temp_path = Path(temporary.name)
        try:
            json.dump(data, temporary, indent=2)
            temporary.write("\n")
        except BaseException:
            temporary.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def open_problem(root, photo):
    with Image.open(photo) as image:
        upright = ImageOps.exif_transpose(image).convert("RGB")
    size = upright.size
    upright.thumbnail((max(300, root.winfo_screenwidth() - 120),
                      max(240, root.winfo_screenheight() - 260)))
    preview_size = upright.size
    preview = ImageTk.PhotoImage(upright)
    path = photo.with_name(photo.name + ".holds.json")
    data = {"photo": photo.name, "image_size": list(size), "holds": []}
    if path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if loaded["image_size"] != list(size) or loaded["photo"] != photo.name:
            raise ValueError("The saved labels belong to a different image.")
        data = loaded

    root.title(f"Hold labeler — {photo.name}")
    bar = ttk.Frame(root, padding=6)
    bar.pack(fill="x")
    ttk.Label(bar, text="Hold type").pack(side="left")
    kind = ttk.Combobox(bar, values=HOLD_TYPES, state="readonly", width=10)
    kind.set("unsure")
    kind.pack(side="left", padx=6)
    canvas = tk.Canvas(root, width=preview.width(), height=preview.height(),
                       highlightthickness=0, cursor="crosshair")
    canvas.pack()
    canvas.create_image(0, 0, image=preview, anchor="nw")
    canvas.image = preview  # Tk needs the Python image object to stay alive.
    instruction = "Choose a type, then click two opposite corners of one hold."
    status = tk.StringVar(value=instruction)
    ttk.Label(root, textvariable=status, padding=5, wraplength=520).pack()
    first_corner = None

    def redraw():
        canvas.delete("label")
        for index, hold in enumerate(data["holds"], start=1):
            left, top, right, bottom = hold["box_xyxy"]
            x1, y1 = original_point(left, top, size, preview_size)
            x2, y2 = original_point(right, bottom, size, preview_size)
            canvas.create_rectangle(x1, y1, x2, y2, outline="cyan",
                                    width=2, tags="label")
            canvas.create_text(x1 + 2, y1 + 2, anchor="nw", fill="white",
                               text=f'{index} {hold["type"]}', tags="label")

    def cancel_corner(event=None):
        nonlocal first_corner
        first_corner = None
        canvas.delete("corner")
        status.set(instruction)

    def save(holds):
        updated = {**data, "holds": holds}
        try:
            write_labels(path, updated)
        except OSError as error:
            messagebox.showerror("Could not save labels", str(error))
            return
        data.update(updated)
        redraw()
        status.set(f'{len(holds)} saved. {instruction}')

    def click(event):
        nonlocal first_corner
        point = original_point(event.x, event.y, preview_size, size)
        if first_corner is None:
            first_corner = point
            canvas.create_oval(event.x-3, event.y-3, event.x+3, event.y+3,
                               fill="cyan", tags="corner")
            status.set("Click the opposite corner. Press Esc to cancel.")
            return
        left, right = sorted((first_corner[0], point[0]))
        top, bottom = sorted((first_corner[1], point[1]))
        cancel_corner()
        if left == right or top == bottom:
            status.set("The box was too small. Click the two corners again.")
            return
        hold = {"type": kind.get(), "box_xyxy": [left, top, right, bottom]}
        save([*data["holds"], hold])

    def undo():
        cancel_corner()
        if data["holds"]:
            save(data["holds"][:-1])

    ttk.Button(bar, text="Undo last hold", command=undo).pack(side="right")
    canvas.bind("<Button-1>", click)
    root.bind("<Escape>", cancel_corner)
    redraw()


def main():
    root = tk.Tk()
    root.withdraw()
    photo = filedialog.askopenfilename(
        title="Choose one climbing problem",
        filetypes=[("Wall photos", ("*.jpg", "*.jpeg", "*.png")), ("All files", "*")]
    )
    if not photo:
        root.destroy()
        return
    try:
        open_problem(root, Path(photo))
    except (OSError, ValueError, KeyError, TypeError) as error:
        messagebox.showerror("Could not open problem", str(error))
        root.destroy()
        return
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
