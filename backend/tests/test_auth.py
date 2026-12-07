from __future__ import annotations

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models.base import Base
from app.models.orm import User
from app.services.auth import ensure_admin


def test_search_requires_login(anonymous_client, search_payload):
    response = anonymous_client.post("/api/search", json=search_payload)

    assert response.status_code == 401


def test_login_sets_http_only_same_site_cookie(account):
    client, _, email, password = account(login=False)

    response = client.post("/api/auth/login", json={"email": email, "password": password})

    assert response.status_code == 200
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == email
    assert me.json()["is_admin"] is False
    assert me.json()["last_login_at"] is not None


def test_login_failures_return_the_same_generic_error(account, anonymous_client):
    _, _, email, password = account(login=False)

    wrong_password = anonymous_client.post(
        "/api/auth/login", json={"email": email, "password": f"{password}-wrong"}
    )
    unknown_email = anonymous_client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "whatever-123"}
    )

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json()["detail"] == unknown_email.json()["detail"]
    assert "Invalid email or password" in wrong_password.json()["detail"]


def test_inactive_account_cannot_log_in(account):
    client, _, email, password = account(is_active=False, login=False)

    response = client.post("/api/auth/login", json={"email": email, "password": password})

    assert response.status_code == 403
    assert "disabled" in response.json()["detail"].lower()


def test_logout_invalidates_the_session(account):
    client, *_ = account()
    assert client.get("/api/auth/me").status_code == 200

    response = client.post("/api/auth/logout")

    assert response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_profile_updates_display_name_and_password(account):
    client, _, email, password = account()
    other_session = TestClient(client.app)
    assert (
        other_session.post(
            "/api/auth/login", json={"email": email, "password": password}
        ).status_code
        == 200
    )

    renamed = client.patch("/api/auth/me", json={"display_name": "New Name"})
    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "New Name"

    missing_current = client.patch(
        "/api/auth/me", json={"new_password": "brand-new-password"}
    )
    assert missing_current.status_code == 422
    wrong_current = client.patch(
        "/api/auth/me",
        json={"current_password": "not-the-password", "new_password": "brand-new-password"},
    )
    assert wrong_current.status_code == 400

    changed = client.patch(
        "/api/auth/me",
        json={"current_password": password, "new_password": "brand-new-password"},
    )
    assert changed.status_code == 200
    # The current browser stays logged in; every other session is revoked.
    assert client.get("/api/auth/me").status_code == 200
    assert other_session.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/logout").status_code == 204
    relogin = client.post(
        "/api/auth/login", json={"email": email, "password": "brand-new-password"}
    )
    assert relogin.status_code == 200


def test_login_is_throttled_after_repeated_failures(account):
    client, _, email, password = account(login=False)

    for _ in range(5):
        attempt = client.post(
            "/api/auth/login", json={"email": email, "password": "definitely-wrong"}
        )
        assert attempt.status_code == 401

    blocked = client.post("/api/auth/login", json={"email": email, "password": password})
    assert blocked.status_code == 429


def test_non_admin_cannot_manage_users(account):
    client, _, _, _ = account()

    assert client.get("/api/admin/users").status_code == 403
    assert (
        client.post(
            "/api/admin/users",
            json={
                "email": "victim@example.com",
                "display_name": "Victim",
                "password": "victim-password",
            },
        ).status_code
        == 403
    )


def test_admin_creates_user_and_disabling_blocks_sessions(account):
    admin_client, _, _, _ = account(is_admin=True)
    created = admin_client.post(
        "/api/admin/users",
        json={
            "email": "clerk@example.com",
            "display_name": "Clerk",
            "password": "clerk-password",
            "is_admin": False,
        },
    )
    assert created.status_code == 201
    created_body = created.json()
    assert created_body["email"] == "clerk@example.com"
    assert created_body["is_active"] is True
    assert created_body["search_count"] == 0

    duplicate = admin_client.post(
        "/api/admin/users",
        json={
            "email": "CLERK@example.com",
            "display_name": "Duplicate",
            "password": "clerk-password",
        },
    )
    assert duplicate.status_code == 409

    user_client = TestClient(admin_client.app)
    assert (
        user_client.post(
            "/api/auth/login",
            json={"email": "clerk@example.com", "password": "clerk-password"},
        ).status_code
        == 200
    )

    disabled = admin_client.patch(
        f"/api/admin/users/{created_body['id']}", json={"is_active": False}
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False
    # Disabling is immediate for an already-open session, not only at next login.
    assert user_client.get("/api/auth/me").status_code == 401
    assert (
        user_client.post(
            "/api/auth/login",
            json={"email": "clerk@example.com", "password": "clerk-password"},
        ).status_code
        == 403
    )


def test_admin_password_reset_revokes_target_sessions(account):
    admin_client, _, _, _ = account(is_admin=True)
    user_client, user_id, email, _ = account()

    reset = admin_client.patch(
        f"/api/admin/users/{user_id}", json={"password": "reset-password-1"}
    )

    assert reset.status_code == 200
    assert user_client.get("/api/auth/me").status_code == 401
    relogin = user_client.post(
        "/api/auth/login", json={"email": email, "password": "reset-password-1"}
    )
    assert relogin.status_code == 200


def test_admin_cannot_lock_themselves_out(account):
    client, user_id, _, _ = account(is_admin=True)

    assert (
        client.patch(f"/api/admin/users/{user_id}", json={"is_active": False}).status_code
        == 400
    )
    assert (
        client.patch(f"/api/admin/users/{user_id}", json={"is_admin": False}).status_code
        == 400
    )
    assert client.delete(f"/api/admin/users/{user_id}").status_code == 400


def test_admin_can_delete_another_user_and_their_history(account, search_payload):
    admin_client, _, _, _ = account(is_admin=True)
    user_client, user_id, _, _ = account()
    assert user_client.post("/api/search", json=search_payload).status_code == 200
    users = admin_client.get("/api/admin/users").json()
    assert next(user for user in users if user["id"] == user_id)["search_count"] == 1

    deleted = admin_client.delete(f"/api/admin/users/{user_id}")

    assert deleted.status_code == 204
    assert user_client.get("/api/auth/me").status_code == 401


def test_bootstrap_admin_is_created_once_and_not_reset():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    settings = Settings(
        admin_email="Owner@Example.com",
        admin_password=SecretStr("owner-password"),
    )

    with sessions() as session:
        created = ensure_admin(session, settings)
        assert created is not None
        assert created.is_admin is True
        assert created.email == "owner@example.com"
        # A second startup must not create a duplicate or overwrite the password.
        assert ensure_admin(session, settings) is None
        assert session.scalar(select(func.count()).select_from(User)) == 1
