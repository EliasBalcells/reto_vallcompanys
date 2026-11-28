"""Converteix un logo (blanc sobre fons de color) en un bitmap de 2 bits per al rellotge.

Ús:
    python3 scripts/logo_a_bitmap.py logo.png [alçada_px] [--preview vista.png]

Genera watch_chatbot/watch_logo.h (alçada múltiple de 6 i amplada parella: la pantalla AMOLED només accepta finestres de dibuix alineades). Cada pixel guarda 4 nivells (0 = fons, 3 = blanc) i es comprimeix per ratxes
(~10 KB); el rellotge els barreja amb el color de fons: vores suaus.
Cal Pillow (`python3 -c "import PIL"`).
"""
import os
import sys

from PIL import Image

LEVELS = 4
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "watch_chatbot", "watch_logo.h")


def build(path, height, preview):
    image = Image.open(path).convert("RGB")
    background = image.getpixel((2, 2))  # the corner is pure background
    lum = lambda rgb: 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    low, high = lum(background), 255.0

    # Alpha = how white a pixel is, between the background and pure white.
    alpha = Image.new("L", image.size)
    alpha.putdata([max(0, min(255, int(255 * (lum(px) - low) / (high - low)))) for px in image.getdata()])

    box = alpha.point(lambda v: 255 if v > 40 else 0).getbbox()
    alpha = alpha.crop(box)
    height = max(6, (height // 6) * 6)  # the watch draws it in blocks of 6 rows
    width = round(alpha.width * height / alpha.height)
    width += width % 2  # and needs an even width
    alpha = alpha.resize((width, height), Image.LANCZOS)

    levels = [min(LEVELS - 1, round(v / 255 * (LEVELS - 1))) for v in alpha.getdata()]
    # Run-length coding per row: one byte = level (2 bits) + run length - 1 (6 bits).
    # Runs never cross a row, so the watch can decode a row at a time.
    encoded = bytearray()
    for r in range(height):
        row = levels[r * width:(r + 1) * width]
        c = 0
        while c < width:
            level, n = row[c], 1
            while c + n < width and row[c + n] == level and n < 64:
                n += 1
            encoded.append((level << 6) | (n - 1))
            c += n

    # Check that decoding gives back exactly the quantized image.
    decoded, pos = [], 0
    while len(decoded) < len(levels):
        code = encoded[pos]
        decoded.extend([code >> 6] * ((code & 0x3F) + 1))
        pos += 1
    assert decoded == levels, "RLE round trip failed"

    rows = []
    for i in range(0, len(encoded), 16):
        rows.append("  " + ", ".join(f"0x{b:02X}" for b in encoded[i:i + 16]))
    header = f"""// Generat per scripts/logo_a_bitmap.py: no editar a mà.
// Logo de {width}x{height} px amb 4 nivells (0 = fons, 3 = blanc), comprimit per ratxes:
// cada byte = nivell (2 bits) + longitud de la ratxa - 1 (6 bits); una fila no creua mai l'altra.
#pragma once
#include <stdint.h>

const int LOGO_WIDTH = {width};
const int LOGO_HEIGHT = {height};
const uint8_t LOGO_BACKGROUND_RGB[3] = {{{background[0]}, {background[1]}, {background[2]}}};
const uint8_t LOGO_RLE[] = {{
{(','+chr(10)).join(rows)}
}};
"""
    open(OUT, "w").write(header)
    print(f"{OUT}: {width}x{height}, fons RGB{background}, {len(encoded)} bytes (sense comprimir: {len(levels) // 4})")

    if preview:
        screen = Image.new("RGB", (410, 502), background)
        palette = [tuple(round(background[c] + (255 - background[c]) * k / (LEVELS - 1)) for c in range(3)) for k in range(LEVELS)]
        logo = Image.new("RGB", (width, height))
        logo.putdata([palette[v] for v in levels])
        screen.paste(logo, ((410 - width) // 2, 36))
        screen.save(preview)
        print("vista prèvia:", preview)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    preview = sys.argv[sys.argv.index("--preview") + 1] if "--preview" in sys.argv else None
    if preview in args:
        args.remove(preview)
    build(args[0], int(args[1]) if len(args) > 1 else 330, preview)
