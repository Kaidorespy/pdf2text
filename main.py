"""pdf2text - Extract text from PDFs (native or OCR)."""

import os
import sys
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Optional
import tkinter as tk
from tkinter import filedialog
import customtkinter as ctk
import queue
from collections import Counter

try:
    import fitz  # PyMuPDF
except ImportError:
    print("PyMuPDF required: pip install PyMuPDF")
    sys.exit(1)

try:
    import windnd
    HAS_WINDND = True
except ImportError:
    HAS_WINDND = False

# === Theme: Soft purple on dark ===
COLORS = {
    "bg": "#1a1a1a",
    "surface": "#252525",
    "surface_hover": "#2f2f2f",
    "accent": "#a855f7",
    "accent_hover": "#9333ea",
    "accent_dim": "#7c3aed",
    "text": "#fafafa",
    "text_dim": "#a3a3a3",
    "border": "#404040",
    "success": "#22c55e",
    "warning": "#f59e0b",
}

TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def find_tesseract() -> Optional[str]:
    """Find tesseract executable."""
    if os.path.exists(TESSERACT_PATH):
        return TESSERACT_PATH
    # Try PATH
    try:
        result = subprocess.run(["where", "tesseract"], capture_output=True, text=True,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode == 0:
            return result.stdout.strip().split('\n')[0]
    except:
        pass
    return None


def _normalized_line(text: str) -> str:
    """Normalize PDF line text for conservative repeated-watermark matching."""
    return " ".join(text.split()).casefold()


def extract_native_page(page: fitz.Page, remove_watermarks: bool = False) -> tuple[str, int]:
    """Extract one page, optionally dropping a repeated diagonal text layer."""
    if not remove_watermarks:
        return page.get_text().strip(), 0

    page_dict = page.get_text("dict")
    angled_lines = []
    for block in page_dict.get("blocks", []):
        for line in block.get("lines", []):
            direction = line.get("dir", (1, 0))
            if abs(direction[1]) <= 0.05:
                continue
            text = "".join(span.get("text", "") for span in line.get("spans", []))
            normalized = _normalized_line(text)
            if normalized:
                angled_lines.append(normalized)

    repeats = Counter(angled_lines)
    # Tiled text watermarks produce many angled lines and repeat each tile.
    # Requiring both signals avoids stripping ordinary rotated labels or captions.
    detected = len(angled_lines) >= 6 and any(count >= 3 for count in repeats.values())
    if not detected:
        return page.get_text().strip(), 0

    kept_blocks = []
    removed = 0
    for block in page_dict.get("blocks", []):
        if "lines" not in block:
            continue
        kept_lines = []
        for line in block.get("lines", []):
            direction = line.get("dir", (1, 0))
            text = "".join(span.get("text", "") for span in line.get("spans", []))
            if abs(direction[1]) > 0.05:
                removed += 1
            else:
                kept_lines.append(text)
        block_text = "\n".join(line.rstrip() for line in kept_lines).strip()
        if block_text:
            kept_blocks.append(block_text)
    return "\n".join(kept_blocks).strip(), removed


def extract_text_native(doc: fitz.Document, remove_watermarks: bool = False) -> tuple[str, bool]:
    """Try native text extraction. Returns (text, has_text)."""
    all_text = []
    has_any_text = False

    for page_num, page in enumerate(doc, 1):
        text, _removed = extract_native_page(page, remove_watermarks)
        if text:
            has_any_text = True
            all_text.append(f"--- Page {page_num} ---\n{text}")
        else:
            all_text.append(f"--- Page {page_num} ---\n[No text found]")

    return "\n\n".join(all_text), has_any_text


def extract_text_ocr(doc: fitz.Document, tesseract_path: str,
                     progress_callback=None) -> str:
    """Extract text using OCR."""
    all_text = []
    total_pages = len(doc)
    temp_dir = tempfile.gettempdir()

    for page_num, page in enumerate(doc, 1):
        if progress_callback:
            progress_callback(page_num, total_pages)

        # Render page at 2x for better OCR
        mat = fitz.Matrix(2, 2)
        pix = page.get_pixmap(matrix=mat)

        # Save temp image
        temp_path = os.path.join(temp_dir, f"ocr_page_{page_num}.png")
        pix.save(temp_path)

        # Run tesseract
        try:
            result = subprocess.run(
                [tesseract_path, temp_path, "stdout"],
                capture_output=True, text=True, timeout=60,
                encoding='utf-8', errors='replace',
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            text = result.stdout.strip()
        except Exception as e:
            text = f"[OCR failed: {e}]"
        finally:
            try:
                os.unlink(temp_path)
            except:
                pass

        all_text.append(f"--- Page {page_num} ---\n{text}")

    return "\n\n".join(all_text)


class PDF2TextApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("pdf2text")
        self.geometry("550x450")
        self.configure(fg_color=COLORS["bg"])
        self.minsize(450, 400)

        self.pdf_path: Optional[Path] = None
        self.pdf_paths: list = []  # For batch mode
        self.output_dir: Optional[Path] = None  # None = same as source
        self.tesseract_path = find_tesseract()
        self.drop_queue = queue.Queue()
        self.remove_watermarks_var = ctk.BooleanVar(value=True)

        self.setup_ui()
        self.poll_drop_queue()

    def setup_ui(self):
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(20, 10))

        title = ctk.CTkLabel(
            header, text="pdf2text",
            font=ctk.CTkFont(size=28, weight="bold"),
            text_color=COLORS["accent"]
        )
        title.pack(side="left")

        self.file_label = ctk.CTkLabel(
            header, text="No file loaded",
            font=ctk.CTkFont(size=14),
            text_color=COLORS["text_dim"]
        )
        self.file_label.pack(side="right")

        # Main content
        content = ctk.CTkFrame(self, fg_color=COLORS["surface"], corner_radius=12)
        content.pack(fill="both", expand=True, padx=20, pady=10)

        # Drop zone
        self.drop_zone = ctk.CTkFrame(content, fg_color="transparent")
        self.drop_zone.pack(fill="both", expand=True)

        self.drop_text_default = "Drop PDF here\nor click to browse" if HAS_WINDND else "Click to select PDF"
        self.drop_label = ctk.CTkLabel(
            self.drop_zone, text=self.drop_text_default,
            font=ctk.CTkFont(size=18),
            text_color=COLORS["text_dim"]
        )
        self.drop_label.pack(expand=True)
        self.drop_label.bind("<Button-1>", lambda e: self.browse_file())
        self.drop_zone.bind("<Button-1>", lambda e: self.browse_file())

        # Setup drag and drop
        if HAS_WINDND:
            windnd.hook_dropfiles(self, func=self.handle_drop)

        # Status area (hidden initially)
        self.status_frame = ctk.CTkFrame(content, fg_color="transparent")

        self.status_label = ctk.CTkLabel(
            self.status_frame, text="",
            font=ctk.CTkFont(size=14),
            text_color=COLORS["text"]
        )
        self.status_label.pack(pady=(40, 10))

        self.progress = ctk.CTkProgressBar(
            self.status_frame, width=300,
            progress_color=COLORS["accent"]
        )
        self.progress.pack(pady=10)
        self.progress.set(0)

        self.detail_label = ctk.CTkLabel(
            self.status_frame, text="",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"]
        )
        self.detail_label.pack(pady=10)

        # Tesseract status
        if self.tesseract_path:
            tess_status = "Tesseract: Ready"
            tess_color = COLORS["success"]
        else:
            tess_status = "Tesseract: Not found (OCR disabled)"
            tess_color = COLORS["warning"]

        tess_label = ctk.CTkLabel(
            content, text=tess_status,
            font=ctk.CTkFont(size=11),
            text_color=tess_color
        )
        tess_label.pack(side="bottom", pady=10)

        self.watermark_option = ctk.CTkCheckBox(
            content,
            text="Automatically remove detected text watermarks",
            variable=self.remove_watermarks_var,
            onvalue=True,
            offvalue=False,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["text_dim"],
            font=ctk.CTkFont(size=12),
        )
        self.watermark_option.pack(side="bottom", pady=(0, 4))

        # Bottom controls
        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.pack(fill="x", padx=20, pady=(10, 20))

        # Output format
        format_frame = ctk.CTkFrame(controls, fg_color="transparent")
        format_frame.pack(side="left")

        ctk.CTkLabel(
            format_frame, text="Output:",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text_dim"]
        ).pack(side="left", padx=(0, 10))

        self.format_var = ctk.StringVar(value=".txt")
        format_menu = ctk.CTkSegmentedButton(
            format_frame, values=[".txt", ".md"],
            variable=self.format_var,
            fg_color=COLORS["surface"],
            selected_color=COLORS["accent"],
            selected_hover_color=COLORS["accent_hover"],
            unselected_color=COLORS["surface"],
            unselected_hover_color=COLORS["surface_hover"]
        )
        format_menu.pack(side="left")

        # Destination selector
        self.dest_label = ctk.CTkLabel(
            controls, text="→ same folder",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_dim"],
            cursor="hand2"
        )
        self.dest_label.pack(side="left", padx=(15, 0))
        self.dest_label.bind("<Button-1>", lambda e: self.set_destination())

        # Extract button
        self.extract_btn = ctk.CTkButton(
            controls, text="Extract Text", width=140, height=42,
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color="#ffffff",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self.extract_text,
            state="disabled"
        )
        self.extract_btn.pack(side="right")

    def poll_drop_queue(self):
        """Poll for dropped files from windnd thread."""
        try:
            while True:
                files = self.drop_queue.get_nowait()
                self._process_drop(files)
        except queue.Empty:
            pass
        self.after(100, self.poll_drop_queue)

    def handle_drop(self, files):
        """Handle dropped files - just queue them, don't touch tkinter."""
        if files:
            self.drop_queue.put(list(files))

    def _process_drop(self, files):
        """Process dropped files on main thread - stacks with existing."""
        for f in files:
            path = f.decode('utf-8') if isinstance(f, bytes) else f
            if path.lower().endswith('.pdf'):
                p = Path(path)
                if p not in self.pdf_paths:  # Avoid duplicates
                    self.pdf_paths.append(p)

        if self.pdf_paths:
            self.update_file_display()

    def set_destination(self):
        """Set custom output directory."""
        dir_path = filedialog.askdirectory(title="Select output folder")
        if dir_path:
            self.output_dir = Path(dir_path)
            # Truncate display if too long
            name = self.output_dir.name
            if len(name) > 20:
                name = name[:17] + "..."
            self.dest_label.configure(
                text=f"→ {name}",
                text_color=COLORS["accent"]
            )
        else:
            # Clicked cancel or closed - reset to default
            self.output_dir = None
            self.dest_label.configure(
                text="→ same folder",
                text_color=COLORS["text_dim"]
            )

    def browse_file(self):
        paths = filedialog.askopenfilenames(
            title="Select PDFs",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        for path in paths:
            p = Path(path)
            if p not in self.pdf_paths:
                self.pdf_paths.append(p)
        if self.pdf_paths:
            self.update_file_display()

    def update_file_display(self):
        """Update UI to show all loaded files."""
        count = len(self.pdf_paths)

        # Header label
        self.file_label.configure(
            text=f"{count} file{'s' if count != 1 else ''}",
            text_color=COLORS["accent"],
            font=ctk.CTkFont(size=16, weight="bold")
        )

        # Build filename list (truncate if too many)
        if count <= 5:
            names = "\n".join(p.name for p in self.pdf_paths)
        else:
            names = "\n".join(p.name for p in self.pdf_paths[:4])
            names += f"\n+{count - 4} more..."

        # Update drop zone
        self.drop_label.configure(
            text=f"✓ {names}\n\ndrop more or click Extract",
            text_color=COLORS["accent"],
            font=ctk.CTkFont(size=14, weight="bold")
        )

        # Reset UI to ready state
        self.status_frame.pack_forget()
        self.drop_zone.pack(fill="both", expand=True)
        self.status_label.configure(text="", text_color=COLORS["text"])
        self.detail_label.configure(text="")
        self.progress.set(0)
        self.extract_btn.configure(
            text="Extract All" if count > 1 else "Extract Text",
            state="normal",
            command=self.extract_batch
        )

    def extract_batch(self):
        """Extract text from all loaded PDFs."""
        if not hasattr(self, 'pdf_paths') or not self.pdf_paths:
            return

        self.extract_btn.configure(state="disabled")
        self.drop_zone.pack_forget()
        self.status_frame.pack(fill="both", expand=True)
        self.status_label.configure(text="Processing batch...")
        self.progress.set(0)
        self.update()

        def do_batch():
            total = len(self.pdf_paths)
            done = 0
            errors = 0
            permission_error = False

            for i, pdf_path in enumerate(self.pdf_paths):
                self.after(0, lambda p=pdf_path.name, n=i+1, t=total:
                    self.status_label.configure(text=f"[{n}/{t}] {p}"))
                self.after(0, lambda n=i, t=total: self.progress.set(n / t))

                try:
                    doc = fitz.open(str(pdf_path))
                    text, has_text = extract_text_native(doc, self.remove_watermarks_var.get())

                    if not has_text and self.tesseract_path:
                        text = extract_text_ocr(doc, self.tesseract_path)

                    doc.close()

                    ext = self.format_var.get()
                    if self.output_dir:
                        output_path = self.output_dir / (pdf_path.stem + ext)
                    else:
                        output_path = pdf_path.with_suffix(ext)
                    with open(output_path, "w", encoding="utf-8") as f:
                        f.write(text)
                    done += 1
                except PermissionError:
                    print(f"Permission denied: {pdf_path}")
                    errors += 1
                    permission_error = True
                except Exception as e:
                    print(f"Error processing {pdf_path}: {e}")
                    errors += 1

            self.after(0, lambda d=done, e=errors, p=permission_error:
                self.show_batch_success(d, e, p))

        threading.Thread(target=do_batch, daemon=True).start()

    def show_batch_success(self, done: int, errors: int, permission_error: bool = False):
        self.progress.set(1)
        if errors == 0:
            self.status_label.configure(text=f"Done! {done} files converted", text_color=COLORS["success"])
        else:
            self.status_label.configure(text=f"{done} converted, {errors} failed", text_color=COLORS["warning"])

        if permission_error:
            self.detail_label.configure(text="Permission denied - don't use C:\\ root")
        elif self.output_dir:
            self.detail_label.configure(text=f"Saved to {self.output_dir.name}")
        else:
            self.detail_label.configure(text="Saved next to originals")

        self.extract_btn.configure(text="Done", state="disabled")
        # Reset for next batch
        self.pdf_paths = []

    def extract_text(self):
        if not self.pdf_path:
            return

        self.extract_btn.configure(state="disabled")
        self.drop_zone.pack_forget()
        self.status_frame.pack(fill="both", expand=True)
        self.status_label.configure(text="Opening PDF...")
        self.progress.set(0)
        self.update()

        def do_extract():
            try:
                doc = fitz.open(str(self.pdf_path))
                total_pages = len(doc)

                self.after(0, lambda: self.status_label.configure(
                    text=f"Checking for native text ({total_pages} pages)..."
                ))

                # Try native extraction first
                text, has_text = extract_text_native(doc, self.remove_watermarks_var.get())

                if has_text:
                    self.after(0, lambda: self.status_label.configure(
                        text="Native text found!"
                    ))
                    self.after(0, lambda: self.progress.set(1))
                else:
                    # Need OCR
                    if not self.tesseract_path:
                        self.after(0, lambda: self.show_error(
                            "No text found and Tesseract not installed.\nInstall Tesseract for OCR support."
                        ))
                        doc.close()
                        return

                    self.after(0, lambda: self.status_label.configure(
                        text="No native text. Running OCR..."
                    ))

                    def update_progress(current, total):
                        self.after(0, lambda: self.progress.set(current / total))
                        self.after(0, lambda: self.detail_label.configure(
                            text=f"Page {current} of {total}"
                        ))

                    text = extract_text_ocr(doc, self.tesseract_path, update_progress)

                doc.close()

                # Save output
                ext = self.format_var.get()
                output_path = self.pdf_path.with_suffix(ext)

                with open(output_path, "w", encoding="utf-8") as f:
                    f.write(text)

                self.after(0, lambda: self.show_success(output_path))

            except Exception as e:
                self.after(0, lambda: self.show_error(str(e)))

        threading.Thread(target=do_extract, daemon=True).start()

    def show_success(self, output_path: Path):
        self.status_label.configure(text="Done!", text_color=COLORS["success"])
        self.detail_label.configure(text=f"Saved to {output_path.name}")
        self.progress.set(1)

        self.extract_btn.configure(
            text="Open File",
            state="normal",
            command=lambda: os.startfile(str(output_path))
        )

    def show_error(self, message: str):
        self.status_label.configure(text="Error", text_color="#ef4444")
        self.detail_label.configure(text=message)
        self.extract_btn.configure(state="normal", text="Try Again")


def main():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")

    app = PDF2TextApp()
    app.mainloop()


if __name__ == "__main__":
    main()
