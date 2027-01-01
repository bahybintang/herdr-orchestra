"""Makes the pictures about four times smaller, with no difference to see: small.py <folder>"""

import glob, sys
from PIL import Image

for f in [
    *glob.glob(f"{sys.argv[1]}/*.png"),
    *glob.glob(f"{sys.argv[1]}/../../preview.png"),
    *glob.glob(f"{sys.argv[1]}/../../modules/*/preview.png"),
]:
    i = Image.open(f)
    if i.mode != "P":
        i.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(f, optimize=True)
