import pytest
from fastapi.testclient import TestClient

from pokedex.app import create_app

URL = "/api/v1/profile"


def test_profile_survives_restart(tmp_path):
    db = tmp_path / "state" / "pokedex.sqlite3"
    expected = {"profile": {"nickname": "Ace", "favorite_id": 25}}
    with TestClient(create_app(db_path=db)) as client:
        initial = client.get(URL)
        assert initial.status_code == 200
        assert initial.json() == {"profile": None}
        assert not db.exists()
        response = client.put(URL, json={"nickname": " Ace ", "favorite_id": 25})
        assert response.status_code == 200
        assert response.json() == expected
    with TestClient(create_app(db_path=db)) as restarted:
        assert restarted.get(URL).json() == expected


@pytest.mark.parametrize(
    "invalid",
    [
        {"favorite_id": 99999},
        {"favorite_id": 2},  # Evolution-only species cannot be the favorite.
        {"favorite_id": 26},  # Raichu is in the dex but not a starter.
        {"nickname": "  "},
        {"nickname": "A" * 17},
        {"nickname": "Ace!"},
        {"nickname": "A\tB"},
        {"nickname": 123},
        {"favorite_id": "25"},
        {"favorite_id": 25.0},
        {"favorite_id": True},
        {"extra": "no"},
    ],
)
def test_reject_invalid_profile(tmp_path, invalid):
    with TestClient(create_app(db_path=tmp_path / "pokedex.sqlite3")) as client:
        valid = {"nickname": "Ace", "favorite_id": 25}
        assert client.put(URL, json=valid).status_code == 200
        response = client.put(URL, json=valid | invalid)
        assert response.status_code == 422
        assert client.get(URL).json() == {"profile": valid}


def test_existing_corrupt_db_fails_visibly(tmp_path, monkeypatch):
    db = tmp_path / "pokedex.sqlite3"
    original = b"not a SQLite file"
    db.write_bytes(original)
    monkeypatch.setenv("POKEDEX_DB", str(db))
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        assert client.get(URL).status_code == 500
        assert (
            client.put(URL, json={"nickname": "Ace", "favorite_id": 25}).status_code
            == 500
        )
    assert db.read_bytes() == original
