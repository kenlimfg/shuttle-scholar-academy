from fastapi.testclient import TestClient

from shuttle_scholar.auth.api import SessionResponse

OWNER_EMAIL = "owner@example.com"
OWNER_PASSWORD = "A proper demo password 123!"
OWNER_REQUEST = {
    "business_name": "Sample Academy",
    "display_name": "Sample Owner",
    "email": OWNER_EMAIL,
    "password": OWNER_PASSWORD,
}


def bootstrap_owner(client: TestClient) -> SessionResponse:
    response = client.post("/api/v1/auth/bootstrap", json=OWNER_REQUEST)
    assert response.status_code == 201, response.text
    return SessionResponse.model_validate(response.json())
