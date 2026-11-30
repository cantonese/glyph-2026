import sys, numpy as np, freetype
here = sys.argv[0].rsplit("/", 1)[0]; args = sys.argv[1:]; sys.argv = ["x"]; sys.path.insert(0, here)
import match
from scipy.ndimage import binary_dilation
face = freetype.Face(args[0], int(args[1]) if len(args) > 1 else 0)
N, BY, OX = 220, 150, 30
def render(ch, em, mono=True):
    face.set_pixel_sizes(0, em)
    face.load_char(ch, freetype.FT_LOAD_RENDER | (freetype.FT_LOAD_TARGET_MONO if mono else 0)); g = face.glyph; bm = g.bitmap
    if bm.pixel_mode == 1:
        a = np.array([np.unpackbits(np.array(bm.buffer[r * bm.pitch:(r + 1) * bm.pitch], np.uint8))[:bm.width] for r in range(bm.rows)], bool)
    else:
        a = np.array(bm.buffer, np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width] > 127
    cv = np.zeros((N, N), bool); t, l = BY - g.bitmap_top, OX + g.bitmap_left; cv[t:t + bm.rows, l:l + bm.width] = a[:N - t, :N - l]; return cv
def query(x):
    q, _ = match.type3_bitmap(x); c = np.zeros((N, N), bool); c[BY - 100:BY + 28, OX - 12:OX + 116] = q; return c
def fft_best(q, c):
    qf, cf = q.astype(np.float32), c.astype(np.float32)
    inter = np.fft.irfft2(np.fft.rfft2(qf) * np.conj(np.fft.rfft2(cf)), s=q.shape); i = inter.max()
    return float(i / (qf.sum() + cf.sum() - i))
def thick(c, bx, by): return binary_dilation(c, structure=np.ones((by + 1, bx + 1), bool)) if (bx or by) else c
for x, ch in ((7763, "部"), (7743, "件"), (7817, "原"), (7806, "碼"), (7742, "同"), (7780, "字")):
    q = query(x)
    plain = max((fft_best(q, render(ch, em)), em) for em in range(54, 80))
    bold = max((fft_best(q, thick(render(ch, em), bx, by)), em, bx, by) for em in range(54, 80) for bx in (0, 1, 2) for by in (0, 1))
    print(f"{ch}: IoU {plain[0]:.3f} at {plain[1]} px/em | thickened best {bold[0]:.3f} at {bold[1]} (+{bold[2]},+{bold[3]}) | ink {q.sum()} vs {render(ch, plain[1]).sum()}")
