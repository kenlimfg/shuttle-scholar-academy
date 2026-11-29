from collections.abc import Iterator
from contextlib import contextmanager

from fastapi.testclient import TestClient

from shuttle_scholar.auth.api import SessionResponse
from shuttle_scholar.config import Settings
from shuttle_scholar.main import create_app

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


@contextmanager
def restart_client(client: TestClient, settings: Settings) -> Iterator[TestClient]:
    # Closing HTTP resources alone leaves the application's lifespan and directory lock active.
    client.__exit__(None, None, None)
    with TestClient(
        create_app(settings=settings), base_url=str(client.base_url), client=("127.0.0.1", 1)
    ) as restarted:
        restarted.cookies.update(client.cookies)
        yield restarted
