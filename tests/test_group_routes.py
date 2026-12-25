import pytest

from api_client import QuietScanner, api_client

JAPAN = {"name": "Japan", "role": "destination", "spec": "Japan, Atlantis"}
HOME = {"name": "Home", "role": "origin", "spec": "SAN, LAX", "weight": 0.5}
INCOMPLETE_GROUPS = {
    "no name": {"role": "origin", "spec": "SAN"},
    "a blank name": HOME | {"name": "   "},
    "no spec": {"name": "Home", "role": "origin"},
    "no role": {"name": "Home", "spec": "SAN"},
    "a role that is neither end of a trip": HOME | {"role": "hub"},
    "a name that is no text": HOME | {"name": ["Home"]},
    "a weight that is no number": HOME | {"weight": "heavy"},
    "a switch that is neither on nor off": HOME | {"enabled": "sometimes"},
    "a body that is no object": [HOME],
}
ID_OF_NO_GROUP = 999


@pytest.fixture
def scanner():
    return QuietScanner()


@pytest.fixture
def client(app, scanner):
    return api_client(app, scanner)


def names(groups: list[dict]) -> list[str]:
    return [group["name"] for group in groups]


def test_a_created_group_is_listed_with_its_airports_and_unresolved_places(client, scanner):
    (group,) = client.post("/api/groups", json=JAPAN | {"name": "  Japan "}).json()
    assert (group["name"], group["role"], group["spec"]) == ("Japan", "destination", JAPAN["spec"])
    assert (group["weight"], group["enabled"]) == (1.0, True)
    assert (group["airports"], group["unresolved"]) == (["KIX", "NRT"], ["Atlantis"])
    assert group["places"][0] == {
        "iata": "KIX",
        "name": "Kansai",
        "city": "Osaka",
        "country": "Japan",
        "lat": 34.43,
        "lon": 135.24,
    }
    assert client.get("/api/groups").json() == [group]
    assert scanner.arm_rebuilds == 1


def test_groups_are_listed_origins_first_then_by_weight_and_name(client):
    for group in (JAPAN, HOME, JAPAN | {"name": "Paris", "spec": "CDG", "weight": 3}):
        client.post("/api/groups", json=group)
    assert names(client.get("/api/groups").json()) == ["Home", "Paris", "Japan"]


@pytest.mark.parametrize("body", INCOMPLETE_GROUPS.values(), ids=INCOMPLETE_GROUPS.keys())
def test_an_incomplete_group_is_refused_and_the_arms_are_kept(client, scanner, body):
    response = client.post("/api/groups", json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert client.get("/api/groups").json() == []
    assert scanner.arm_rebuilds == 0


def test_an_edited_group_takes_every_field_of_the_request(client, scanner):
    (created,) = client.post("/api/groups", json=JAPAN).json()
    edit = {"name": "Kansai", "role": "destination", "spec": "KIX", "weight": 2, "enabled": False}
    (edited,) = client.put(f"/api/groups/{created['id']}", json=edit).json()
    assert (edited["id"], edited["name"], edited["airports"]) == (created["id"], "Kansai", ["KIX"])
    assert (edited["weight"], edited["enabled"], edited["unresolved"]) == (2.0, False, [])
    assert scanner.arm_rebuilds == 2


def test_an_edit_that_drops_the_spec_changes_nothing(client, scanner):
    (created,) = client.post("/api/groups", json=JAPAN).json()
    response = client.put(f"/api/groups/{created['id']}", json={"name": "Japan", "role": "origin"})
    assert response.status_code == 422
    assert client.get("/api/groups").json() == [created]
    assert scanner.arm_rebuilds == 1


def test_a_deleted_group_is_gone_and_the_arms_are_rebuilt(client, scanner):
    client.post("/api/groups", json=HOME)
    japan = client.post("/api/groups", json=JAPAN).json()[-1]
    assert names(client.delete(f"/api/groups/{japan['id']}").json()) == ["Home"]
    assert scanner.arm_rebuilds == 3


def test_a_spec_is_resolved_without_storing_a_group(client):
    resolved = client.post("/api/groups/resolve", json={"spec": "Japan, sea, Atlantis"}).json()
    assert resolved == {"airports": ["KIX", "NRT", "SEA"], "unresolved": ["Atlantis"]}
    assert client.post("/api/groups/resolve", json={}).json() == {"airports": [], "unresolved": []}
    assert client.get("/api/groups").json() == []


def test_a_missing_field_is_named_in_the_refusal(client):
    response = client.post("/api/groups", json={"name": "Home", "role": "origin"})
    assert response.json()["detail"] == "spec: Field required"


def test_a_second_group_of_the_same_name_is_a_conflict(client, scanner):
    (created,) = client.post("/api/groups", json=HOME).json()
    response = client.post("/api/groups", json=HOME | {"spec": "SEA"})
    assert response.status_code == 409
    assert response.json()["detail"] == "a group named Home exists already"
    assert client.get("/api/groups").json() == [created]
    assert scanner.arm_rebuilds == 1


def test_a_group_cannot_be_renamed_to_the_name_of_another(client, scanner):
    client.post("/api/groups", json=HOME)
    japan = client.post("/api/groups", json=JAPAN).json()[-1]
    response = client.put(f"/api/groups/{japan['id']}", json=JAPAN | {"name": "Home"})
    assert response.status_code == 409
    assert names(client.get("/api/groups").json()) == ["Home", "Japan"]
    assert scanner.arm_rebuilds == 2


def test_an_edit_of_a_group_that_does_not_exist_is_not_found(client, scanner):
    response = client.put(f"/api/groups/{ID_OF_NO_GROUP}", json=HOME)
    assert response.status_code == 404
    assert response.json()["detail"] == f"no group has the id {ID_OF_NO_GROUP}"
    assert client.get("/api/groups").json() == []
    assert scanner.arm_rebuilds == 0


def test_deleting_a_group_that_does_not_exist_is_not_found(client, scanner):
    (created,) = client.post("/api/groups", json=HOME).json()
    response = client.delete(f"/api/groups/{ID_OF_NO_GROUP}")
    assert response.status_code == 404
    assert client.get("/api/groups").json() == [created]
    assert scanner.arm_rebuilds == 1


def test_a_group_id_that_is_no_number_is_unprocessable(client):
    assert client.delete("/api/groups/first").status_code == 422


def test_a_spec_to_resolve_that_is_no_text_is_unprocessable(client):
    assert client.post("/api/groups/resolve", json={"spec": 7}).status_code == 422
    assert client.post("/api/groups/resolve", json="Japan").status_code == 422


def test_a_group_as_the_interface_lists_it_can_be_sent_back(client):
    (listed,) = client.post("/api/groups", json=JAPAN).json()
    (saved,) = client.put(f"/api/groups/{listed['id']}", json=listed | {"weight": 2}).json()
    assert saved == listed | {"weight": 2.0}
