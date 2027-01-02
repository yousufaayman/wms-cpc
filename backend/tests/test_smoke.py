"""Basic checks: the app starts against the test database and login rules work."""
from datetime import timedelta

from backend.core.security import create_access_token


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_no_login_is_rejected(client):
    assert client.get("/api/v1/warehouses/").status_code in (401, 403)


def test_user_without_wms_role_is_forbidden(client, auth_headers):
    assert client.get("/api/v1/warehouses/", headers=auth_headers(role=None)).status_code == 403


def test_user_with_wms_role_can_list_warehouses(client, auth_headers):
    r = client.get("/api/v1/warehouses/", headers=auth_headers(role="Viewer"))
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)


def test_ended_login_is_401_not_403(client, make_user):
    """The app goes back to the login page on 401; 403 only means "not allowed"."""
    token = create_access_token(make_user("Viewer").username, timedelta(minutes=-1))
    for bad in (token, "not-a-token"):
        r = client.get("/api/v1/warehouses/", headers={"Authorization": f"Bearer {bad}"})
        assert r.status_code == 401, r.text
