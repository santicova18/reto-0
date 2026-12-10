import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(tmp_path / "test-fallos.sqlite"),
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()


def setup_post(app, username):
    client = app.test_client()
    client.get("/setup")
    with client.session_transaction() as session:
        token = session["csrf_token"]
    return client.post(
        "/setup",
        data={
            "username": username,
            "password": "contrasena-segura",
            "csrf_token": token,
        },
        follow_redirects=True,
    )


def test_setup_inicial_no_permite_registros_concurrentes(app):
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda index: setup_post(app, f"admin-{index}"),
                range(2),
            )
        )

    assert all(response.status_code == 200 for response in responses)
    db = sqlite3.connect(app.config["DATABASE"])
    user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    db.close()

    assert user_count == 1


def post_with_csrf(client, url, data):
    client.get("/setup")
    with client.session_transaction() as session:
        token = session["csrf_token"]
    return client.post(
        url,
        data={**data, "csrf_token": token},
        follow_redirects=True,
    )


# def test_create_tool_rechaza_longitudes_superiores_a_limite(client):
#     post_with_csrf(
#         client,
#         "/setup",
#         {"username": "taller", "password": "contrasena-segura"},
#     )
#     response = post_with_csrf(
#         client,
#         "/tools/new",
#         {
#             "name": "N" * 121,
#             "code": "C" * 41,
#             "location": "",
#             "quantity": "1",
#             "min_stock": "0",
#         },
#     )
#
#     assert "demasiado largo" in response.text.lower()
#     assert b"C" * 41 not in response.data


# def test_create_tool_rechaza_enteros_fuera_del_limite_sqlite(client):
#     post_with_csrf(
#         client,
#         "/setup",
#         {"username": "taller", "password": "contrasena-segura"},
#     )
#     response = post_with_csrf(
#         client,
#         "/tools/new",
#         {
#             "name": "Herramienta",
#             "code": "HERR-1",
#             "location": "",
#             "quantity": "9223372036854775808",
#             "min_stock": "0",
#         },
#     )
#
#     assert response.status_code == 200
#     assert "fuera del rango" in response.text.lower()
