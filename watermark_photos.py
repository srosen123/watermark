import threading
import tempfile
import time
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageDraw, ImageFont, ImageStat, ImageOps
from tkinterdnd2 import DND_FILES, TkinterDnD
from moviepy.editor import VideoFileClip, ImageClip, CompositeVideoClip


class Watermarker:
    def __init__(self, text: str = "samrosenportolio.com", opacity: float = 0.5, font_path: Optional[str] = None):
        self.text = text
        self.opacity = max(0.0, min(1.0, opacity))
        self.font_path = font_path

    def _get_font(self, image_size):
        base_font_size = max(14, int(min(image_size) * 0.07))

        if self.font_path:
            return ImageFont.truetype(self.font_path, base_font_size)

        common_fonts = [
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\seguiemj.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/Library/Fonts/Arial.ttf",
        ]
        for fp in common_fonts:
            if Path(fp).exists():
                return ImageFont.truetype(fp, base_font_size)

        return ImageFont.load_default()

    def watermark_image(self, src_path: Path, out_dir: Path) -> bool:
        img = Image.open(src_path)
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGBA")
        w, h = img.size
        font = self._get_font((w, h))

        overlay = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        draw = ImageDraw.Draw(overlay)

        bbox = draw.textbbox((0, 0), self.text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        x = (w - text_w) // 2
        y = (h - text_h) // 2

        sample_box = (max(0, x - 10), max(0, y - 10), min(w, x + text_w + 10), min(h, y + text_h + 10))
        sample = img.convert("RGB").crop(sample_box)
        stat = ImageStat.Stat(sample)
        r, g, b = stat.mean
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        color_rgb = (0, 0, 0) if luminance > 140 else (255, 255, 255)

        alpha = int(255 * self.opacity)
        fill = (*color_rgb, alpha)

        draw.text((x, y), self.text, font=font, fill=fill)
        combined = Image.alpha_composite(img, overlay)

        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / (src_path.stem + "_wm" + src_path.suffix)

        fmt = (img.format or src_path.suffix.replace(".", "")).upper()
        if fmt in ("JPEG", "JPG"):
            combined.convert("RGB").save(out_file, format="JPEG", quality=95)
        else:
            combined.save(out_file)

        return True

    def watermark_video(self, src_path: Path, out_dir: Path) -> bool:
        video = None
        txt_clip = None
        final = None
        temp_img_path = None
        try:
            print(f"Loading video: {src_path}")
            video = VideoFileClip(str(src_path))
            w, h = video.size
            print(f"Video size: {w}x{h}, duration: {video.duration}s")

            font_size = max(20, int(min(w, h) * 0.07))
            
            # Find a font (same logic as image watermarking)
            font = self._get_font((w, h))
            
            # Create text image using PIL (no ImageMagick needed)
            print("Creating text watermark image...")
            # Create a temporary image to measure text size
            temp_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            temp_draw = ImageDraw.Draw(temp_img)
            bbox = temp_draw.textbbox((0, 0), self.text, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]
            
            # Create watermark image with transparent background
            watermark_img = Image.new("RGBA", (text_w + 20, text_h + 20), (0, 0, 0, 0))
            draw = ImageDraw.Draw(watermark_img)
            
            # Use white text (we'll adjust opacity in moviepy)
            draw.text((10, 10), self.text, font=font, fill=(255, 255, 255, 255))
            
            # Save temporary image
            temp_dir = Path(tempfile.gettempdir())
            temp_img_path = temp_dir / f"watermark_{src_path.stem}.png"
            watermark_img.save(temp_img_path, "PNG")
            
            print(f"Creating image clip from watermark...")
            txt_clip = ImageClip(str(temp_img_path))
            
            # Position watermark in center
            x_pos = (w - text_w - 20) / 2
            y_pos = (h - text_h - 20) / 2
            x_pos = max(0, min(x_pos, w - text_w - 20))
            y_pos = max(0, min(y_pos, h - text_h - 20))

            txt_clip = txt_clip.set_duration(video.duration).set_position((x_pos, y_pos)).set_opacity(self.opacity)

            print("Creating composite video clip...")
            final = CompositeVideoClip([video, txt_clip])

            out_dir.mkdir(parents=True, exist_ok=True)
            out_file = out_dir / (src_path.stem + "_wm" + src_path.suffix)
            print(f"Writing video to: {out_file}")

            try:
                final.write_videofile(
                    str(out_file),
                    codec="libx264",
                    audio_codec="aac",
                    preset="medium",
                    threads=4,
                    verbose=False,
                    logger=None,
                )
            except PermissionError as pe:
                # Sometimes temp files are locked on Windows during cleanup
                # Wait a bit and check if the output file was created
                time.sleep(0.5)
                if out_file.exists() and out_file.stat().st_size > 0:
                    print(f"Video file created successfully (temp cleanup warning ignored)")
                    return True
                else:
                    # Re-raise if file wasn't actually created
                    raise

            # Verify file was created
            if out_file.exists() and out_file.stat().st_size > 0:
                print(f"Successfully created: {out_file}")
                return True
            else:
                raise Exception("Video file was not created or is empty")
        except Exception as e:
            print(f"ERROR processing video {src_path}: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
            return False
        finally:
            # Ensure cleanup even on error
            if txt_clip:
                try:
                    txt_clip.close()
                except:
                    pass
            if final:
                try:
                    final.close()
                except:
                    pass
            if video:
                try:
                    video.close()
                except:
                    pass
            # Clean up temporary image
            if temp_img_path and temp_img_path.exists():
                try:
                    temp_img_path.unlink()
                except:
                    pass


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Watermark Photos & Videos")
        self.files = []

        frm = tk.Frame(root)
        frm.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self.drop_label = tk.Label(
            frm,
            text="Drag images/videos or folders here (or click Add files)",
            relief=tk.RIDGE,
            height=4,
        )
        self.drop_label.pack(fill=tk.X)

        self.drop_label.drop_target_register(DND_FILES)
        self.drop_label.dnd_bind("<<Drop>>", self._on_drop)

        btns = tk.Frame(frm)
        btns.pack(fill=tk.X, pady=(6, 0))
        tk.Button(btns, text="Add files", command=self.add_files).pack(side=tk.LEFT)
        tk.Button(btns, text="Add folder", command=self.add_folder).pack(side=tk.LEFT, padx=6)
        tk.Button(btns, text="Clear list", command=self.clear_list).pack(side=tk.LEFT)

        self.listbox = tk.Listbox(frm, selectmode=tk.EXTENDED)
        self.listbox.pack(fill=tk.BOTH, expand=True, pady=6)

        opts = tk.Frame(frm)
        opts.pack(fill=tk.X)
        tk.Label(opts, text="Watermark text:").grid(row=0, column=0, sticky=tk.W)
        self.text_var = tk.StringVar(value="samrosenportolio.com")
        tk.Entry(opts, textvariable=self.text_var, width=40).grid(row=0, column=1, sticky=tk.W)

        tk.Label(opts, text="Opacity (0-1):").grid(row=1, column=0, sticky=tk.W)
        self.opacity_var = tk.DoubleVar(value=0.5)
        tk.Entry(opts, textvariable=self.opacity_var, width=6).grid(row=1, column=1, sticky=tk.W)

        tk.Label(opts, text="Font (.ttf, optional):").grid(row=2, column=0, sticky=tk.W)
        self.font_var = tk.StringVar(value="")
        tk.Entry(opts, textvariable=self.font_var, width=30).grid(row=2, column=1, sticky=tk.W)
        tk.Button(opts, text="Choose", command=self.choose_font).grid(row=2, column=2, padx=6)

        outfrm = tk.Frame(frm)
        outfrm.pack(fill=tk.X, pady=(6, 0))
        tk.Label(outfrm, text="Output folder:").pack(side=tk.LEFT)
        self.out_var = tk.StringVar(value=str(Path.cwd() / "watermarked"))
        tk.Entry(outfrm, textvariable=self.out_var, width=40).pack(side=tk.LEFT, padx=6)
        tk.Button(outfrm, text="Choose", command=self.choose_output).pack(side=tk.LEFT)

        tk.Button(
            frm,
            text="Process (watermark)",
            command=self.start_process,
            bg="#4CAF50",
            fg="white",
        ).pack(fill=tk.X, pady=(8, 0))

        self.status = tk.Label(root, text="Ready", anchor=tk.W)
        self.status.pack(fill=tk.X)

    def _on_drop(self, event):
        paths = self._parse_drop_data(event.data)
        self.add_paths(paths)

    def _parse_drop_data(self, data: str):
        parts = []
        cur = ""
        in_brace = False
        for ch in data:
            if ch == "{":
                in_brace = True
                cur = ""
            elif ch == "}":
                in_brace = False
                parts.append(cur)
                cur = ""
            elif ch == " " and not in_brace:
                if cur:
                    parts.append(cur)
                    cur = ""
            else:
                cur += ch
        if cur:
            parts.append(cur)
        return [Path(p) for p in parts if p]

    def add_paths(self, paths):
        added = 0
        for p in paths:
            p = Path(p)
            if p.is_dir():
                exts = (
                    "*.jpg",
                    "*.jpeg",
                    "*.png",
                    "*.webp",
                    "*.tif",
                    "*.tiff",
                    "*.mp4",
                    "*.mov",
                    "*.avi",
                    "*.mkv",
                    "*.wmv",
                    "*.flv",
                    "*.webm",
                )
                for ext in exts:
                    for f in sorted(p.rglob(ext)):
                        if f not in self.files:
                            self.files.append(f)
                            self.listbox.insert(tk.END, str(f))
                            added += 1
            elif p.is_file():
                if p not in self.files:
                    self.files.append(p)
                    self.listbox.insert(tk.END, str(p))
                    added += 1
        self.status.config(text=f"Added {added} items, total: {len(self.files)}")

    def add_files(self):
        paths = filedialog.askopenfilenames(
            title="Select images/videos",
            filetypes=[
                ("All supported", "*.jpg *.jpeg *.png *.webp *.tif *.tiff *.mp4 *.mov *.avi *.mkv *.wmv *.flv *.webm"),
                ("Images", "*.jpg *.jpeg *.png *.webp *.tif *.tiff"),
                ("Videos", "*.mp4 *.mov *.avi *.mkv *.wmv *.flv *.webm"),
                ("All files", "*.*"),
            ],
        )
        self.add_paths(paths)

    def add_folder(self):
        d = filedialog.askdirectory(title="Select folder")
        if d:
            self.add_paths([d])

    def clear_list(self):
        self.files.clear()
        self.listbox.delete(0, tk.END)
        self.status.config(text="Cleared list")

    def choose_output(self):
        d = filedialog.askdirectory(title="Choose output folder")
        if d:
            self.out_var.set(d)

    def choose_font(self):
        f = filedialog.askopenfilename(title="Choose TTF font", filetypes=[("TTF", "*.ttf")])
        if f:
            self.font_var.set(f)

    def start_process(self):
        if not self.files:
            messagebox.showinfo("No files", "No images/videos to process. Add files or folders first.")
            return

        opacity = float(self.opacity_var.get())

        wm = Watermarker(text=self.text_var.get(), opacity=opacity, font_path=self.font_var.get() or None)
        out_dir = Path(self.out_var.get())
        out_dir.mkdir(parents=True, exist_ok=True)

        thread = threading.Thread(target=self._process_thread, args=(wm, out_dir), daemon=True)
        thread.start()

    def _process_thread(self, wm: Watermarker, out_dir: Path):
        total = len(self.files)
        done = 0
        self._set_status(f"Processing 0/{total}...")
        video_exts = {".mp4", ".mov", ".avi", ".mkv", ".wmv", ".flv", ".webm"}

        for p in list(self.files):
            src = Path(p)
            try:
                if src.suffix.lower() in video_exts:
                    self._set_status(f"Processing {done+1}/{total} (video): {src.name}")
                    ok = wm.watermark_video(src, out_dir)
                else:
                    self._set_status(f"Processing {done+1}/{total} (image): {src.name}")
                    ok = wm.watermark_image(src, out_dir)
                done += 1
                self._set_status(f"Processing {done}/{total} - {'ok' if ok else 'failed'}: {src.name}")
            except Exception as e:
                done += 1
                self._set_status(f"Processing {done}/{total} - ERROR: {src.name} - {str(e)[:50]}")
                print(f"Error processing {src}: {e}")

        self._set_status(f"Done. Processed {done} files. Output: {out_dir}")
        messagebox.showinfo("Done", f"Processed {done} files. Output folder:\n{out_dir}")

    def _set_status(self, text: str):
        self.root.after(0, lambda: self.status.config(text=text))


def run_app():
    root = TkinterDnD.Tk()
    app = App(root)
    root.geometry("800x600")
    root.mainloop()


if __name__ == "__main__":
    run_app()

