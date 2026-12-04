from flask import Blueprint, jsonify

from . import models
from .services.users import list_users

api = Blueprint("api", __name__)


@api.get("/users")
def users():
    return jsonify([models.User(name=n).name for n in list_users()])
