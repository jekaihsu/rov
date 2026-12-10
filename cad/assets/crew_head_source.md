# Anatomical crew head source

`crew_head_cc0.npz` is a head-and-neck-only excerpt of the official MakeHuman
`hm08` neutral base mesh, fitted and simplified for medium-distance deck scenes.
It contains geometry data only, including the two eye helper spheres; no upstream
application code is included.

- Source repository: <https://github.com/makehumancommunity/makehuman>
- Pinned commit: `a8bc2d54ff0ac92e78ff71431b1023eda42bf482`
- Source OBJ: <https://raw.githubusercontent.com/makehumancommunity/makehuman/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/makehuman/data/3dobjs/base.obj>
- Source OBJ SHA-256: `8e761e6624b8f54536409135d1636da63b32486a90d4897f84e121d144f6fb4c`
- Asset license: **CC0 1.0 Universal**. The OBJ header explicitly records its
  September 2020 CC0 release. The copyright holders recorded there are Data
  Collection AB, Joel Palmius and Jonas Hauquier.
- License statement: <https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/LICENSE.md#c-the-license-for-the-bundled-assets>
- Complete license: [LICENSE-human-head-CC0.txt](LICENSE-human-head-CC0.txt), copied
  without changes from the pinned revision's `LICENSE.ASSETS.md`.

The upstream application's source code is AGPL; the separate bundled base mesh,
proxies, targets, textures and output are explicitly CC0 under sections C and D
of that revision's license statement. No third-party community assets or photos
are used.

Reproduce the excerpt with Blender 4.3.2 (other decimator versions may give a
slightly different vertex order):

```sh
blender -b --python cad/crew_head.py -- --prepare /path/to/base.obj
```

The original `body` faces entirely above source `y=5.9` are extracted and
symmetrically reduced to approximately 2,800 triangles. A neck continuation
extends the cut under the shirt. The two existing eye helper spheres are retained.
The saved excerpt has 2,874 skin triangles and 280 eye-shell triangles.
`build_head(spec)` adds 120 original iris triangles, applies one uniform physical
scale and subtle per-character width/skin/hair differences, and binds the face
to `Head`, with a smooth `Torso` / `Neck` / `Head` transition below the jaw. The final replacement totals **3,274 triangles**, including eyes and
neck. The generator builds offline from the checked-in excerpt.
