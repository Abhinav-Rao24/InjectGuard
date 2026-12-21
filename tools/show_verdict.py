import json

d = json.load(open("/tmp/run_bona.json"))["verdict"]
print("decision", d["decision"], "score", d["fused_score"])
print("reasons", d["reason_codes"])
for k, v in d["checks"].items():
    keep = ("passed", "score", "correlation", "lag_frames", "motion_energy", "faces_found", "reason", "transcript", "p_fake")
    print(k, {kk: vv for kk, vv in v.items() if kk in keep})
