import sys; sys.path.insert(0, "/tmp/spp-neu")
from spp_zu_tcraft import spp
d = spp.SppDatei(sys.argv[1])
for m in d.materialien:
    st = m.roh["stacks"]
    print(m.name, "uid", m.uid, "stacks:", len(st))
    for s in st:
        print("   ", {k: (v if not isinstance(v, (dict, list)) else type(v).__name__) for k, v in s.items()})
        items = s["stack"]["items"]
        print("    oben->unten:", [ (it.get("label"), it.get("enabled")) for it in reversed(items)][:20])
print(list(d.h["texture-cache"].keys()))
import h5py
for k in d.h["texture-cache"]:
    if k == "header": continue
    print(k, list(d.h["texture-cache"][k].keys()))
print([k for k in d.h["editor"].keys()])
