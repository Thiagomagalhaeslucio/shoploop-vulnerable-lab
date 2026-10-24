"""Testes funcionais: as funcionalidades principais operam normalmente.

Estes testes não exploram nenhuma vulnerabilidade — garantem que o
laboratório é, antes de tudo, uma aplicação que funciona.
"""


def test_homepage_loads(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"ShopLoop" in r.data


def test_register_and_login(client):
    r = client.post(
        "/auth/register",
        data={"username": "dave", "email": "dave@shoploop.test", "password": "SenhaForte123"},
    )
    assert r.status_code == 302

    r = client.post(
        "/auth/login", data={"username": "dave", "password": "SenhaForte123"}, follow_redirects=True
    )
    assert r.status_code == 200
    assert b"dave" in r.data


def test_login_with_wrong_password_fails(client):
    r = client.post(
        "/auth/login", data={"username": "alice", "password": "senha-errada"}
    )
    assert r.status_code == 200
    assert b"invalidos" in r.data.lower() or "inválidos".encode() in r.data


def test_product_listing_and_detail(client):
    r = client.get("/store/products")
    assert r.status_code == 200
    assert b"Teclado" in r.data

    r = client.get("/store/products/1")
    assert r.status_code == 200


def test_add_to_cart_and_checkout(alice_client):
    r = alice_client.post("/store/cart/add", data={"product_id": "1", "qty": "2"})
    assert r.status_code == 302

    r = alice_client.get("/store/cart")
    assert r.status_code == 200
    assert b"Teclado" in r.data

    r = alice_client.post(
        "/store/checkout", data={"address": "Rua Teste, 1"}, follow_redirects=True
    )
    assert r.status_code == 200
    assert "Pedido realizado".encode() in r.data or b"Pedido #" in r.data


def test_own_orders_listing(alice_client):
    r = alice_client.get("/store/orders")
    assert r.status_code == 200


def test_comment_flow(alice_client):
    r = alice_client.post(
        "/social/products/1/comments", data={"body": "Muito bom!"}, follow_redirects=True
    )
    assert r.status_code == 200
    assert b"Muito bom!" in r.data


def test_private_message_flow(alice_client):
    r = alice_client.post(
        "/social/messages/new", data={"recipient": "bob", "body": "Oi Bob!"}, follow_redirects=True
    )
    assert r.status_code == 200


def test_file_upload_and_listing(alice_client):
    import io

    r = alice_client.post(
        "/files/upload",
        data={"file": (io.BytesIO(b"conteudo de teste"), "arquivo.txt"), "visibility": "private"},
        content_type="multipart/form-data",
    )
    assert r.status_code == 302

    r = alice_client.get("/files/")
    assert r.status_code == 200
    assert b"arquivo.txt" in r.data


def test_admin_dashboard_requires_admin(alice_client, admin_client):
    r = alice_client.get("/admin/")
    assert r.status_code == 403

    r = admin_client.get("/admin/")
    assert r.status_code == 200


def test_api_token_and_me(client):
    r = client.post(
        "/api/v1/auth/token", json={"username": "alice", "password": "Password123!"}
    )
    assert r.status_code == 200
    token = r.get_json()["token"]

    r = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.get_json()["username"] == "alice"


def test_api_products_listing(client):
    r = client.get("/api/v1/products")
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, list)
    assert len(data) > 0


def test_unrelated_features_not_broken_by_vulnerable_endpoints(client):
    """Garante que a existência de rotas vulneráveis não quebra o resto do app."""
    for path in ["/", "/store/products", "/auth/login", "/auth/register", "/labs/"]:
        assert client.get(path).status_code == 200
