# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "pillow-heif"]
# ///
"""THROWAWAY - find which image sizes/formats the Jev decisions endpoint accepts."""
import base64, io, json, urllib.error, urllib.request
from PIL import Image
import luna_fix as lf
key = lf.env()["OPENROUTER_API_KEY"]
def call(state, extra=None):
    body = {"model": "typesafe/jev-1.14", "state": state, "questions": {"q": {"type": "noul", "instructions": "Does the image show a letter?"}}} | (extra or {})
    req = urllib.request.Request("https://openrouter.ai/api/alpha/decisions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=120).read()); return f"OK noul={r['answers']['q'].get('noul')} cost={r['usage'].get('cost')}"
    except urllib.error.HTTPError as e:
        return f"{e.code} {e.read().decode()[:160]}"
def b64(size, fmt="PNG"):
    im = Image.open("out/jev/map_00.png").convert("RGB").resize(size); buf = io.BytesIO(); im.save(buf, fmt); return base64.b64encode(buf.getvalue()).decode()
for size in [(256, 256), (512, 512), (1024, 1024)]:
    print("state image_url", size, call(["Image:", {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64(size)}}]))
print("assets 512 png", call("The image is asset img1: [img1]", {"assets": {"img1": {"format": "png", "data_base64": b64((512, 512)), "type": "image"}}}))
print("assets 512 jpg", call("The image is asset img1: [img1]", {"assets": {"img1": {"format": "jpg", "data_base64": b64((512, 512), "JPEG"), "type": "image"}}}))
