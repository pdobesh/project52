"""Function of the probe tests 1 and 5: it logs the event and answers nothing."""
import json


def handler(event, context):
    print(json.dumps(event))
    return {}
