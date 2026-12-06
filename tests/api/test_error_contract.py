from django.test import Client


def test_unknown_url_returns_enveloped_404(client: Client) -> None:
    response = client.get("/nope/")
    body = response.json()
    assert response.status_code == 404
    assert response["Content-Type"] == "application/json"
    assert body["success"] is False
    assert body["code"] == "NOT_FOUND"
    assert body["message"]
    assert "request_id" in body


def test_post_returns_enveloped_405(client: Client) -> None:
    response = client.post("/api/v1/_probe/")
    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"


def test_validation_error_returns_422_with_field_errors(client: Client) -> None:
    response = client.get("/api/v1/_probe/")
    body = response.json()
    assert response.status_code == 422
    assert body["code"] == "VALIDATION_FAILED"
    assert body["errors"] == [
        {"field": "count", "code": "REQUIRED", "message": "This parameter is required."}
    ]


def test_out_of_range_value_maps_to_out_of_range(client: Client) -> None:
    response = client.get("/api/v1/_probe/", {"count": "9"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "OUT_OF_RANGE"


def test_unexpected_exception_returns_500_without_internals(client: Client) -> None:
    client.raise_request_exception = False
    response = client.get("/api/v1/_boom/")
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in response.content.decode()
    assert "Traceback" not in response.content.decode()


def test_accept_excluding_json_returns_406(client: Client) -> None:
    response = client.get("/api/v1/_probe/", {"count": "1"}, HTTP_ACCEPT="text/html")
    assert response.status_code == 406
    assert response.json()["code"] == "NOT_ACCEPTABLE"
