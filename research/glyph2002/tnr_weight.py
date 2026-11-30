import sys, json
here = sys.argv[0].rsplit("/", 1)[0]
src = open(here + "/decode_all.py").read().split("# glyphs to decode")[0]
sys.argv = ["x", "data/ccli/pdf/glyph.pdf", "data/ccli/glyph2002_glyphs.json", "/dev/null"]
exec(src)
from font_decomposition.typst2002 import classify_type3
from font_decomposition.glyph2002 import bitmap_hash
gm = json.load(open("data/ccli/glyph2002_glyphs.json", encoding="utf-8"))
fam = classify_type3(doc, gm)
R = freetype.Face("/System/Library/Fonts/Supplemental/Times New Roman.ttf"); B = freetype.Face("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf")
def corr(q, c, rr):
    x = np.fft.irfft2(np.fft.rfft2(q) * np.conj(np.fft.rfft2(c)), s=q.shape)
    w = np.concatenate([x[:, :rr + 1], x[:, -rr:]], 1); w = np.concatenate([w[:rr + 1], w[-rr:]], 0)
    i = w.max(); return i / (q.sum() + c.sum() - i)
for fx, (f, v) in fam.items():
    if not f.startswith("tnr"): continue
    cp = int(re.search(r"/CharProcs\s+(\d+) 0 R", doc.xref_object(fx)).group(1))
    res = []
    for x in {int(t) for t in re.findall(r"\s(\d+) 0 R", doc.xref_object(cp))}:
        e = gm.get(bitmap_hash(doc, x))
        if not e or not e["char"].strip(): continue
        ppem = int(re.search(r"at (\d+) px", e["source"]).group(1)) if "px/em" in e["source"] else None
        if not ppem: continue
        frame(ppem); q = bitmap(x, ppem).astype(np.float32)
        r = [round(float(corr(q, render(F, ord(e["char"]), ppem).astype(np.float32), max(3, ppem // 12))), 2) for F in (R, B)]
        res.append((e["char"], r))
    print(fx, f, res)
