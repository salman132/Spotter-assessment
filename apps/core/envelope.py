"""Response envelopes (docs/standards/01-api-contract.md §7-§8)."""

from collections.abc import Mapping, Sequence

import orjson

from apps.core.errors import ErrorCode, FieldError


def success_body(
    message: str,
    data: Mapping[str, object],
    meta: Mapping[str, object],
    links: Mapping[str, str],
) -> dict[str, object]:
    return {"success": True, "message": message, "data": data, "meta": meta, "links": links}


def error_body(
    code: ErrorCode,
    message: str,
    request_id: str,
    errors: Sequence[FieldError] = (),
) -> dict[str, object]:
    body: dict[str, object] = {"success": False, "code": code.value, "message": message}
    if errors:
        body["errors"] = [
            {"field": error.field, "code": error.code, "message": error.message} for error in errors
        ]
    body["request_id"] = request_id
    return body


def dumps(obj: object) -> bytes:
    """Serialize to compact JSON. Key order is the insertion order (part of the contract)."""
    return orjson.dumps(obj)
