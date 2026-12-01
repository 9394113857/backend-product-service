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

def test_decrease_stock_is_idempotent_for_same_operation(client, app):
    with app.app_context():
        product = Product(name="Decrease test", price=200)
        db.session.add(product)
        db.session.flush()
        variant = ProductVariant(product_id=product.id, color="Blue", stock=8)
        db.session.add(variant)
        db.session.commit()
        product_id, variant_id = product.id, variant.id

    payload = {
        "operation_id": "order:601:checkout",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 3}]
    }
    headers = _auth_headers(app)

    first = client.post("/api/v1/products/decrease-stock", json=payload, headers=headers)
    second = client.post("/api/v1/products/decrease-stock", json=payload, headers=headers)

    assert first.status_code == 200
    assert first.get_json()["idempotent_replay"] is False
    assert second.status_code == 200
    assert second.get_json()["idempotent_replay"] is True

    with app.app_context():
        assert db.session.get(ProductVariant, variant_id).stock == 5
        operation = StockOperation.query.filter_by(operation_id="order:601:checkout").one()
        assert operation.operation_type == "decrease"


def test_decrease_stock_rejects_reused_operation_id_with_different_payload(client, app):
    with app.app_context():
        product = Product(name="Conflict test", price=300)
        db.session.add(product)
        db.session.flush()
        variant = ProductVariant(product_id=product.id, color="Green", stock=10)
        db.session.add(variant)
        db.session.commit()
        product_id, variant_id = product.id, variant.id

    headers = _auth_headers(app)
    first_payload = {
        "operation_id": "order:602:checkout",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 2}]
    }
    conflict_payload = {
        "operation_id": "order:602:checkout",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 4}]
    }

    first = client.post("/api/v1/products/decrease-stock", json=first_payload, headers=headers)
    conflict = client.post("/api/v1/products/decrease-stock", json=conflict_payload, headers=headers)

    assert first.status_code == 200
    assert conflict.status_code == 409
    with app.app_context():
        assert db.session.get(ProductVariant, variant_id).stock == 8


def test_decrease_stock_insufficient_stock_does_not_mutate_or_record_operation(client, app):
    with app.app_context():
        product = Product(name="Insufficient test", price=400)
        db.session.add(product)
        db.session.flush()
        variant = ProductVariant(product_id=product.id, color="Red", stock=2)
        db.session.add(variant)
        db.session.commit()
        product_id, variant_id = product.id, variant.id

    payload = {
        "operation_id": "order:603:checkout",
        "items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 5}]
    }
    response = client.post(
        "/api/v1/products/decrease-stock", json=payload, headers=_auth_headers(app)
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "Insufficient stock"
    with app.app_context():
        assert db.session.get(ProductVariant, variant_id).stock == 2
        assert StockOperation.query.filter_by(operation_id="order:603:checkout").count() == 0


def test_decrease_stock_requires_operation_id(client, app):
    with app.app_context():
        product = Product(name="Missing key test", price=500)
        db.session.add(product)
        db.session.flush()
        variant = ProductVariant(product_id=product.id, color="Silver", stock=4)
        db.session.add(variant)
        db.session.commit()
        product_id, variant_id = product.id, variant.id

    response = client.post(
        "/api/v1/products/decrease-stock",
        json={"items": [{"product_id": product_id, "variant_id": variant_id, "quantity": 1}]},
        headers=_auth_headers(app)
    )

    assert response.status_code == 400
    assert "operation_id is required" in response.get_json()["error"]
    with app.app_context():
        assert db.session.get(ProductVariant, variant_id).stock == 4
