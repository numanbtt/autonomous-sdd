"""Entry point of the `sdd` command. See lib/sdd/cli.py for the commands."""
import os
import sys

if sys.version_info < (3, 8):
    sys.stderr.write("sdd: Python 3.8 or newer is required\n")
    sys.exit(2)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves the script folder off the path

from sdd.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
