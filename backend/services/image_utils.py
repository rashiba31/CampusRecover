import os
import uuid
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


def ensure_upload_dir(upload_folder: str) -> Path:
    path = Path(upload_folder)
    path.mkdir(parents=True, exist_ok=True)
    return path


def allowed_file(filename: str) -> bool:
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def save_validated_image(file_storage, upload_folder: str, prefix: str = "item") -> str:
    """
    Securely validate and store an uploaded image.
    Verifies extension, real image magic bytes via Pillow, strips potentially
    malicious trailing payloads by re-saving a clean copy, and generates a UUID name.
    """
    if not file_storage or not file_storage.filename:
        raise ValueError("No image file provided.")

    original_name = secure_filename(file_storage.filename)
    if not allowed_file(original_name):
        raise ValueError("Unsupported file type. Allowed formats: PNG, JPG, JPEG, WEBP.")

    upload_dir = ensure_upload_dir(upload_folder)

    # Validate file contents strictly as an image
    try:
        file_storage.stream.seek(0)
        with Image.open(file_storage.stream) as img:
            img.verify()
        file_storage.stream.seek(0)
        with Image.open(file_storage.stream) as img:
            if img.format not in ALLOWED_FORMATS:
                raise ValueError("Invalid image format detected.")
            # Cap extreme dimensions (defense against decompression bombs)
            img.thumbnail((1600, 1600))
            save_format = "JPEG" if img.format == "JPEG" else img.format
            ext = "jpg" if save_format == "JPEG" else save_format.lower()
            filename = f"{prefix}_{uuid.uuid4().hex}.{ext}"
            dest = upload_dir / filename
            if save_format == "JPEG" and img.mode in ("RGBA", "P", "LA"):
                img = img.convert("RGB")
            img.save(dest, format=save_format, quality=88)
            return filename
    except UnidentifiedImageError as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc
    except OSError as exc:
        raise ValueError("Could not process uploaded image file.") from exc


def remove_uploaded_file(filename: str, upload_folder: str) -> None:
    if not filename:
        return
    # Prevent path traversal
    safe_name = os.path.basename(filename)
    target = Path(upload_folder) / safe_name
    if target.is_file():
        try:
            target.unlink()
        except OSError:
            pass


def generate_item_illustration(
    output_path: Path,
    title: str,
    subtitle: str,
    primary_rgb: tuple,
    accent_rgb: tuple,
    shape: str = "card",
) -> None:
    """
    Generate crisp synthetic sample photographs for seeded demo items so that
    both the UI gallery AND the image similarity matcher operate on real PNG files.
    """
    w, h = 480, 360
    bg = (242, 246, 252)
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    # Soft decorative background bands
    draw.rectangle([0, 0, w, 68], fill=accent_rgb)
    draw.ellipse([w - 140, -40, w + 40, 140], fill=primary_rgb)
    draw.ellipse([-50, h - 120, 110, h + 40], fill=accent_rgb)

    # Main centered object silhouette representing the item category
    cx, cy = w // 2, h // 2 + 8
    shadow = (210, 218, 230)

    if shape == "laptop":
        draw.rounded_rectangle([cx - 108, cy - 68, cx + 108, cy + 52], radius=12, fill=shadow)
        draw.rounded_rectangle([cx - 112, cy - 72, cx + 104, cy + 48], radius=12, fill=primary_rgb)
        draw.rounded_rectangle([cx - 98, cy - 58, cx + 90, cy + 34], radius=6, fill=(224, 242, 254))
        draw.polygon([(cx - 132, cy + 50), (cx + 124, cy + 50), (cx + 140, cy + 68), (cx - 148, cy + 68)], fill=(71, 85, 105))
    elif shape == "bottle":
        draw.rounded_rectangle([cx - 42, cy - 62, cx + 42, cy + 78], radius=24, fill=shadow)
        draw.rounded_rectangle([cx - 46, cy - 66, cx + 38, cy + 74], radius=24, fill=primary_rgb)
        draw.rounded_rectangle([cx - 26, cy - 92, cx + 18, cy - 62], radius=8, fill=accent_rgb)
        draw.rectangle([cx - 46, cy - 10, cx + 38, cy + 20], fill=accent_rgb)
    elif shape == "wallet":
        draw.rounded_rectangle([cx - 92, cy - 52, cx + 96, cy + 62], radius=16, fill=shadow)
        draw.rounded_rectangle([cx - 96, cy - 56, cx + 92, cy + 58], radius=16, fill=primary_rgb)
        draw.rounded_rectangle([cx + 16, cy - 16, cx + 96, cy + 22], radius=8, fill=accent_rgb)
        draw.ellipse([cx + 30, cy - 5, cx + 46, cy + 11], fill=(248, 250, 252))
    elif shape == "phone":
        draw.rounded_rectangle([cx - 50, cy - 88, cx + 56, cy + 84], radius=18, fill=shadow)
        draw.rounded_rectangle([cx - 54, cy - 92, cx + 52, cy + 80], radius=18, fill=primary_rgb)
        draw.rounded_rectangle([cx - 44, cy - 72, cx + 42, cy + 58], radius=8, fill=accent_rgb)
        draw.ellipse([cx - 8, cy + 64, cx + 8, cy + 74], fill=(241, 245, 249))
    elif shape == "headphones":
        draw.arc([cx - 78, cy - 88, cx + 78, cy + 58], start=180, end=360, fill=primary_rgb, width=18)
        draw.rounded_rectangle([cx - 88, cy - 12, cx - 44, cy + 68], radius=18, fill=primary_rgb)
        draw.rounded_rectangle([cx + 44, cy - 12, cx + 88, cy + 68], radius=18, fill=primary_rgb)
        draw.rounded_rectangle([cx - 78, cy + 2, cx - 52, cy + 54], radius=12, fill=accent_rgb)
        draw.rounded_rectangle([cx + 52, cy + 2, cx + 78, cy + 54], radius=12, fill=accent_rgb)
    elif shape == "backpack":
        draw.rounded_rectangle([cx - 74, cy - 70, cx + 78, cy + 82], radius=28, fill=shadow)
        draw.rounded_rectangle([cx - 78, cy - 74, cx + 74, cy + 78], radius=28, fill=primary_rgb)
        draw.rounded_rectangle([cx - 54, cy + 4, cx + 50, cy + 58], radius=14, fill=accent_rgb)
        draw.arc([cx - 32, cy - 102, cx + 28, cy - 52], start=180, end=360, fill=primary_rgb, width=10)
    elif shape == "keys":
        draw.ellipse([cx - 76, cy - 56, cx + 4, cy + 24], outline=primary_rgb, width=14)
        draw.rectangle([cx - 6, cy - 22, cx + 92, cy - 6], fill=primary_rgb)
        draw.rectangle([cx + 48, cy - 6, cx + 62, cy + 22], fill=primary_rgb)
        draw.rectangle([cx + 72, cy - 6, cx + 86, cy + 30], fill=primary_rgb)
        draw.rounded_rectangle([cx - 64, cy + 30, cx + 20, cy + 66], radius=10, fill=accent_rgb)
    elif shape == "calculator":
        draw.rounded_rectangle([cx - 56, cy - 82, cx + 60, cy + 82], radius=14, fill=shadow)
        draw.rounded_rectangle([cx - 60, cy - 86, cx + 56, cy + 78], radius=14, fill=primary_rgb)
        draw.rounded_rectangle([cx - 44, cy - 68, cx + 40, cy - 28], radius=6, fill=(203, 213, 225))
        for r in range(3):
            for c in range(3):
                bx = cx - 42 + c * 28
                by = cy - 10 + r * 26
                draw.rounded_rectangle([bx, by, bx + 20, by + 18], radius=4, fill=accent_rgb)
    elif shape == "idcard":
        draw.rounded_rectangle([cx - 96, cy - 56, cx + 100, cy + 64], radius=14, fill=shadow)
        draw.rounded_rectangle([cx - 100, cy - 60, cx + 96, cy + 60], radius=14, fill=(255, 255, 255), outline=primary_rgb, width=5)
        draw.rectangle([cx - 100, cy - 60, cx + 96, cy - 26], fill=primary_rgb)
        draw.rounded_rectangle([cx - 80, cy - 12, cx - 22, cy + 44], radius=8, fill=accent_rgb)
        draw.rectangle([cx - 6, cy - 8, cx + 76, cy + 4], fill=primary_rgb)
        draw.rectangle([cx - 6, cy + 14, cx + 58, cy + 24], fill=(148, 163, 184))
        draw.rectangle([cx - 6, cy + 32, cx + 40, cy + 40], fill=(148, 163, 184))
    else:
        draw.rounded_rectangle([cx - 72, cy - 72, cx + 76, cy + 76], radius=22, fill=shadow)
        draw.rounded_rectangle([cx - 76, cy - 76, cx + 72, cy + 72], radius=22, fill=primary_rgb)
        draw.rounded_rectangle([cx - 42, cy - 42, cx + 38, cy + 38], radius=12, fill=accent_rgb)

    try:
        font_lg = ImageFont.truetype("arial.ttf", 20)
        font_sm = ImageFont.truetype("arial.ttf", 14)
    except OSError:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    draw.text((22, 16), title[:34], fill=(255, 255, 255), font=font_lg)
    draw.text((22, h - 32), subtitle[:48], fill=(30, 58, 95), font=font_sm)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")
