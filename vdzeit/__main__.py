"""Visual Death Zeit: python3 -m vdzeit [--version]   (Root-Helfer: python3 -m vdzeit.helfer)"""
import sys


def main() -> int:
    if any(a in ("-V", "--version") for a in sys.argv[1:]):
        from . import VERSION
        print(VERSION)
        return 0
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    from .oberflaeche import main as start
    return start(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
