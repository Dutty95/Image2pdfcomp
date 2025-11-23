import os
import img2pdf
from tkinter import Tk, Label, Button, Entry, Text, Scrollbar, filedialog, StringVar, messagebox, END, Frame, BOTH
from PIL import Image
from io import BytesIO

TARGET_PDF_SIZE_MB = 2.0
SKIP_THRESHOLD_KB = 10  # Lower threshold since we need smaller files

def calculate_target_size_per_image(num_images, target_pdf_mb):
    """Calculate target size per image based on total PDF size goal"""
    target_pdf_kb = target_pdf_mb * 1024
    # Leave some buffer for PDF overhead (about 10%)
    available_kb = target_pdf_kb * 0.9
    return max(8, available_kb / num_images)  # Minimum 8KB per image

def compress_to_target_advanced(img, target_kb):
    """Enhanced compression with better algorithms"""
    quality = 75  # Start lower
    scale = 1.0
    min_quality = 15  # More aggressive minimum
    min_scale = 0.3   # More aggressive scaling
    
    # Pre-process: Convert to RGB and optimize
    if img.mode in ('RGBA', 'LA', 'P'):
        # Create white background for transparent images
        background = Image.new('RGB', img.size, (255, 255, 255))
        if img.mode == 'P':
            img = img.convert('RGBA')
        if img.mode in ('RGBA', 'LA'):
            background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
        img = background
    
    # Try different approaches
    best_result = None
    best_size = float('inf')
    
    approaches = [
        {'format': 'JPEG', 'optimize': True, 'progressive': True},
        {'format': 'JPEG', 'optimize': True, 'progressive': False},
    ]
    
    for approach in approaches:
        current_quality = quality
        current_scale = scale
        
        while current_quality >= min_quality and current_scale >= min_scale:
            temp_io = BytesIO()
            
            # Resize image
            width = max(1, int(img.width * current_scale))
            height = max(1, int(img.height * current_scale))
            resized_img = img.resize((width, height), Image.Resampling.LANCZOS)
            
            # Additional optimization for very small targets
            if target_kb < 15:
                # Convert to grayscale for very aggressive compression
                resized_img = resized_img.convert('L').convert('RGB')
            
            try:
                resized_img.save(temp_io, quality=current_quality, **approach)
                size_kb = len(temp_io.getvalue()) / 1024
                
                if size_kb <= target_kb:
                    if size_kb < best_size:
                        best_result = temp_io.getvalue()
                        best_size = size_kb
                    break
                
                # Adjust parameters more aggressively
                if size_kb > target_kb * 2:
                    current_quality -= 15
                    current_scale -= 0.1
                elif size_kb > target_kb * 1.3:
                    current_quality -= 8
                    current_scale -= 0.05
                else:
                    current_quality -= 3
                    current_scale -= 0.02
                    
            except Exception:
                break
                
        if best_result is not None:
            break
    
    return best_result if best_result is not None else compress_fallback(img, target_kb)

def compress_fallback(img, target_kb):
    """Fallback compression method for difficult cases"""
    # Very aggressive approach
    temp_io = BytesIO()
    
    # Start with very small dimensions
    max_dimension = min(img.width, img.height)
    scale_factor = min(1.0, (target_kb * 50) / max_dimension)  # Rough heuristic
    
    new_width = max(50, int(img.width * scale_factor))
    new_height = max(50, int(img.height * scale_factor))
    
    resized_img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
    
    # Convert to grayscale if needed for extreme compression
    if target_kb < 12:
        resized_img = resized_img.convert('L').convert('RGB')
    
    resized_img.save(temp_io, format="JPEG", quality=20, optimize=True)
    return temp_io.getvalue()

def compress_images_and_create_pdf(input_folder, output_pdf, target_size_mb, log_box):
    supported_formats = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".webp")
    image_files = sorted([
        os.path.join(input_folder, f)
        for f in os.listdir(input_folder)
        if f.lower().endswith(supported_formats)
    ])

    if not image_files:
        messagebox.showerror("Error", "No valid images found in the selected folder.")
        return

    # Calculate target size per image
    target_kb_per_image = calculate_target_size_per_image(len(image_files), target_size_mb)
    
    temp_folder = os.path.join(input_folder, "_compressed_output")
    os.makedirs(temp_folder, exist_ok=True)

    compressed_images = []
    total_compressed_size = 0
    skipped_images = 0

    log_box.insert(END, f"Found {len(image_files)} image(s).\n")
    log_box.insert(END, f"Target PDF size: {target_size_mb}MB\n")
    log_box.insert(END, f"Target per image: {target_kb_per_image:.1f}KB\n")
    log_box.insert(END, "Starting compression...\n\n")
    log_box.update()

    for i, img_path in enumerate(image_files, start=1):
        try:
            log_box.insert(END, f"[{i}/{len(image_files)}] {os.path.basename(img_path)}\n")
            log_box.update()

            img = Image.open(img_path)
            original_size_kb = os.path.getsize(img_path) / 1024

            # Adjust target based on remaining budget
            remaining_images = len(image_files) - i + 1
            remaining_budget_kb = (target_size_mb * 1024 * 0.9) - total_compressed_size
            adjusted_target = max(8, remaining_budget_kb / remaining_images)

            if original_size_kb <= SKIP_THRESHOLD_KB and original_size_kb <= adjusted_target:
                log_box.insert(END, f"  → Using original ({original_size_kb:.1f}KB)\n")
                temp_path = os.path.join(temp_folder, f"{i:04d}_original.jpg")
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                img.save(temp_path, format="JPEG", quality=85, optimize=True)
                compressed_images.append(temp_path)
                total_compressed_size += original_size_kb
                continue

            compressed_bytes = compress_to_target_advanced(img, min(target_kb_per_image, adjusted_target))
            temp_path = os.path.join(temp_folder, f"{i:04d}_compressed.jpg")
            
            with open(temp_path, "wb") as f:
                f.write(compressed_bytes)

            final_size_kb = len(compressed_bytes) / 1024
            total_compressed_size += final_size_kb
            compressed_images.append(temp_path)
            
            log_box.insert(END, f"  → Compressed to {final_size_kb:.1f}KB\n")
            
            # Show running total
            if i % 10 == 0:
                estimated_final = (total_compressed_size / i) * len(image_files) / 1024
                log_box.insert(END, f"  Running estimate: {estimated_final:.1f}MB\n")

        except Exception as e:
            skipped_images += 1
            log_box.insert(END, f"  ✖ Error: {str(e)}\n")
        
        log_box.update()
        log_box.see(END)

    if not compressed_images:
        messagebox.showerror("Error", "No images were successfully compressed.")
        return

    log_box.insert(END, f"\nTotal compressed size: {total_compressed_size:.1f}KB\n")
    log_box.insert(END, "Creating PDF...\n")
    log_box.update()

    try:
        with open(output_pdf, "wb") as f:
            f.write(img2pdf.convert(compressed_images))

        final_size_mb = os.path.getsize(output_pdf) / (1024 * 1024)
        log_box.insert(END, f"\n✅ PDF created!\n")
        log_box.insert(END, f"Final size: {final_size_mb:.2f}MB\n")
        log_box.insert(END, f"Target: {target_size_mb}MB\n")
        log_box.insert(END, f"Images processed: {len(compressed_images)}\n")
        log_box.insert(END, f"Skipped: {skipped_images}\n")
        
        if final_size_mb <= target_size_mb:
            messagebox.showinfo("Success", f"PDF created successfully!\nSize: {final_size_mb:.2f}MB (Target: {target_size_mb}MB)")
        else:
            messagebox.showwarning("Size Warning", f"PDF created but larger than target!\nSize: {final_size_mb:.2f}MB (Target: {target_size_mb}MB)")

    except Exception as e:
        messagebox.showerror("PDF Error", f"Failed to create PDF:\n{e}")

# GUI
class PDFCompressorGUI:
    def __init__(self, master):
        self.master = master
        master.title("Advanced PDF Compressor - 2MB Target")
        master.geometry("650x580")

        # Target size
        Label(master, text="Target PDF Size (MB):").pack(anchor="w", padx=10, pady=(10, 0))
        self.target_size_var = StringVar(value="2.0")
        Entry(master, textvariable=self.target_size_var, width=10).pack(anchor="w", padx=10)

        # Input folder
        self.input_var = StringVar()
        Label(master, text="Select Folder with Images:").pack(anchor="w", padx=10, pady=(10, 0))
        Entry(master, textvariable=self.input_var, width=70).pack(padx=10)
        Button(master, text="Browse", command=self.browse_input).pack(padx=10, pady=5)

        # Output file
        self.output_var = StringVar()
        Label(master, text="Select Output PDF Location:").pack(anchor="w", padx=10, pady=(10, 0))
        Entry(master, textvariable=self.output_var, width=70).pack(padx=10)
        Button(master, text="Save As", command=self.browse_output).pack(padx=10, pady=5)

        # Log area
        Label(master, text="Progress Log:").pack(anchor="w", padx=10, pady=(10, 0))
        log_frame = Frame(master)
        log_frame.pack(padx=10, pady=(0, 10), fill=BOTH, expand=True)
        self.log_box = Text(log_frame, height=18, wrap="word")
        self.log_box.pack(side="left", fill=BOTH, expand=True)
        scrollbar = Scrollbar(log_frame, command=self.log_box.yview)
        scrollbar.pack(side="right", fill="y")
        self.log_box.config(yscrollcommand=scrollbar.set)

        # Start button
        Button(master, text="Start Compression", bg="#4CAF50", fg="white", 
               command=self.start_process, font=("Arial", 10, "bold")).pack(pady=5)

    def browse_input(self):
        folder = filedialog.askdirectory()
        if folder:
            self.input_var.set(folder)

    def browse_output(self):
        output_path = filedialog.asksaveasfilename(
            defaultextension=".pdf", 
            filetypes=[("PDF files", "*.pdf")]
        )
        if output_path:
            self.output_var.set(output_path)

    def start_process(self):
        input_folder = self.input_var.get()
        output_pdf = self.output_var.get()
        
        try:
            target_size = float(self.target_size_var.get())
            if target_size <= 0:
                raise ValueError("Target size must be positive")
        except ValueError:
            messagebox.showerror("Invalid Input", "Please enter a valid target size in MB")
            return
            
        self.log_box.delete(1.0, END)

        if not input_folder or not output_pdf:
            messagebox.showwarning("Missing Info", "Please select both input folder and output PDF path.")
            return

        compress_images_and_create_pdf(input_folder, output_pdf, target_size, self.log_box)

# Run
if __name__ == "__main__":
    root = Tk()
    app = PDFCompressorGUI(root)
    root.mainloop()