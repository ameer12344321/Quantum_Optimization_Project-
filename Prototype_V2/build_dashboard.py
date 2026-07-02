"""Embed benchmark results into the static dashboard.

Reads results/results.json and writes dashboard/results_data.js as
``const RESULTS = {...};`` -- a plain <script src> include, so the dashboard
works from file:// with no server and no fetch() (which browsers block for
local files).

    python build_dashboard.py
    python build_dashboard.py --vendor-plotly   # also download plotly.min.js
                                                # for fully-offline viewing
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

V2_ROOT = Path(__file__).resolve().parent
PLOTLY_CDN = "https://cdn.plot.ly/plotly-2.35.2.min.js"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", default=str(V2_ROOT / "results" / "results.json"))
    parser.add_argument("--out", default=str(V2_ROOT / "dashboard" / "results_data.js"))
    parser.add_argument("--vendor-plotly", action="store_true",
                        help=f"download {PLOTLY_CDN} next to the dashboard")
    args = parser.parse_args(argv)

    results_path = Path(args.results)
    if not results_path.is_file():
        print(f"results file not found: {results_path} -- run run_benchmarks.py first")
        return 1
    data = json.loads(results_path.read_text(encoding="utf-8"))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = "const RESULTS = " + json.dumps(data, separators=(",", ":")) + ";\n"
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        f.write(payload)
    print(f"wrote {out_path} ({out_path.stat().st_size / 1024:.0f} KB, "
          f"{len(data.get('instances', []))} instances)")

    if args.vendor_plotly:
        import urllib.request

        target = out_path.parent / "plotly.min.js"
        print(f"downloading {PLOTLY_CDN} ...")
        urllib.request.urlretrieve(PLOTLY_CDN, target)
        print(f"wrote {target} ({target.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
