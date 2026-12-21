import collections
import json

rows = [json.loads(line) for line in open("results/calib.jsonl")]
for sc in sorted({r["scenario"] for r in rows}):
    vals = []
    for r in rows:
        if r["scenario"] != sc:
            continue
        c = r["verdict"].get("checks", {})
        av = c.get("av_agreement", {})
        cr = c.get("challenge_response", {})
        at = c.get("attestation", {})
        art = c.get("artifact", {})
        vals.append((
            round(float(av.get("score") or 0), 2),
            round(float(av.get("motion_energy") or 0), 3),
            round(float(cr.get("score") or 0), 2),
            round(float(art.get("score") or 0), 2),
            len(at.get("flags", [])),
        ))
    print(f"{sc:24s} av, motion, cr, art, att_flags: {vals}")
