"""Crop the approved logo into a window icon and a multi-size .ico.

The source image is a square: the rounded app icon sits above the 天才程序员 wordmark.
The .ico uses only the icon. The full image stays for the splash screen and README.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets" / "logo-full.jpg"
ICON_BOX = (219, 103, 803, 687)  # icon only, above the wordmark
ICO_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def build() -> None:
    image = Image.open(SOURCE).convert("RGBA")
    full_png = ROOT / "assets" / "logo-full.png"
    image.save(full_png, format="PNG")

    icon = image.crop(ICON_BOX)
    side = max(icon.size)
    square = Image.new("RGBA", (side, side), (7, 11, 36, 255))
    offset = ((side - icon.size[0]) // 2, (side - icon.size[1]) // 2)
    square.paste(icon, offset)
    icon_png = ROOT / "assets" / "logo-icon.png"
    square.save(icon_png, format="PNG")

    master = square.resize((256, 256), Image.Resampling.LANCZOS)
    ico_path = ROOT / "assets" / "logo.ico"
    master.save(ico_path, format="ICO", sizes=ICO_SIZES)

    package_assets = ROOT / "src" / "genius_coder" / "assets"
    package_assets.mkdir(parents=True, exist_ok=True)
    for path in (full_png, icon_png, ico_path):
        target = package_assets / path.name
        target.write_bytes(path.read_bytes())
    print(f"icon {icon_png} {square.size}")
    print(f"ico {ico_path}")


if __name__ == "__main__":
    build()
