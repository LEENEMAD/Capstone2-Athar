from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["diseases"] == "100"


def test_disease_list_and_search():
    all_items = client.get("/api/diseases").json()
    assert len(all_items) == 100
    hits = client.get("/api/diseases", params={"search": "germ cell"}).json()
    assert hits[0]["id"] == "EFO_0000514"


def test_prediction_matches_locked_model():
    response = client.post("/api/predictions", json={"disease_id": "EFO_0000514", "limit": 3})
    assert response.status_code == 200
    names = [c["drug_name"] for c in response.json()["candidates"]]
    # README_PHASE4 (v2 blend): top 3 for germ cell tumor
    assert names == ["Pembrolizumab", "Docetaxel Anhydrous", "Doxorubicin Hydrochloride"]


def test_rejects_bad_input():
    assert client.post("/api/predictions", json={"disease_id": "DROP TABLE", "limit": 3}).status_code == 422
    assert client.post("/api/predictions", json={"disease_id": "EFO_0000514", "limit": 99}).status_code == 422
    assert client.post("/api/predictions", json={"disease_id": "EFO_9999999"}).status_code == 404
    assert client.get("/api/candidates/../../etc").status_code == 404


def test_candidate_detail_has_clean_gene_evidence():
    response = client.get("/api/candidates/EFO_0000514__CHEMBL3137343")
    assert response.status_code == 200
    payload = response.json()
    assert payload["evidence"]
    for gene in payload["evidence"]:
        for source in gene["drug_sources"] + gene["disease_sources"]:
            assert "shape:" not in source
        assert isinstance(payload["claims"], list)
