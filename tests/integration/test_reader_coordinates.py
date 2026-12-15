"""Local-only page geometry must not export evidence text or modify decisions."""

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.main import create_app


def test_page_coordinates_are_scoped_to_saved_evidence():
    with (
        TemporaryDirectory() as directory,
        TestClient(create_app(Path(directory) / "work.db"), base_url="http://127.0.0.1") as c,
    ):
        paper = c.get("/api/papers").json()[0]["paper_id"]
        detail_url = f"/api/papers/{paper}"
        original = c.get(detail_url).json()
        by_id = {p["parameter_id"]: p for p in original["parameters"]}
        base = f"/_reviews/{paper}/pages/"
        for number in (1, 2):
            response = c.get(f"{base}{number}.json", headers={"Sec-Fetch-Site": "same-origin"})
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            hits = response.json()
            assert len(hits) == (3 if number == 1 else 2)
            for hit in hits:
                assert set(hit) == {"id", "index", "occurrences"}
                ref = by_id[hit["id"]]["evidence"][hit["index"]]
                assert ref["page"] == number and ref["quote"] not in response.text
                (occurrence,) = hit["occurrences"]
                assert set(occurrence) == {"lines", "readings"}
                assert occurrence["readings"] and occurrence["lines"]
        assert c.get(base + "0.json").status_code == 422
        assert c.get(base + "3.json").status_code == 422
        for site in ("cross-site", "same-site"):
            assert c.get(base + "1.json", headers={"Sec-Fetch-Site": site}).status_code == 403
        assert c.get("/_reviews/UNKNOWN/pages/1.json").status_code == 404
        assert c.get(detail_url).json() == original
        assert all("/_reviews/" not in route for route in c.app.openapi()["paths"])
