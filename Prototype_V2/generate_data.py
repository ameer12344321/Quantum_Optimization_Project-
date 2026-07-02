"""Generate the full synthetic dataset catalogue + validation reports.

Usage (from anywhere; paths resolve relative to this script):
    python generate_data.py                       # all 44 instances + validation
    python generate_data.py --only "exact_*"      # subset by folder-name glob
    python generate_data.py --no-validate         # skip the QA sweep
"""

from __future__ import annotations

import argparse
import fnmatch
import sys
from pathlib import Path

V2_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(V2_ROOT))

from datagen.generator import generate_all  # noqa: E402
from datagen.tiers import default_specs  # noqa: E402
from datagen.validator import format_summary_table, validate_all  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(V2_ROOT / "instances"),
                        help="output directory (default: Prototype_V2/instances)")
    parser.add_argument("--only", default=None,
                        help="glob over instance folder names, e.g. 'large_*'")
    parser.add_argument("--no-validate", action="store_true",
                        help="skip the Section-8 validation sweep")
    args = parser.parse_args(argv)

    specs = default_specs()
    if args.only:
        specs = [s for s in specs if fnmatch.fnmatch(s.folder_name, args.only)]
        if not specs:
            print(f"no instances match {args.only!r}")
            return 2

    out_dir = Path(args.out)
    folders = generate_all(out_dir, specs)
    print(f"generated {len(folders)} instance folders under {out_dir}")

    if not args.no_validate:
        summary = validate_all(out_dir)
        print()
        print(format_summary_table(summary))
        if summary["n_failed"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
