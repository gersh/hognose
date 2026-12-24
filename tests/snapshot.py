"""Makes ENGINE.snap, the page engine saved after its prelude (`jspage --snapshot`), so that the
pages a test runs start from it. It is made beside a copy of the engine and moved into place, so a
run that is reading it meanwhile reads the old one or the new one whole. A stale one (of another
engine or interpreter) would only not be used, but it is made again each run all the same."""
import os, shutil, subprocess, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
JSPAGE = os.path.join(ROOT, 'bazel-bin', 'jspage', 'jspage')


def make(engine):
    """Makes ENGINE.snap; whether it could."""
    if not os.path.exists(JSPAGE):
        return False
    folder = os.path.dirname(os.path.abspath(engine))
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        copy = os.path.join(tmp, 'engine.wasm')
        shutil.copyfile(engine, copy)
        r = subprocess.run([JSPAGE, '--snapshot', copy], capture_output=True)
        if r.returncode != 0:
            return False
        os.replace(copy + '.snap', engine + '.snap')
    return True
