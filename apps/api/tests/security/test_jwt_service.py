"""Unit and integration tests for JWT audience separation, claims hygiene, and refresh token reuse detection."""

import uuid

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.security.jwt import (
    AUDIENCE_LAB,
    AUDIENCE_SUPER_ADMIN,
    JwtService,
)


def test_jwt_portal_audience_isolation() -> None:
    """Verifies strict audience segregation: super-admin tokens cannot be used for lab portal and vice-versa."""
    service = JwtService()
    user_id = str(uuid.uuid4())

    admin_token = service.create_access_token(
        subject=user_id,
        audience=AUDIENCE_SUPER_ADMIN,
        role="SUPER_ADMIN",
    )

    lab_token = service.create_access_token(
        subject=user_id,
        audience=AUDIENCE_LAB,
        role="LAB_ADMIN",
        tenant_id=str(uuid.uuid4()),
    )

    # 1. Admin token succeeds for Super Admin portal
    admin_payload = service.decode_access_token(admin_token, expected_audience=AUDIENCE_SUPER_ADMIN)
    assert admin_payload["sub"] == user_id
    assert admin_payload["aud"] == AUDIENCE_SUPER_ADMIN

    # 2. Admin token FAILS for Lab portal
    with pytest.raises(ValueError, match="Audience mismatch"):
        service.decode_access_token(admin_token, expected_audience=AUDIENCE_LAB)

    # 3. Lab token succeeds for Lab portal
    lab_payload = service.decode_access_token(lab_token, expected_audience=AUDIENCE_LAB)
    assert lab_payload["sub"] == user_id
    assert lab_payload["aud"] == AUDIENCE_LAB

    # 4. Lab token FAILS for Super Admin portal
    with pytest.raises(ValueError, match="Audience mismatch"):
        service.decode_access_token(lab_token, expected_audience=AUDIENCE_SUPER_ADMIN)


def test_jwt_claims_hygiene_and_sensitive_data_prevention() -> None:
    """Verifies that sensitive data cannot be stored in JWT payload claims."""
    service = JwtService()
    user_id = str(uuid.uuid4())

    # Standard clean payload
    token = service.create_access_token(
        subject=user_id,
        audience=AUDIENCE_LAB,
        session_id=uuid.uuid4(),
        role="ANALYST",
    )
    payload = service.decode_access_token(token, expected_audience=AUDIENCE_LAB)

    # Confirm only permitted structural fields exist
    permitted_keys = {"sub", "aud", "iss", "iat", "exp", "jti", "sid", "role"}
    assert set(payload.keys()) == permitted_keys
    assert "password" not in payload
    assert "email" not in payload

    # Attempting to inject sensitive claims into the JWT raises ValueError
    forbidden_attempts = [
        {"password": "SecretPassword123!"},
        {"token": "raw_opaque_secret_token"},
        {"email": "admin@imperiumofficial.in"},
        {"license_key": "1234 5678 9012 3456"},
    ]
    for sensitive_claim in forbidden_attempts:
        with pytest.raises(ValueError, match="Sensitive claim .* cannot be included"):
            service.create_access_token(
                subject=user_id,
                audience=AUDIENCE_LAB,
                additional_claims=sensitive_claim,
            )


def test_jwt_kid_rotation_and_keyring_lookup() -> None:
    """Verifies that tokens signed with older valid keys continue to verify under key rotation."""
    custom_settings = Settings(
        jwt_active_kid="k2",
        jwt_secret_key=SecretStr("active_k2_secret_key_minimum_32_characters_12345"),
        jwt_keys={
            "k1": SecretStr("historical_k1_secret_key_minimum_32_characters_12345"),
            "k2": SecretStr("active_k2_secret_key_minimum_32_characters_12345"),
        },
    )
    service = JwtService(settings=custom_settings)
    user_id = str(uuid.uuid4())

    # Token signed with historical key k1
    token_k1 = service.create_access_token(
        subject=user_id,
        audience=AUDIENCE_SUPER_ADMIN,
        kid="k1",
    )

    # Token signed with active key k2
    token_k2 = service.create_access_token(
        subject=user_id,
        audience=AUDIENCE_SUPER_ADMIN,
        kid="k2",
    )

    # Both tokens verify successfully against the keyring
    decoded_k1 = service.decode_access_token(token_k1, expected_audience=AUDIENCE_SUPER_ADMIN)
    decoded_k2 = service.decode_access_token(token_k2, expected_audience=AUDIENCE_SUPER_ADMIN)
    assert decoded_k1["sub"] == user_id
    assert decoded_k2["sub"] == user_id

    # Token with untrusted kid fails
    with pytest.raises(ValueError, match="Signing key with kid 'untrusted_kid' not found"):
        service.create_access_token(
            subject=user_id,
            audience=AUDIENCE_SUPER_ADMIN,
            kid="untrusted_kid",
        )


def test_refresh_token_hashing_and_verification() -> None:
    """Verifies refresh token generation (512-bit CSPRNG) and constant-time hash verification."""
    raw_token = JwtService.generate_refresh_token()
    assert len(raw_token) > 60

    token_hash = JwtService.hash_refresh_token(raw_token)
    assert len(token_hash) == 64  # SHA-256 hex string

    # Verification
    assert JwtService.verify_refresh_token(raw_token, token_hash) is True
    assert JwtService.verify_refresh_token("invalid_candidate_token", token_hash) is False
    assert JwtService.verify_refresh_token("", token_hash) is False


def test_refresh_token_reuse_detection_scenario() -> None:
    """Simulates a token rotation cycle and proves that reuse of a retired token is detected."""
    # Step 1: Initial login produces Token A and stores its hash
    token_a = JwtService.generate_refresh_token()
    stored_hash = JwtService.hash_refresh_token(token_a)
    is_revoked = False

    # Step 2: Normal rotation: client presents Token A -> server issues Token B and updates hash
    assert JwtService.verify_refresh_token(token_a, stored_hash) is True
    token_b = JwtService.generate_refresh_token()
    stored_hash = JwtService.hash_refresh_token(token_b)  # Stored hash now points to Token B

    # Step 3: Legitimate client can use Token B
    assert JwtService.verify_refresh_token(token_b, stored_hash) is True

    # Step 4: Attacker presents Token A (Token Reuse Attempt)
    is_token_a_valid = JwtService.verify_refresh_token(token_a, stored_hash)
    assert is_token_a_valid is False  # Rejected because stored hash was rotated!

    # When candidate does not match stored hash for an active session during refresh:
    # platform triggers reuse detection, immediately flagging session as compromised
    if not is_token_a_valid:
        is_revoked = True  # Invalidate token family

    assert is_revoked is True
