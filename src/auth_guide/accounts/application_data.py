"""Shared application-owned JSON object operations."""

import json
import math
from copy import deepcopy
from dataclasses import dataclass, field
from uuid import UUID

import jsonpatch
from fastapi import HTTPException

from auth_guide.accounts.models import AccountRecord, SessionRecord


class DataValidationError(ValueError):
    """Report a safe application-data error classification."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(slots=True)
class _FieldSelection:
    whole: bool = False
    children: dict[str, "_FieldSelection"] = field(default_factory=dict)


async def decode_application_json(content: bytes, *, error_code: str = "invalid_data") -> object:
    """Decode request JSON without reflecting submitted values in errors."""
    try:
        value = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise DataValidationError(error_code) from None
    await _validate_finite_numbers(value)
    return value


async def _validate_finite_numbers(value: object) -> None:
    """Reject non-finite values anywhere in an incoming or resulting JSON value."""
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, float) and not math.isfinite(item):
            raise DataValidationError("invalid_data")
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


async def validate_application_data(value: object) -> dict[str, object]:
    """Validate a complete JSON object, including keys nested inside arrays."""
    if not isinstance(value, dict):
        raise DataValidationError("invalid_data")
    await _validate_finite_numbers(value)

    def validate_keys(nested_value: object) -> None:
        if isinstance(nested_value, dict):
            for key, nested in nested_value.items():
                if not isinstance(key, str) or "." in key or "," in key:
                    raise DataValidationError("invalid_data")
                validate_keys(nested)
        elif isinstance(nested_value, list):
            for nested in nested_value:
                validate_keys(nested)

    validate_keys(value)
    return deepcopy(value)


async def replace_application_data(
    record: AccountRecord | SessionRecord, replacement: object, *, token_id: UUID | None = None
) -> None:
    """Replace one complete application data object after recursive key validation."""
    replacement = await validate_application_data(replacement)
    await _update_application_data(record, replacement=replacement, token_id=token_id)


async def patch_application_data(
    record: AccountRecord | SessionRecord, operations: object, *, token_id: UUID | None = None
) -> None:
    """Apply a complete RFC 6902 patch to one application data object."""
    if not isinstance(operations, list) or any(not isinstance(operation, dict) for operation in operations):
        raise DataValidationError("invalid_patch")
    await _update_application_data(record, operations=operations, token_id=token_id)


async def _check_account_write_failure(record: AccountRecord, token_id: UUID | None) -> None:
    """Distinguish invalid identity, denied authority and an unavailable target."""
    if token_id is None:
        raise HTTPException(status_code=401, detail="Identity is invalid")
    connection = record._meta.db
    identity = await connection.execute_query_dict(
        "SELECT t.id FROM account_tokens t JOIN accounts actor ON actor.id = t.account_id "
        "WHERE t.id = ? AND (actor.expires_at IS NULL OR julianday(actor.expires_at) > julianday('now')) "
        "AND (t.session_bound = 0 OR EXISTS (SELECT 1 FROM sessions s "
        "WHERE s.account_token_id = t.id AND s.account_id = actor.id AND s.revoked = 0 "
        "AND julianday(s.access_expires_at) > julianday('now'))) ",
        [str(token_id)],
    )
    if not identity:
        raise HTTPException(status_code=401, detail="Identity is invalid")
    authorised = await connection.execute_query_dict(
        "SELECT t.id FROM account_tokens t JOIN accounts actor ON actor.id = t.account_id "
        "WHERE t.id = ? AND (actor.id = ? OR EXISTS (SELECT 1 FROM json_each(actor.grants) g "
        "WHERE g.value IN ('guide:admin', 'accounts:manage') AND (t.session_bound = 1 OR EXISTS "
        "(SELECT 1 FROM json_each(t.scopes) sc WHERE sc.value = g.value))))",
        [str(token_id), str(record.id)],
    )
    if not authorised:
        raise HTTPException(status_code=403, detail="Token does not permit this operation")
    target = await connection.execute_query_dict(
        "SELECT id FROM accounts WHERE id = ? AND (expires_at IS NULL OR julianday(expires_at) > julianday('now'))",
        [str(record.id)],
    )
    if not target:
        raise HTTPException(status_code=404, detail="Account does not exist")


async def _update_application_data(
    record: AccountRecord | SessionRecord,
    *,
    replacement: dict[str, object] | None = None,
    operations: list[dict[str, object]] | None = None,
    token_id: UUID | None = None,
) -> None:
    """Apply a conditional update, recomputing patches after competing writes."""
    model = type(record)
    for _ in range(16):
        current = await model.get_or_none(id=record.id)
        if current is None:
            if isinstance(record, AccountRecord):
                await _check_account_write_failure(record, token_id)
            raise HTTPException(status_code=401, detail="Identity is invalid")
        if isinstance(current, SessionRecord) and (current.revoked or current.account_token_id is None):
            raise HTTPException(status_code=401, detail="Session is invalid")
        if operations is not None:
            try:
                result = jsonpatch.JsonPatch(operations).apply(deepcopy(current.data))
            except (jsonpatch.JsonPatchException, jsonpatch.JsonPointerException, TypeError, ValueError):
                raise DataValidationError("invalid_patch") from None
            value = await validate_application_data(result)
        else:
            assert replacement is not None
            value = replacement
        if isinstance(current, SessionRecord):
            connection = current._meta.db
            json_field = current._meta.fields_map["data"]
            changed, _ = await connection.execute_query(
                "UPDATE sessions SET data = ? WHERE id = ? AND data = ? "
                "AND revoked = 0 AND account_token_id = ? AND browser_api_token IS NOT NULL "
                "AND julianday(access_expires_at) > julianday('now') "
                "AND EXISTS (SELECT 1 FROM accounts WHERE accounts.id = sessions.account_id "
                "AND (accounts.expires_at IS NULL OR julianday(accounts.expires_at) > julianday('now')))",
                [
                    json_field.to_db_value(value, current),
                    str(current.id),
                    json_field.to_db_value(current.data, current),
                    str(current.account_token_id),
                ],
            )
            if not changed:
                rows = await connection.execute_query_dict(
                    "SELECT id FROM sessions WHERE id = ? "
                    "AND revoked = 0 AND account_token_id = ? AND browser_api_token IS NOT NULL "
                    "AND julianday(access_expires_at) > julianday('now') "
                    "AND EXISTS (SELECT 1 FROM accounts WHERE accounts.id = sessions.account_id "
                    "AND (accounts.expires_at IS NULL OR julianday(accounts.expires_at) > julianday('now')))",
                    [str(current.id), str(current.account_token_id)],
                )
                if not rows:
                    raise HTTPException(status_code=401, detail="Session is invalid")
        else:
            if token_id is None:
                raise HTTPException(status_code=401, detail="Identity is invalid")
            connection = current._meta.db
            json_field = current._meta.fields_map["data"]
            changed, _ = await connection.execute_query(
                "UPDATE accounts SET data = ? WHERE id = ? AND data = ? "
                "AND (accounts.expires_at IS NULL OR julianday(accounts.expires_at) > julianday('now')) "
                "AND EXISTS (SELECT 1 FROM account_tokens t JOIN accounts actor ON actor.id = t.account_id "
                "WHERE t.id = ? AND (actor.expires_at IS NULL OR julianday(actor.expires_at) > julianday('now')) "
                "AND (actor.id = accounts.id OR EXISTS (SELECT 1 FROM json_each(actor.grants) g "
                "WHERE g.value IN ('guide:admin', 'accounts:manage') AND (t.session_bound = 1 OR EXISTS "
                "(SELECT 1 FROM json_each(t.scopes) sc WHERE sc.value = g.value)))) "
                "AND (t.session_bound = 0 OR EXISTS (SELECT 1 FROM sessions s "
                "WHERE s.account_token_id = t.id AND s.account_id = actor.id AND s.revoked = 0 "
                "AND julianday(s.access_expires_at) > julianday('now'))))",
                [
                    json_field.to_db_value(value, current),
                    str(current.id),
                    json_field.to_db_value(current.data, current),
                    str(token_id),
                ],
            )
            if not changed:
                rows = await connection.execute_query_dict(
                    "SELECT id FROM accounts WHERE id = ? "
                    "AND (accounts.expires_at IS NULL OR julianday(accounts.expires_at) > julianday('now')) "
                    "AND EXISTS (SELECT 1 FROM account_tokens t JOIN accounts actor ON actor.id = t.account_id "
                    "WHERE t.id = ? AND (actor.expires_at IS NULL OR julianday(actor.expires_at) > julianday('now')) "
                    "AND (actor.id = accounts.id OR EXISTS (SELECT 1 FROM json_each(actor.grants) g "
                    "WHERE g.value IN ('guide:admin', 'accounts:manage') AND (t.session_bound = 1 OR EXISTS "
                    "(SELECT 1 FROM json_each(t.scopes) sc WHERE sc.value = g.value)))) "
                    "AND (t.session_bound = 0 OR EXISTS (SELECT 1 FROM sessions s "
                    "WHERE s.account_token_id = t.id AND s.account_id = actor.id AND s.revoked = 0 "
                    "AND julianday(s.access_expires_at) > julianday('now'))))",
                    [str(current.id), str(token_id)],
                )
                if not rows:
                    await _check_account_write_failure(current, token_id)
        if changed:
            record.data = value
            return
    raise HTTPException(status_code=503, detail="Application data is temporarily unavailable")


async def read_application_data(record: AccountRecord | SessionRecord, fields: str | None = None) -> dict[str, object]:
    """Return complete or selectively nested application-owned JSON data."""
    if fields is None:
        return deepcopy(record.data)

    root = _FieldSelection()
    for selection in fields.split(","):
        parts = selection.split(".")
        if any(not part for part in parts):
            raise DataValidationError("invalid_fields")
        node = root
        for part in parts:
            node = node.children.setdefault(part, _FieldSelection())
        node.whole = True

    missing = object()

    def project(node: _FieldSelection, current: object) -> dict[str, object]:
        source = current if isinstance(current, dict) else {}
        result = {}
        for name, child in node.children.items():
            value = source.get(name, missing)
            if child.whole:
                result[name] = None if value is missing else deepcopy(value)
            else:
                result[name] = project(child, value)
        return result

    return project(root, record.data)
