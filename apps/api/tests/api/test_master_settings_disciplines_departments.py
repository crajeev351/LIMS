import secrets
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security.jwt import AUDIENCE_SUPER_ADMIN, get_jwt_service
from app.infrastructure.db.engine import get_db_session
from app.infrastructure.db.rls import set_super_admin_context
from app.main import create_app
from app.modules.common.enums import UserType
from app.modules.licenses.models import RefreshSession
from app.modules.platform.models import PlatformAdmin, PlatformRole


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
    factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, autoflush=False, expire_on_commit=False
    )
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    app = create_app()
    app.dependency_overrides[get_db_session] = lambda: db_session

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


async def setup_super_admin(session: AsyncSession) -> tuple[PlatformAdmin, str]:
    await set_super_admin_context(session, True)
    jwt_service = get_jwt_service()

    role = PlatformRole(
        id=uuid.uuid4(),
        name=f"TEST_SUPER_ADMIN_{uuid.uuid4().hex[:6]}",
        permissions=["*"],
        is_system=False,
    )
    session.add(role)
    await session.flush()

    admin = PlatformAdmin(
        id=uuid.uuid4(),
        role_id=role.id,
        email=f"sa_{uuid.uuid4().hex[:8]}@imperium.local",
        password_hash="testhash",
        full_name="Platform Super Admin",
        is_active=True,
    )
    session.add(admin)
    await session.flush()

    refresh_raw = secrets.token_hex(64)
    session_row = RefreshSession(
        id=uuid.uuid4(),
        user_type=UserType.PLATFORM_ADMIN.value,
        user_id=admin.id,
        token_hash=jwt_service.hash_refresh_token(refresh_raw),
        expires_at=datetime.now(UTC) + timedelta(days=7),
        is_revoked=False,
    )
    session.add(session_row)
    await session.flush()

    token = jwt_service.create_access_token(
        subject=str(admin.id),
        audience=AUDIENCE_SUPER_ADMIN,
        session_id=session_row.id,
        role=role.name,
        user_type=UserType.PLATFORM_ADMIN.value,
    )
    return admin, token


@pytest.mark.asyncio
async def test_disciplines_lifecycle(client: AsyncClient, db_session: AsyncSession) -> None:
    _, token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. List disciplines - verify MECHANICAL_CIVIL is present
    res = await client.get("/api/v1/super-admin/master-settings/disciplines", headers=headers)
    assert res.status_code == 200
    disciplines = res.json()
    codes = [d["code"] for d in disciplines]
    assert "MECHANICAL_CIVIL" in codes
    mech_civil = next(d for d in disciplines if d["code"] == "MECHANICAL_CIVIL")
    assert mech_civil["name"] == "Mechanical / Civil Construction"

    # 2. Create a new custom discipline
    test_code = f"TEST_DISC_{uuid.uuid4().hex[:6].upper()}"
    create_res = await client.post(
        "/api/v1/super-admin/master-settings/disciplines",
        json={
            "code": test_code,
            "name": "Acoustic Engineering",
            "description": "Sound vibration and acoustic material testing",
            "is_active": True,
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["code"] == test_code
    assert created["name"] == "Acoustic Engineering"

    # 3. Update the discipline
    update_res = await client.put(
        f"/api/v1/super-admin/master-settings/disciplines/{test_code}",
        json={
            "name": "Advanced Acoustic Engineering",
            "description": "Updated description",
            "is_active": True,
        },
        headers=headers,
    )
    assert update_res.status_code == 200
    assert update_res.json()["name"] == "Advanced Acoustic Engineering"

    # 4. Delete the discipline
    del_res = await client.delete(
        f"/api/v1/super-admin/master-settings/disciplines/{test_code}",
        headers=headers,
    )
    assert del_res.status_code == 204

    # 5. Verify it's deleted
    res_after = await client.get("/api/v1/super-admin/master-settings/disciplines", headers=headers)
    after_codes = [d["code"] for d in res_after.json()]
    assert test_code not in after_codes


@pytest.mark.asyncio
async def test_departments_lifecycle(client: AsyncClient, db_session: AsyncSession) -> None:
    _, token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. List departments
    res = await client.get("/api/v1/super-admin/master-settings/departments", headers=headers)
    assert res.status_code == 200
    departments = res.json()
    dept_codes = [d["code"] for d in departments]
    assert "BUILDING_MATERIALS" in dept_codes

    # 2. Create a new custom department
    test_code = f"TEST_DEPT_{uuid.uuid4().hex[:6].upper()}"
    create_res = await client.post(
        "/api/v1/super-admin/master-settings/departments",
        json={
            "code": test_code,
            "name": "Polymer & Rubber Division",
            "description": "Polymer synthesis and elasticity testing section",
            "is_active": True,
        },
        headers=headers,
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["code"] == test_code
    assert created["name"] == "Polymer & Rubber Division"

    # 3. Update the department
    update_res = await client.put(
        f"/api/v1/super-admin/master-settings/departments/{test_code}",
        json={
            "name": "Polymer, Rubber & Composites Division",
            "description": "Updated section details",
            "is_active": True,
        },
        headers=headers,
    )
    assert update_res.status_code == 200
    assert update_res.json()["name"] == "Polymer, Rubber & Composites Division"

    # 4. Delete the department
    del_res = await client.delete(
        f"/api/v1/super-admin/master-settings/departments/{test_code}",
        headers=headers,
    )
    assert del_res.status_code == 204

    # 5. Verify it's removed
    res_after = await client.get("/api/v1/super-admin/master-settings/departments", headers=headers)
    after_codes = [d["code"] for d in res_after.json()]
    assert test_code not in after_codes


@pytest.mark.asyncio
async def test_master_test_with_department_and_mech_civil(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    _, token = await setup_super_admin(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    test_code = f"MT-MC-{uuid.uuid4().hex[:6].upper()}"
    res = await client.post(
        "/api/v1/super-admin/master-tests",
        json={
            "code": test_code,
            "name": "Flexural Strength of Concrete Beams",
            "discipline": "MECHANICAL_CIVIL",
            "department": "Civil & Building Materials Testing Division",
            "sub_discipline": "Structural Concrete",
            "default_turnaround_days": 14,
            "nabl_accredited": True,
        },
        headers=headers,
    )
    assert res.status_code == 201
    data = res.json()
    assert data["code"] == test_code
    assert data["discipline"] == "MECHANICAL_CIVIL"
    assert data["department"] == "Civil & Building Materials Testing Division"
