from apps.core.envelope import dumps, error_body, success_body
from apps.core.errors import HTTP_STATUS, ErrorCode, FieldError


def test_error_body_without_field_errors_omits_errors_key() -> None:
    body = error_body(ErrorCode.NOT_FOUND, "Resource not found.", "req-1")
    assert body == {
        "success": False,
        "code": "NOT_FOUND",
        "message": "Resource not found.",
        "request_id": "req-1",
    }


def test_error_body_with_field_errors_lists_them_in_order() -> None:
    body = error_body(
        ErrorCode.VALIDATION_FAILED,
        "One or more validation errors occurred.",
        "req-2",
        [FieldError("start", "REQUIRED", "This parameter is required.")],
    )
    assert list(body) == ["success", "code", "message", "errors", "request_id"]
    assert body["errors"] == [
        {"field": "start", "code": "REQUIRED", "message": "This parameter is required."}
    ]


def test_success_body_key_order_is_fixed() -> None:
    assert list(success_body("ok", {}, {}, {})) == ["success", "message", "data", "meta", "links"]


def test_dumps_preserves_insertion_order_and_is_compact() -> None:
    assert dumps({"b": 1, "a": [1.5, None]}) == b'{"b":1,"a":[1.5,null]}'


def test_every_error_code_has_an_http_status() -> None:
    assert set(HTTP_STATUS) == set(ErrorCode)
    assert HTTP_STATUS[ErrorCode.VALIDATION_FAILED] == 422
    assert HTTP_STATUS[ErrorCode.ROUTING_PROVIDER_TIMEOUT] == 504
    assert HTTP_STATUS[ErrorCode.SERVICE_UNAVAILABLE] == 503
