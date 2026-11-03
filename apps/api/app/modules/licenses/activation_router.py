"""Laboratory single-use license activation API router.

Endpoints:
- POST /api/v1/lab/activation/validate: Validates email and 16-digit license key; issues session token.
- POST /api/v1/lab/activation/send-otp: Dispatches verification OTP exclusively to registered email.
- POST /api/v1/lab/activation/verify-otp: Verifies OTP code with attempt tracking.
- POST /api/v1/lab/activation/complete: Atomically establishes credentials and redeems license.
"""

import logging

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.engine import get_db_session
from app.modules.licenses.activation_schemas import (
    CompleteActivationRequest,
    CompleteActivationResponse,
    SendOtpRequest,
    SendOtpResponse,
    ValidateLicenseRequest,
    ValidateLicenseResponse,
    VerifyOtpRequest,
    VerifyOtpResponse,
)
from app.modules.licenses.activation_service import (
    ActivationService,
    get_activation_service,
)

logger = logging.getLogger("app.activation.router")

activation_router = APIRouter(prefix="/activation", tags=["Laboratory Activation"])


def _extract_client_ip(request: Request) -> str:
    """Extracts client IP address safely considering reverse proxies."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


@activation_router.post(
    "/validate",
    response_model=ValidateLicenseResponse,
    status_code=status.HTTP_200_OK,
    summary="Validate License Key and Registered Email",
    description="Validates a 16-digit license key and registered email. Issues a short-lived activation session token on success.",
)
async def validate_activation_credentials(
    request: Request,
    payload: ValidateLicenseRequest,
    db: AsyncSession = Depends(get_db_session),
    activation_service: ActivationService = Depends(get_activation_service),
) -> ValidateLicenseResponse:
    """Step 1: Validates license credentials and issues a short-lived activation session token."""
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await activation_service.validate_license(
        session=db,
        payload=payload,
        ip_address=client_ip,
        user_agent=user_agent,
    )


@activation_router.post(
    "/send-otp",
    response_model=SendOtpResponse,
    status_code=status.HTTP_200_OK,
    summary="Dispatch Verification Code (OTP)",
    description="Dispatches a 6-digit verification code exclusively to the registered email bound to the activation session.",
)
async def send_activation_otp(
    request: Request,
    payload: SendOtpRequest,
    db: AsyncSession = Depends(get_db_session),
    activation_service: ActivationService = Depends(get_activation_service),
) -> SendOtpResponse:
    """Step 2: Dispatches verification OTP code to the registered email."""
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await activation_service.send_otp(
        session=db,
        activation_token=payload.activation_token,
        ip_address=client_ip,
        user_agent=user_agent,
    )


@activation_router.post(
    "/verify-otp",
    response_model=VerifyOtpResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify Ownership Code (OTP)",
    description="Validates the 6-digit verification code against the active challenge.",
)
async def verify_activation_otp(
    payload: VerifyOtpRequest,
    db: AsyncSession = Depends(get_db_session),
    activation_service: ActivationService = Depends(get_activation_service),
) -> VerifyOtpResponse:
    """Step 3: Verifies submitted OTP verification code."""
    return await activation_service.verify_otp(
        session=db,
        activation_token=payload.activation_token,
        otp_code=payload.otp_code,
    )


@activation_router.post(
    "/complete",
    response_model=CompleteActivationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Complete Laboratory Activation",
    description="Sets administrator password, provisions the primary Lab Admin account, starts the subscription period, and redeems the license.",
)
async def complete_activation(
    request: Request,
    payload: CompleteActivationRequest,
    db: AsyncSession = Depends(get_db_session),
    activation_service: ActivationService = Depends(get_activation_service),
) -> CompleteActivationResponse:
    """Step 4: Atomically establishes credentials and permanently redeems the license key."""
    client_ip = _extract_client_ip(request)
    user_agent = request.headers.get("user-agent")

    return await activation_service.complete_activation(
        session=db,
        payload=payload,
        ip_address=client_ip,
        user_agent=user_agent,
    )
