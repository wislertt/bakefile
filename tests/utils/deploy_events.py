import json


def older_format(event: str, **fields: object) -> str:
    held = json.loads(event)
    del held["unit"]
    return json.dumps(held | fields)
