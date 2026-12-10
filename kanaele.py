import sys, numpy as np; sys.path.insert(0, "/tmp/spp-neu")
from PIL import Image
from spp_zu_tcraft import spp
d = spp.SppDatei(sys.argv[1])
m = d.materialien[0]
g = d.h["texture-cache/%d" % m.uid]["3864292196"]
bilder = []
for k in g:
    if k == "list": continue
    raw = bytes(g[k][()]); meta, _ = spp._qt_kopf(raw)
    a = spp._cache_textur(raw)
    print(k, meta.get("internalFormat"), a.shape, a.reshape(-1, a.shape[-1]).mean(0).round(1))
    v = a[..., :3] if a.shape[-1] >= 3 else np.repeat(a[..., :1], 3, -1)
    if a.shape[-1] in (2, 4, 8) and a.dtype == np.uint8 and meta.get("internalFormat") not in (32856, 35907, 32849):
        pass
    bilder.append((k, Image.fromarray(np.ascontiguousarray(v)).resize((256, 256))))
c = Image.new("RGB", (256 * 5, 256 * 2))
for i, (k, im) in enumerate(bilder[:10]):
    c.paste(im, ((i % 5) * 256, (i // 5) * 256))
c.save("/tmp/udimtest/kanaele.png")
print([k for k, _ in bilder])
print({k: v for k, v in m.roh.items() if k in ("shaderId",)})
print(d.dok.get("projectWorkflow"))
