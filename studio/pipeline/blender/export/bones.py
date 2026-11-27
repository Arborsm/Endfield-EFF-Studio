"""Bone-source JSON metadata helpers."""
import json


def json_prop(owner,key,default):
    try:
        value=json.loads(owner.get(key,''))
    except Exception:
        return default
    return value
