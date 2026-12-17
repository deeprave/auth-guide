"""Public signup input validation behaviour."""

import pytest

from auth_guide.accounts.signup import valid_signup_name, valid_signup_password


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Wonderful123!", False),
        ("!123Wonderful", False),
        ("Wonderful123$", False),
        ("Wonderful123!Garden", True),
        ("wonderful123!garden", False),
        ("WONDERFUL123!GARDEN", False),
        ("Wonderful!Garden", False),
        ("Wonderful123Garden", False),
        ("Word123!", False),
    ],
)
async def test_signup_password_policy(value, expected):
    assert await valid_signup_password(value, {"wonderful"}) is expected


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, True), ("", True), ("Élodie O'Connor-Smith.", True), ("  ", False), ("Ada2", False), ("Ada_Lee", False)],
)
async def test_signup_name_policy(value, expected):
    assert await valid_signup_name(value) is expected


@pytest.mark.anyio
async def test_packaged_dictionary_loads_for_signup():
    from auth_guide.accounts.signup import load_signup_dictionary

    words = await load_signup_dictionary()
    assert not await valid_signup_password("Dictionary123!", words)
    assert await valid_signup_password("Dictionary123!Garden", words)
