"""Run the Python suite with freshly built tools and optional MCM files."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import unittest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True,
                        help="directory containing the workbench CLI and co-save inspector")
    parser.add_argument("--component", type=Path, help="directory containing the compiled optional MCM")
    args = parser.parse_args()
    suffix = ".exe" if os.name == "nt" else ""
    cli = (args.native / ("living-physique-workbench-cli" + suffix)).resolve(strict=True)
    inspector = (args.native / ("living-physique-cosave-inspect" + suffix)).resolve(strict=True)
    for group in ("SWIMMING", "FOOD_RESERVE", "PHOTO", "FOUR_BODY_PHOTO", "DRY_MOTION",
                  "INVENTORY_CHECKPOINT"):
        os.environ[f"LP_{group}_NATIVE"] = str(cli)
    for group in ("FOOD_RESERVE", "INVENTORY_CHECKPOINT"):
        os.environ[f"LP_{group}_INSPECTOR"] = str(inspector)
    if args.component:
        os.environ["LP_TEST_MCM"] = str(args.component.resolve(strict=True))
        os.environ["LP_TEST_SCRATCH"] = str(args.native.resolve(strict=True))
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    return int(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
