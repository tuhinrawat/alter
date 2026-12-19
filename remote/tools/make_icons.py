"""Draws the home-screen icons from Strata's layer-stack logo (favicon.svg geometry), on a dark background."""
import sys
from PIL import Image, ImageDraw
OUT = sys.argv[1]
GREEN = (16, 185, 129, 255)
for size in (180, 192, 512):
    s = 4                                     # draw large, then shrink: smooth edges
    W = size * s
    img = Image.new("RGBA", (W, W), (17, 19, 21, 255))
    d = ImageDraw.Draw(img)
    pad = W * 0.18                            # keep the logo inside the "safe zone" of masked icons
    k = (W - 2 * pad) / 32
    P = lambda x, y: (pad + x * k, pad + y * k)   # noqa: E731
    d.polygon([P(16, 2.38), P(28.42, 9.08), P(16, 15.78), P(3.58, 9.08)], fill=GREEN)
    for y0, alpha in ((14.8, 235), (21.28, 190)):
        col = GREEN[:3] + (alpha,)
        pts = [P(3.58, y0), P(16, y0 + 6.7), P(28.42, y0)]
        d.line(pts, fill=col, width=int(3.67 * k), joint="curve")
        r = 3.67 * k / 2
        for (x, y) in (pts[0], pts[2]):
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    img.resize((size, size), Image.LANCZOS).convert("RGB").save(f"{OUT}/icon-{size}.png")
print("ok")
