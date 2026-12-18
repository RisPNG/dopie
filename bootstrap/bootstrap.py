import sys
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root / "application" / "base" / "src"))
    from dopie.bootstrap import main

    raise SystemExit(main(root, prepare_only="--prepare-only" in sys.argv[1:]))
