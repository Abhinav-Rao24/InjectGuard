import json

rows = [json.loads(line) for line in open("results/calib.jsonl")]
rec = [x for x in rows if x["scenario"] == "screen_recapture"]
if rec:
    c = rec[-1]["verdict"]["checks"]
    print("recapture present:", "recapture" in c)
    for k, v in c.items():
        if k == "media":
            continue
        print(f"  {k}: score={v.get('score')} p_recapture={v.get('p_recapture')} p_fake={v.get('p_fake')} flags={v.get('flags')}")
