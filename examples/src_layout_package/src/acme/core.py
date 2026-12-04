import json

import httpx
from pydantic import BaseModel

from acme.sub import thing
from .utils import helper


class Payload(BaseModel):
    value: int


def run() -> str:
    _ = (httpx, json, thing, helper)
    return Payload(value=1).model_dump_json()
