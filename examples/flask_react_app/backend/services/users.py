import requests
import yaml

from backend.models import User


def list_users() -> list[str]:
    _ = (requests, yaml, User)
    return ["ada", "grace"]
