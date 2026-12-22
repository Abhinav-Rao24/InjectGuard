"""Compare two evaluated conditions, e.g. with and without a device profile.

    python tools/compare_conditions.py results/summary-global.json results/summary.json

Prints the markdown block the README uses: per-class accept rates under both
conditions, the difference, and the numbers that explain it (BPCER, abstention,
artifact confidence, and how much the artifact check contributes in each model).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: str) -> dict:
    return json.loads(Path(path).read_text())


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 1
    base, prof = load(argv[1]), load(argv[2])
    label_a, label_b = argv[3] if len(argv) > 3 else "without profile", argv[4] if len(argv) > 4 else "with profile"
    classes = list(prof["classes"].keys())

    print(f"| attack class | n | {label_a} accepted | {label_b} accepted | change |")
    print("| --- | --- | --- | --- | --- |")
    for cls in classes:
        a = base["classes"][cls]["apcer_at_operating_point"]
        b = prof["classes"][cls]["apcer_at_operating_point"]
        n = prof["classes"][cls]["n"]
        print(f"| {cls} | {n} | {a:.1%} | {b:.1%} | {(b - a) * 100:+.1f} pp |")
    print()
    print(f"| | {label_a} | {label_b} |")
    print("| --- | --- | --- |")
    print(f"| BPCER | {base['bpcer']:.1%} | {prof['bpcer']:.1%} |")
    print(f"| genuine abstention | {base['abstain_rate_genuine']:.1%} | {prof['abstain_rate_genuine']:.1%} |")
    ga = base.get("genuine_artifact_confidence_median")
    gb = prof.get("genuine_artifact_confidence_median")
    print(f"| median artifact confidence, genuine | {ga if ga is not None else 'n/a'} | {gb if gb is not None else 'n/a'} |")
    for name, summary in (("ablation: artifact removed", None),):
        pass
    ab = base["ablation"].get("without_artifact", {})
    pb = prof["ablation"].get("without_artifact", {})
    if ab and pb:
        print()
        print("| artifact removed | " + " | ".join(classes) + " |")
        print("| --- | " + " | ".join("---" for _ in classes) + " |")
        print(f"| {label_a} | " + " | ".join(f"{ab[c]:.1%}" for c in classes) + " |")
        print(f"| {label_b} | " + " | ".join(f"{pb[c]:.1%}" for c in classes) + " |")
    modes = prof.get("artifact_mode_counts", {})
    print()
    print("artifact mode counts:", modes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
