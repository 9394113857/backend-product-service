from flask_jwt_extended import create_access_token
from app.extensions import db
from app.models.product import Product, ProductVariant, StockOperation


def _auth_headers(app):
    with app.app_context():
        token = create_access_token(identity="test-user")
    return {"Authorization": f"Bearer {token}"}


def test_restore_stock_is_idempotent_for_same_operation(client, app):
    with app.app_context():
        product = Product(name="Test", price=100)
        db.session.add(product)
        db.session.flush()
        variant = ProductVariant(product_id=product.id, color="Black", stock=3)
        db.session.add(variant)
        db.session.commit()
        product_id, variant_id = product.id, variant.id

    payload = {
        "operation_id": "order:501:restore",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 2}]
    }
    headers = _auth_headers(app)

    first = client.post("/api/v1/products/restore-stock", json=payload, headers=headers)
    second = client.post("/api/v1/products/restore-stock", json=payload, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.get_json()["idempotent_replay"] is True

    with app.app_context():
        variant = db.session.get(ProductVariant, variant_id)
        assert variant.stock == 5
        assert StockOperation.query.filter_by(operation_id="order:501:restore").count() == 1


def test_stock_operation_key_cannot_be_reused_with_different_payload(client, app):
    with app.app_context():
        product = Product(name="Test", price=100)
        db.session.add(product)
        db.session.flush()
        variant = ProductVariant(product_id=product.id, color="White", stock=1)
        db.session.add(variant)
        db.session.commit()
        product_id, variant_id = product.id, variant.id

    headers = _auth_headers(app)
    first_payload = {
        "operation_id": "order:502:restore",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 1}]
    }
    conflict_payload = {
        "operation_id": "order:502:restore",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 4}]
    }

    assert client.post("/api/v1/products/restore-stock", json=first_payload, headers=headers).status_code == 200
    conflict = client.post("/api/v1/products/restore-stock", json=conflict_payload, headers=headers)
    assert conflict.status_code == 409

    with app.app_context():
        assert db.session.get(ProductVariant, variant_id).stock == 2


def test_restore_requires_operation_id(client, app):
    headers = _auth_headers(app)
    response = client.post(
        "/api/v1/products/restore-stock",
        json={"items": [{"product_id": 1, "variant_id": 1, "quantity": 1}]},
        headers=headers
    )
    assert response.status_code == 400
