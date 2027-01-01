"""The logo is the small window's sphere, caught at one moment:   python assets/make_logo.py"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PIL import Image  # noqa: E402

from core.orb import Orb  # noqa: E402


def sphere(size: int, fill: float, power: float) -> Image.Image:
    """Drawn bigger, then scaled down. `fill`: how much of the picture the sphere takes."""
    big = max(size * 2, 256)
    orb = Orb(big, big / 2 * fill)
    orb.t = 8.3
    return orb.draw(.01, .28, (70, 150, 255), 1, power).resize((size, size), Image.LANCZOS)


logo = sphere(640, .86, 1.15)
logo.save(HERE / "roboo.png", optimize=True)
for other in ("web", "docs"):
    logo.save(HERE.parent / other / "logo.png", optimize=True)
small = [sphere(n, .97 if n < 64 else .92, 1.6 if n < 64 else 1.25) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)]
small[-1].save(HERE / "icon.ico", sizes=[i.size for i in small], append_images=small[:-1])
