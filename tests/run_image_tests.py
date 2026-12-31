#!/usr/bin/env python3
"""Decodes image files with `imgdump` and compares each pixel with Pillow's.

Each file passes if both decoders give the same RGBA pixels (fully transparent pixels count as
the same whatever their color), or both refuse it. PNG files named
`x...` (PngSuite's corrupt files) pass if they are refused. Files in a `crashers` directory (libpng's crash tests) pass if `imgdump` gives any answer without crashing. Pillow's result
is brought to 8-bit RGBA the way this crate does it: 16-bit samples keep their high byte, and a
`tRNS` color becomes transparent. Files named in the expected-differences list below are reported
apart, each with its reason.

`--webp` also makes WebP files with Pillow (lossy at several qualities, sizes, filter strengths and
alpha, lossless at every effort, and animated) and compares those.

Usage: run_image_tests.py [--webp] DIR_OR_FILE... [--binary PATH] [-v]
"""
import io, os, subprocess, sys, tempfile

# The reference is libjpeg-turbo's C code. Its SIMD IDCT computes in 16 bits and saturates where
# the C code does not, which shows only on corrupt data whose coefficients run past that range
# (Pillow's hopper_bad_exif.jpg). Set before Pillow loads libjpeg-turbo.
os.environ["JSIMD_FORCENONE"] = "1"

import numpy as np
from PIL import Image, ImageFile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")

# Files where this crate and Pillow differ on purpose.
EXPECTED = {
    # A 32x32 screen whose frame is past the pixel limit. Pillow refuses the file as a
    # decompression bomb; this crate leaves the frame out and shows the empty 32x32 canvas.
    "decompression_bomb.gif": "a frame past the pixel limit: an empty canvas here, refused by Pillow",
    # Arithmetic coding (T.81 annex D) is not implemented: it is rare on the web.
    "testimgari.jpg": "arithmetic-coded: refused here as unsupported",
}


def png_depth(path):
    """The bit depth in a PNG's IHDR, or 0."""
    with open(path, "rb") as f:
        head = f.read(26)
    return head[24] if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) == 26 else 0


def reference(path):
    """Pillow's pixels as (width, height, RGBA bytes), or None if Pillow refuses the file."""
    try:
        im = Image.open(path)
        im.load()
    except OSError as e:
        # A JPEG whose data stops early: this crate shows what was decoded, the way libjpeg
        # does when it is let go on (it decodes the rest from zero bits). Compare with that.
        if "truncated" not in str(e) or not path.lower().endswith((".jpg", ".jpeg", ".webp")):
            return None
        ImageFile.LOAD_TRUNCATED_IMAGES = True
        try:
            im = Image.open(path)
            im.load()
        except Exception:
            return None
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = False
    except Exception:
        return None
    if getattr(im, "is_animated", False):
        im.seek(0)
    w, h = im.size
    mode = im.mode
    if mode in ("I;16", "I;16B", "I"):
        a = np.array(im, dtype=np.uint32)
        bits = 16
        g = (a >> 8).astype(np.uint8) if bits == 16 else a.astype(np.uint8)
        alpha = np.full((h, w), 255, np.uint8)
        t = im.info.get("transparency")
        if isinstance(t, int):
            alpha[a == t] = 0
        rgba = np.stack([g, g, g, alpha], axis=-1)
        return w, h, rgba.tobytes()
    if mode == "CMYK":
        return None
    t = im.info.get("transparency")
    depth = png_depth(path)
    if mode == "L" and isinstance(t, int) and 0 < depth < 8:
        # The spec compares a gray image's tRNS with the sample at its own depth (as libpng
        # does). Pillow compares it with the sample scaled to 8 bits, so it never matches.
        g = np.array(im, dtype=np.uint8)
        alpha = np.where(g == t * (255 // ((1 << depth) - 1)), 0, 255).astype(np.uint8)
        return w, h, np.stack([g, g, g, alpha], axis=-1).tobytes()
    rgba = im.convert("RGBA")
    return w, h, rgba.tobytes()


def clear_transparent(rgba):
    """RGBA bytes with fully transparent pixels made (0, 0, 0, 0): their color is never seen."""
    a = np.frombuffer(rgba, np.uint8).reshape(-1, 4).copy()
    a[a[:, 3] == 0] = 0
    return a.tobytes()


def ours(binary, path):
    data = open(path, "rb").read()
    out = subprocess.run([binary], input=data, capture_output=True, timeout=120).stdout
    if out.startswith(b"error"):
        return None, out.decode().strip()
    head, _, rest = out.partition(b"\n")
    w, h = (int(x) for x in head.split())
    return (w, h, rest), None


def files(args):
    for a in args:
        if os.path.isdir(a):
            for name in sorted(os.listdir(a)):
                if name.lower().endswith((".png", ".gif", ".jpg", ".jpeg", ".webp")):
                    yield os.path.join(a, name)
        else:
            yield a


def make_webp(folder):
    """WebP files of every kind the format has that Pillow can write."""
    rng = np.random.default_rng(7)

    def picture(w, h, kind):
        y, x = np.mgrid[0:h, 0:w]
        if kind == "noise":
            a = rng.integers(0, 256, (h, w, 4), np.uint8)
        elif kind == "flat":
            a = np.zeros((h, w, 4), np.uint8) + np.array(rng.integers(0, 256, 4), np.uint8)
        elif kind == "few":
            colors = rng.integers(0, 256, (int(rng.integers(2, 17)), 4), np.uint8)
            a = colors[(x // 3 + y // 5) % len(colors)]
        else:
            a = np.stack([x * 255 // max(1, w - 1), y * 255 // max(1, h - 1), (x + y) * 4 % 256,
                          (x * 7 + y * 3) % 256], -1).astype(np.uint8)
            a = a.copy()
            cv = (x - w / 2) ** 2 + (y - h / 2) ** 2 < (min(w, h) / 3) ** 2
            a[cv] = [200, 30, 60, 255]
        return Image.fromarray(a, "RGBA")

    sizes = [(1, 1), (2, 3), (5, 5), (16, 16), (17, 15), (33, 64), (100, 75), (257, 130)]
    n = 0
    for w, h in sizes:
        for kind in ("noise", "flat", "few", "smooth"):
            im = picture(w, h, kind)
            for name, how in (
                    ("q5", dict(quality=5)), ("q50", dict(quality=50, method=6)), ("q95", dict(quality=95, method=0)),
                    ("a", dict(quality=60, alpha_quality=30)),
                    ("l0", dict(lossless=True, quality=0, method=0)), ("l6", dict(lossless=True, quality=100, method=6, exact=True))):
                for mode in ("RGB", "RGBA"):
                    im.convert(mode).save(os.path.join(folder, f"{w}x{h}-{kind}-{name}-{mode}.webp"), **how)
                    n += 1
    frames = [picture(40, 30, k) for k in ("smooth", "few", "flat")]
    frames[0].save(os.path.join(folder, "animated.webp"), save_all=True, append_images=frames[1:], duration=50)
    frames[0].save(os.path.join(folder, "animated-lossless.webp"), save_all=True, append_images=frames[1:], lossless=True)
    data = open(os.path.join(folder, "100x75-smooth-q50-RGB.webp"), "rb").read()
    open(os.path.join(folder, "nothing.webp"), "wb").write(data[:12])


def main():
    if "--webp" in sys.argv:
        with tempfile.TemporaryDirectory() as folder:
            make_webp(folder)
            sys.argv[sys.argv.index("--webp")] = folder
            compare()
    else:
        compare()


def compare():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    binary = os.path.join(ROOT, "bazel-bin", "imgdump", "imgdump")
    if "--binary" in sys.argv:
        binary = sys.argv[sys.argv.index("--binary") + 1]
        args = [a for a in args if a != binary]
    verbose = "-v" in sys.argv
    passed = failed = 0
    diffs = []
    for path in files(args):
        name = os.path.basename(path)
        want = reference(path)
        try:
            got, why = ours(binary, path)
        except Exception as e:
            got, why = None, f"crashed: {e}"
        if name.startswith("x") and name.endswith(".png"):
            # PngSuite's (and image-png's) corrupt files, named x...: they must be refused.
            ok, note = got is None, f"refused ({why})" if got is None else "decoded a corrupt file"
        elif os.sep + "crashers" + os.sep in path:
            # libpng's crash tests: any answer but a crash will do.
            ok, note = not (why or "").startswith("crashed"), why or "decoded"
        elif want is None and got is None:
            ok, note = True, f"both refuse ({why})"
        elif want is None:
            ok, note = False, "Pillow refuses, we decode"
        elif got is None:
            ok, note = False, f"we refuse ({why}), Pillow decodes"
        elif got[:2] != want[:2]:
            ok, note = False, f"size {got[:2]} vs {want[:2]}"
        elif clear_transparent(got[2]) != clear_transparent(want[2]):
            a = np.frombuffer(clear_transparent(got[2]), np.uint8).astype(int)
            b = np.frombuffer(clear_transparent(want[2]), np.uint8).astype(int)
            if len(a) != len(b):
                ok, note = False, f"{len(a)} bytes vs {len(b)}"
            else:
                d = np.abs(a - b)
                ok, note = False, f"{int((d > 0).sum())} bytes differ, by up to {int(d.max())}"
        else:
            ok, note = True, "same pixels"
        if not ok and name in EXPECTED:
            diffs.append((name, EXPECTED[name]))
            continue
        passed += ok
        failed += not ok
        if verbose or not ok:
            print(f"{'pass' if ok else 'FAIL'}  {name}: {note}")
    for name, why in diffs:
        print(f"known  {name}: {why}")
    print(f"{passed}/{passed + failed} images match Pillow" + (f", {len(diffs)} known differences" if diffs else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
