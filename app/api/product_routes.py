from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from app.extensions import db
from app.models.product import Product, ProductVariant, StockOperation
import hashlib
import json
from sqlalchemy.exc import IntegrityError

product_bp = Blueprint("products", __name__)
angular_product_bp = Blueprint("angular_products", __name__)


@product_bp.get("/")
def health():
    return jsonify({"status": "product-service UP"}), 200


@product_bp.post("/add")
@jwt_required()
def add_product():
    data = request.get_json() or {}
    product = Product(
        name=data["name"], price=data["price"],
        description=data.get("description"), category=data.get("category"),
        image=data.get("image")
    )
    db.session.add(product)
    db.session.commit()
    return jsonify({"id": product.id, "name": product.name,
                    "price": product.price, "category": product.category}), 201


@product_bp.get("/list")
def list_products():
    products = Product.query.all()
    return jsonify([{
        "id": p.id, "name": p.name, "price": p.price,
        "category": p.category, "image": p.image,
        "variants": [{"variant_id": v.id, "color": v.color, "stock": v.stock}
                     for v in p.variants]
    } for p in products]), 200


@product_bp.get("/<int:product_id>")
def get_product(product_id):
    p = Product.query.get_or_404(product_id)
    return jsonify({
        "id": p.id, "name": p.name, "price": p.price,
        "category": p.category, "image": p.image,
        "variants": [{"variant_id": v.id, "color": v.color, "stock": v.stock}
                     for v in p.variants]
    }), 200


@product_bp.post("/<int:product_id>/variants")
@jwt_required()
def add_variant(product_id):
    data = request.get_json() or {}
    Product.query.get_or_404(product_id)
    variant = ProductVariant(product_id=product_id, color=data["color"], stock=data["stock"])
    db.session.add(variant)
    db.session.commit()
    return jsonify({"variant_id": variant.id, "color": variant.color, "stock": variant.stock}), 201


def _mutate_stock(operation_type):
    data = request.get_json() or {}
    operation_id = data.get("operation_id")
    items = data.get("items") or []
    if operation_type == "restore" and (not isinstance(operation_id, str) or not operation_id.strip()):
        return jsonify({"error": "operation_id is required for stock restoration"}), 400
    if not isinstance(items, list) or not items:
        return jsonify({"error": "items must be a non-empty list"}), 400

    normalized = {}
    try:
        for item in items:
            product_id = int(item["product_id"])
            variant_id = int(item["variant_id"])
            quantity = int(item["quantity"])
            if quantity <= 0:
                raise ValueError("quantity must be greater than zero")
            key = (product_id, variant_id)
            normalized[key] = normalized.get(key, 0) + quantity
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid stock item: {exc}"}), 400

    canonical = [{"product_id": p, "variant_id": v, "quantity": q}
                 for (p, v), q in sorted(normalized.items())]
    payload_hash = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()

    try:
        if operation_id:
            prior = StockOperation.query.filter_by(operation_id=operation_id).first()
            if prior:
                if prior.operation_type != operation_type or prior.payload_hash != payload_hash:
                    return jsonify({"error": "operation_id was already used with a different stock operation"}), 409
                return jsonify({"message": "Stock operation already applied", "idempotent_replay": True}), 200

        variants = {}
        for (product_id, variant_id), quantity in normalized.items():
            variant = ProductVariant.query.filter_by(
                id=variant_id, product_id=product_id
            ).with_for_update().first()
            if not variant:
                db.session.rollback()
                return jsonify({"error": "Variant not found", "variant_id": variant_id}), 404
            if operation_type == "decrease" and variant.stock < quantity:
                db.session.rollback()
                return jsonify({"error": "Insufficient stock", "variant_id": variant_id,
                                "available": variant.stock}), 400
            variants[variant_id] = (variant, quantity)

        for variant, quantity in variants.values():
            if operation_type == "decrease":
                variant.stock -= quantity
            else:
                variant.stock += quantity

        if operation_id:
            db.session.add(StockOperation(
                operation_id=operation_id,
                operation_type=operation_type,
                payload_hash=payload_hash
            ))
        db.session.commit()
        return jsonify({"message": "Stock decreased" if operation_type == "decrease" else "Stock restored",
                        "idempotent_replay": False}), 200
    except IntegrityError:
        db.session.rollback()
        prior = StockOperation.query.filter_by(operation_id=operation_id).first() if operation_id else None
        if prior and prior.operation_type == operation_type and prior.payload_hash == payload_hash:
            return jsonify({"message": "Stock operation already applied", "idempotent_replay": True}), 200
        return jsonify({"error": "Conflicting stock operation"}), 409
    except Exception:
        db.session.rollback()
        raise


@product_bp.post("/decrease-stock")
@jwt_required()
def decrease_stock():
    return _mutate_stock("decrease")


@product_bp.post("/restore-stock")
@jwt_required()
def restore_stock():
    return _mutate_stock("restore")


@angular_product_bp.get("/get")
def angular_get_all():
    return list_products()


@angular_product_bp.get("/get/<int:product_id>")
def angular_get_single(product_id):
    return get_product(product_id)
