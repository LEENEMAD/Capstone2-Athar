# Every data endpoint needs a signed-in user; `user_client` comes from conftest.py.


def test_health(user_client):
    response = user_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["diseases"] == "100"


def test_disease_list_and_search(user_client):
    all_items = user_client.get("/api/diseases").json()
    assert len(all_items) == 100
    hits = user_client.get("/api/diseases", params={"search": "germ cell"}).json()
    assert hits[0]["id"] == "EFO_0000514"


def test_prediction_matches_locked_model(user_client):
    response = user_client.post("/api/predictions", json={"disease_id": "EFO_0000514", "limit": 3})
    assert response.status_code == 200
    names = [c["drug_name"] for c in response.json()["candidates"]]
    # README_PHASE4 (v2 blend): top 3 for germ cell tumor
    assert names == ["Pembrolizumab", "Docetaxel Anhydrous", "Doxorubicin Hydrochloride"]


def test_rejects_bad_input(user_client):
    assert user_client.post("/api/predictions", json={"disease_id": "DROP TABLE", "limit": 3}).status_code == 422
    assert user_client.post("/api/predictions", json={"disease_id": "EFO_0000514", "limit": 99}).status_code == 422
    assert user_client.post("/api/predictions", json={"disease_id": "EFO_9999999"}).status_code == 404
    assert user_client.get("/api/candidates/../../etc").status_code == 404


def test_candidate_detail_has_clean_gene_evidence(user_client):
    response = user_client.get("/api/candidates/EFO_0000514__CHEMBL3137343")
    assert response.status_code == 200
    payload = response.json()
    assert payload["evidence"]
    for gene in payload["evidence"]:
        for source in gene["drug_sources"] + gene["disease_sources"]:
            assert "shape:" not in source
    assert isinstance(payload["claims"], list)
