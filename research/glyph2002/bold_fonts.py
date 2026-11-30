"""Which installed bold Ming fits the heading bitmaps: mean best-shift IoU of the known characters per candidate font."""
import sys, json
here = sys.argv[0].rsplit("/", 1)[0]
src = open(here + "/decode_all.py").read().split("# glyphs to decode")[0]
sys.argv = ["x", "data/ccli/pdf/glyph.pdf", "data/ccli/glyph2002_glyphs.json", "/dev/null"]
exec(src)
gm = json.load(open("data/ccli/glyph2002_glyphs.json", encoding="utf-8"))
bold = json.load(open(here + "/bold_glyphs.json", encoding="utf-8"))
C = {"DFMingLight (DFFN_M3)": ("/Library/Fonts/DFFN_M3.ttc", 0), "DFMingMedium (DFT_M5)": ("/Library/Fonts/DFT_M5.ttc", 0),
     "DFMingBold (DFT_M7)": ("/Library/Fonts/DFT_M7.ttc", 0), "DFLiSong-Md (DFT_N5)": ("/Library/Fonts/DFT_N5.ttc", 0),
     "DFLiSong-Bd (DFT_N7)": ("/Library/Fonts/DFT_N7.ttc", 0), "DFTMingW5": ("/Library/Fonts/DFT_TM5.ttc", 0),
     "DFTMingW7": ("/Library/Fonts/DFT_TM7.ttc", 0), "MingLiU 3.21": ("data/external/winxp-sp3-tw/I386/mingliu.ttc", 0)}
def corr(q, c, rr):
    Fq = np.fft.rfft2(q); Fc = np.fft.rfft2(c)
    x = np.fft.irfft2(Fq * np.conj(Fc), s=q.shape)
    w = np.concatenate([x[:, :rr + 1], x[:, -rr:]], 1); w = np.concatenate([w[:rr + 1], w[-rr:]], 0)
    i = w.max(); return i / (q.sum() + c.sum() - i)
res = {}
items = [(k, v) for k, v in bold.items() if gm.get(k, {}).get("char", "").strip() and ord(gm[k]["char"]) > 0x2E80]
for name, (path, idx) in C.items():
    face = freetype.Face(path, idx); s = []
    for k, v in items:
        ch = gm[k]["char"]; ppem = v["ppem"]; frame(ppem)
        q = bitmap(v["xref"], ppem).astype(np.float32); c = render(face, ord(ch), ppem)
        if c is None: continue
        s.append(corr(q, c.astype(np.float32), max(4, ppem // 12)))
    res[name] = (round(float(np.mean(s)), 3), round(float(np.median(s)), 3), len(s))
    print(name, res[name], flush=True)
