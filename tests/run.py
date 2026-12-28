"""Runs every test in its own process, side by side:  python tests/run.py [part of a name ...]"""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def names():
    """All tests; the quick ones, which need no repository, stay together per class."""
    import unittest

    def walk(suite):
        for x in suite:
            yield from walk(x) if isinstance(x, unittest.TestSuite) else [x]
    found = {}
    for t in walk(unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))):
        whole = t.id().rsplit(".", 1)[0]
        found[t.id() if hasattr(t, "sdd") else whole] = None
    return list(found)


def one(name):
    t = time.time()
    r = subprocess.run([sys.executable, "-B", "-m", "unittest", name], cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    return name, r.returncode, r.stdout, time.time() - t


if __name__ == "__main__":
    wanted = [n for n in names() if not sys.argv[1:] or any(a.lower() in n.lower() for a in sys.argv[1:])]
    start, bad, count = time.time(), [], 0
    with ThreadPoolExecutor(min(10, os.cpu_count() or 2)) as pool:
        for name, code, out, took in pool.map(one, wanted):
            m = re.search(r"Ran (\d+) test", out)
            count += int(m.group(1)) if m else 0
            print(f"{'ok  ' if code == 0 else 'FAIL'} {name} ({took:.1f}s)", flush=True)
            if code:
                bad.append(name)
                print(out, flush=True)
    print(f"{count} tests, {len(bad)} failed, {time.time() - start:.0f}s" + "".join("\n  " + b for b in bad))
    sys.exit(1 if bad or not count else 0)
