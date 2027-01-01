"""The logo is the robot of web/robot.js, looking straight ahead:   python assets/make_logo.py
Needs playwright with its Chromium, on the developer's computer only."""
import base64
import io
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
with sync_playwright() as p:
    page = p.chromium.launch().new_page()
    page.goto((HERE / "logo.html").as_uri())

    def robot(size: int, fill: float) -> Image.Image:
        """Drawn bigger, then scaled down. `fill`: how much of the picture the head takes."""
        big = max(size * 2, 512)
        url = page.evaluate("([n, f]) => { HUD.still(c, n, f); return c.toDataURL() }", [big, fill])
        return Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).resize((size, size), Image.LANCZOS)

    logo = robot(640, .96)
    small = [robot(n, .99) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
logo.save(HERE / "roboo.png", optimize=True)
for other in ("web", "docs"):
    logo.save(HERE.parent / other / "logo.png", optimize=True)
small[-1].save(HERE / "icon.ico", sizes=[i.size for i in small], append_images=small[:-1])
