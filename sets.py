import sys, os; sys.path.insert(0, "/tmp/spp-neu")
from spp_zu_tcraft import spp
from spp_zu_tcraft.texturecraft import TextureCraft, finden
d = spp.SppDatei(sys.argv[1])
os.chdir(os.path.dirname(sys.argv[2]))
t = TextureCraft(finden(), os.path.dirname(sys.argv[2]))
t.raw("project.open", path=os.path.basename(sys.argv[2]))
tc = [s["name"] for s in sorted(t("textureSet.list"), key=lambda s: s["index"])]
t.beenden()
import itertools
for a, b in itertools.zip_longest([m.name for m in d.materialien], tc, fillvalue=""):
    print(("   " if a == b else "!! ") + a.ljust(25) + " | " + b)
