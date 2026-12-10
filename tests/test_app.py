import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(tmp_path / "test.sqlite"),
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()


def post_form(client, url, data):
    with client:
        client.get("/setup")
        with client.session_transaction() as session:
            token = session["csrf_token"]
        return client.post(url, data={**data, "csrf_token": token}, follow_redirects=True)


def create_account(client):
    response = post_form(
        client, "/setup", {"username": "taller", "password": "contrasena-segura"}
    )
    assert response.status_code == 200
    assert "Tu inventario".encode() in response.data


def test_first_visit_sets_up_account_and_requires_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.location.endswith("/login")
    assert client.get("/login").location.endswith("/setup")

    create_account(client)
    with client.session_transaction() as session:
        assert session.get("user_id") is not None
    assert client.get("/setup").location.endswith("/login")


def test_login_rejects_wrong_password_and_accepts_correct_password(client):
    create_account(client)
    client.get("/")
    with client.session_transaction() as session:
        token = session["csrf_token"]
    client.post("/logout", data={"csrf_token": token})
    client.get("/login")
    with client:
        with client.session_transaction() as session:
            token = session["csrf_token"]
        response = client.post(
            "/login",
            data={"username": "taller", "password": "incorrecta", "csrf_token": token},
        )
    assert b"incorrectos" in response.data

    with client:
        with client.session_transaction() as session:
            token = session["csrf_token"]
        response = client.post(
            "/login",
            data={
                "username": "taller",
                "password": "contrasena-segura",
                "csrf_token": token,
            },
        )
    assert response.status_code == 302
    assert response.location.endswith("/")


def test_movements_update_stock_history_and_low_stock_alert(client):
    create_account(client)
    response = post_form(
        client,
        "/tools/new",
        {
            "name": "Taladro",
            "code": "TAL-01",
            "location": "Estante A",
            "quantity": "5",
            "min_stock": "2",
        },
    )
    assert "Herramienta registrada".encode() in response.data

    response = post_form(
        client,
        "/tools/1/movement",
        {"movement_type": "salida", "quantity": "4", "note": "Trabajo diario"},
    )
    assert "Stock bajo".encode() in response.data
    assert b">1<" in response.data

    detail = client.get("/tools/1")
    assert "Trabajo diario".encode() in detail.data
    assert b"TAL-01" in detail.data


def test_rejects_oversized_exit_and_nonpositive_movement(client):
    create_account(client)
    post_form(
        client,
        "/tools/new",
        {
            "name": "Llave",
            "code": "LLA-01",
            "location": "",
            "quantity": "2",
            "min_stock": "0",
        },
    )

    response = post_form(
        client, "/tools/1/movement", {"movement_type": "salida", "quantity": "3"}
    )
    assert "existencias suficientes".encode() in response.data
    response = post_form(
        client, "/tools/1/movement", {"movement_type": "entrada", "quantity": "0"}
    )
    assert "mayor que cero".encode() in response.data
    detail = client.get("/tools/1")
    assert b"+2" in detail.data
    assert "−3".encode() not in detail.data


def test_post_without_csrf_token_is_rejected(client):
    create_account(client)
    response = client.post(
        "/tools/new",
        data={"name": "Alicate", "code": "ALI-01", "quantity": "1", "min_stock": "0"},
    )
    assert response.status_code == 400


def test_duplicate_tool_code_is_reported(client):
    create_account(client)
    tool = {
        "name": "Sierra",
        "code": "SIE-01",
        "location": "",
        "quantity": "0",
        "min_stock": "1",
    }
    post_form(client, "/tools/new", tool)
    response = post_form(client, "/tools/new", {**tool, "name": "Otra sierra"})
    assert "Ya existe una herramienta".encode() in response.data
