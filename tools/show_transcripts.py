import json

for line in open("results/calib.jsonl"):
    r = json.loads(line)
    c = (r.get("verdict") or {}).get("checks", {})
    cr = c.get("challenge_response", {})
    av = c.get("av_agreement", {})
    print(f"{r['scenario']:22s} {r['clip'].split('/')[-1][:18]:18s} cr={cr.get('score')} av={av.get('score')} lag={av.get('lag_frames')} mot={av.get('motion_energy')}")
    print(f"   want: {str(cr.get('expected'))[:80]}")
    print(f"   got : {str(cr.get('transcript'))[:80]}")
