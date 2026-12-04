from flask import Blueprint, jsonify

orders = Blueprint("orders", __name__, url_prefix="/orders")


@orders.get("/")
def list_orders():
    return jsonify([])


@orders.route("/<int:order_id>", methods=["GET", "DELETE"])
def order(order_id):
    return jsonify({"id": order_id})
