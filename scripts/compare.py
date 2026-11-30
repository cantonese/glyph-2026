"""Original vs Typst rebuild: per page, ink agreement at 150 dpi with a 1 px tolerance; overlays for chosen pages
(red = only in the original, blue = only in the rebuild, black = both)."""
import sys, json, numpy as np, pymupdf
from PIL import Image
A = pymupdf.open("inputs/glyph.pdf"); B = pymupdf.open(sys.argv.pop(1))
out_dir = sys.argv[1]; show = {int(v) for v in sys.argv[2].split(",")} if len(sys.argv) > 2 else set()
DPI = 150
def ink(page):
    pm = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.stride)[:, :pm.width] < 128
def dil(a):
    b = a.copy(); b[1:] |= a[:-1]; b[:-1] |= a[1:]; c = b.copy(); c[:, 1:] |= b[:, :-1]; c[:, :-1] |= b[:, 1:]; return c
rows = []
for i in range(len(A)):
    a, b = ink(A[i]), ink(B[i]); h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1]); a, b = a[:h, :w], b[:h, :w]
    miss = (a & ~dil(b)).sum() / max(a.sum(), 1); extra = (b & ~dil(a)).sum() / max(b.sum(), 1)
    rows.append((i + 1, A[i].rect.width - B[i].rect.width, A[i].rect.height - B[i].rect.height, round(float(miss), 4), round(float(extra), 4)))
    if i + 1 in show:
        im = np.full((h, w, 3), 255, np.uint8); im[a & ~b] = (220, 0, 0); im[b & ~a] = (0, 90, 255); im[a & b] = 0
        Image.fromarray(im).save(f"{out_dir}/ov{i + 1:03d}.png")
json.dump(rows, open(f"{out_dir}/compare.json", "w"))
for r in rows: print(*r)
