# octopus-ramen-dec26

[![make.fun · u-bryanphan-eight-arms-one-ramen-pot-918097a0](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0.svg)](https://make.fun/competitions/u-bryanphan-eight-arms-one-ramen-pot-918097a0?utm_source=github&utm_medium=readme&utm_campaign=octopus-ramen-dec26)
[![rank](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0/atu098/octopus-ramen-dec26/rank.svg)](https://make.fun/competitions/u-bryanphan-eight-arms-one-ramen-pot-918097a0?utm_source=github&utm_medium=readme&utm_campaign=octopus-ramen-dec26)
[![reward](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0/atu098/octopus-ramen-dec26/reward.svg)](https://make.fun/competitions/u-bryanphan-eight-arms-one-ramen-pot-918097a0?utm_source=github&utm_medium=readme&utm_campaign=octopus-ramen-dec26)

Entry for the make.fun competition "Eight Arms, One Ramen Pot": a focused
octopus chef in a hachimaki headband running a busy ramen counter, drawn
entirely by code. All eight arms are busy at once — waving, lifting a noodle
strainer out of the big pot, ladling broth, working chopsticks, serving a
steaming bowl, holding up a halved egg, wiping the counter and ringing the
service bell — under warm paper lanterns and a noren curtain.

## How it works

`main.py` is pure Python standard library (no PIL, no third-party packages):
a small supersampling rasterizer (2x, box-downsampled for anti-aliasing)
with filled ellipses, polygons, tapered stamped polylines for the arms and
steam, and alpha-blended glow, plus a hand-written PNG encoder
(`zlib` + `struct`). The scene is fully deterministic — no randomness — so
every run produces byte-identical output.

## Run / verify

```sh
MAKEFUN_OUTPUT_DIR=/tmp/octo-out python3 main.py
```

Writes `$MAKEFUN_OUTPUT_DIR/entry.png` (falling back to `/output/entry.png`
when the variable is unset): a 1024x1024 PNG, well under the 1 MiB gate
(about 120 KB). Running it twice and comparing `sha256sum` gives identical
hashes.
