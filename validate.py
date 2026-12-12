"""Validate event JSON against schema/event.schema.json.
Usage: uv run python validate.py fixtures/events.json data/weekend.json ..."""
import json, sys
import jsonschema

schema = json.load(open("schema/event.schema.json"))
ok = True
for path in sys.argv[1:] or ["fixtures/events.json", "fixtures/weekend.json", "fixtures/plan_ahead.json"]:
    data = json.load(open(path))
    events = data["events"] if isinstance(data, dict) else data
    for e in events:
        try:
            jsonschema.validate(e, schema)
            for k, v in (e.get("score") or {}).items():
                if k != "total" and v > 0 and not e.get("evidence"):
                    raise ValueError(f"score.{k}>0 without evidence")
        except Exception as err:
            ok = False
            print(f"{path}: {e.get('id')}: {err}")
    print(f"{path}: {len(events)} events checked")
sys.exit(0 if ok else 1)
