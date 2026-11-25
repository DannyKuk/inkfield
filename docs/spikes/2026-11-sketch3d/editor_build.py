"""THROWAWAY SPIKE - editor page with the sketch photo underneath and the code trace loaded for fixing.
Usage: uv run editor_build.py sketches/tua.HEIC out/tua-code/layout.json -> out/editor/editor.html"""
# /// script
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
import base64, io, json, sys
from pathlib import Path
import spike
sketch, layout = Path(sys.argv[1]), Path(sys.argv[2])
im = spike.load_image(sketch)
buf = io.BytesIO(); im.convert("RGB").save(buf, "JPEG", quality=70)
W = 80.0; H = W * im.size[1] / im.size[0]
html = (Path(__file__).parent / "editor_template.html").read_text()
html = html.replace("__W__", str(W)).replace("__H__", str(round(H, 2))).replace("__LAYOUT__", layout.read_text()) \
           .replace("__PHOTO__", base64.b64encode(buf.getvalue()).decode())
out = Path(__file__).parent / "out" / "editor"; out.mkdir(parents=True, exist_ok=True)
(out / "editor.html").write_text(html); print(out / "editor.html")
