# Third-party notices

## SubCraft – layout of `paint/scene.assbin`

The mesh reader in `spp_zu_tcraft/spp.py` was written for this project. The binary layout it reads
(header, node tree, mesh records, material properties) follows the description in SubCraft:
https://github.com/Aalzard/subcraft

```
MIT License

Copyright (c) Aalzard and the SubCraft contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## TextureCraft – how Painter lays brush dabs

How brush strokes are replayed in `spp_zu_tcraft/masken.py` (dabs on the surface under the pen, reach measured along
the surface with the falloff for surfaces lying off it, culling by the turn from the dab's normal, brush size as a
diameter in the normalised scene) follows the rules measured and documented in the TextureCraft project's import of
project files (`crates/paint/src/raster.rs`, `crates/engine/src/import_replay.rs`, `crates/import/src/replay/brush.rs`):
https://github.com/storytold/texturecraft (pull request 521). The code here was written for this project in Python.

TextureCraft is licensed under the Apache License, Version 2.0: https://www.apache.org/licenses/LICENSE-2.0

## Libraries in the built program

PySide6 / Qt (LGPL-3.0), NumPy (BSD-3-Clause), h5py (BSD-3-Clause) with HDF5 (BSD-style),
python-lz4 (BSD-3-Clause), Pillow (MIT-CMU). Their licences are included in the installed program folder.

## spp-to-pawpaint – blend mode ids, emissive channel

The table of Painter blend mode ids in `spp_zu_tcraft/zerlegen.py` and the emissive channel bit in
`spp_zu_tcraft/spp.py` follow what spp-to-pawpaint measured: https://github.com/zayphir/spp-to-pawpaint
The code here was written for this project in Python.

```
MIT License

Copyright (c) zayphir

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
