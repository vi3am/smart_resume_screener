"""Phase 1 consolidation regression tests for AUD-01, AUD-02, and AUD-03.

Covers:
- AUD-01: Membership mutations (transfer, leave, role update, removal) re-checking
  organization suspension after acquiring the Organization FOR UPDATE lock.
- AUD-02: Invitation operations (create, revoke, admin revoke, accept) enforcing
  canonical Organization -> OrganizationInvitation lock order and revalidating
  organization status, caller authorization, and invitation lifecycle state.
- AUD-03: Isolated temporary-schema migration round-trip for f3c8d1e92a14 proving
  revoked invitations cannot be resurrected by downgrade + re-upgrade.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
from threading import Barrier, Event
import uuid

from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import event, func, inspect, text

from app.core.security import create_access_token, hash_password
from app.database import SessionLocal, engine
from app.models.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMembership,
    User,
)
from main import app
from tests.org_helpers import (
    DEFAULT_TEST_PASSWORD,
    isolated_migration_schema,
    provision_owner_organization,
    register_account,
    unique_email,
)


client = TestClient(app)
PASSWORD = DEFAULT_TEST_PASSWORD


def create_platform_admin() -> tuple[int, dict[str, str]]:
    email = unique_email("p1_pa")
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(PASSWORD),
            full_name="Phase 1 Platform Admin",
            is_active=True,
            is_platform_admin=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        uid = user.id
    finally:
        db.close()
    token = create_access_token({"sub": email})
    return uid, {"Authorization": f"Bearer {token}"}


def register_org_owner(prefix: str) -> tuple[int, int, dict[str, str]]:
    email = unique_email(prefix)
    user_id, token = register_account(email)
    org_id = provision_owner_organization(email, name=f"Org {prefix}")
    return user_id, org_id, {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


def add_member(org_id: int, prefix: str, role: str) -> tuple[int, int, dict[str, str]]:
    email = unique_email(prefix)
    user_id, token = register_account(email)
    db = SessionLocal()
    try:
        membership = OrganizationMembership(
            organization_id=org_id,
            user_id=user_id,
            role=role,
        )
        db.add(membership)
        db.commit()
        db.refresh(membership)
        membership_id = membership.id
    finally:
        db.close()
    return user_id, membership_id, {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}


@contextmanager
def pause_once_after_unlocked_query(
    table_fragments: str | tuple[str, ...],
    reached: Event,
    release: Event,
):
    """Deterministically pause the in-flight request right after its first unlocked SELECT."""
    fragments = (table_fragments,) if isinstance(table_fragments, str) else table_fragments
    upper_fragments = tuple(f.upper() for f in fragments)
    fired = [False]

    def listener(conn, cursor, statement, parameters, context, executemany):
        if fired[0]:
            return
        upper = statement.upper()
        if (
            "SELECT" in upper
            and any(frag in upper for frag in upper_fragments)
            and "FOR UPDATE" not in upper
        ):
            fired[0] = True
            reached.set()
            assert release.wait(timeout=10), "Timed out waiting for concurrent actor to commit"

    event.listen(engine, "after_cursor_execute", listener)
    try:
        yield
    finally:
        event.remove(engine, "after_cursor_execute", listener)


# ---------------------------------------------------------------------------
# AUD-01 — Membership mutation suspension race tests
# ---------------------------------------------------------------------------


def test_aud01_transfer_ownership_blocked_when_suspended_after_dependency_check():
    _, pa_headers = create_platform_admin()
    owner_id, org_id, owner_headers = register_org_owner("aud01_tr_owner")
    admin_id, _, _ = add_member(org_id, "aud01_tr_admin", "admin")

    reached, release = Event(), Event()

    def do_transfer() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                f"/organizations/{org_id}/transfer-ownership",
                json={"new_owner_user_id": admin_id},
                headers=owner_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_transfer)
            assert reached.wait(timeout=10)
            sus = client.post(f"/organizations/{org_id}/suspend", headers=pa_headers)
            assert sus.status_code == 200, sus.text
            release.set()
            transfer_status = fut.result(timeout=10)

    assert transfer_status == 409
    db = SessionLocal()
    try:
        org = db.get(Organization, org_id)
        assert org.status == "suspended"
        roles = {
            m.user_id: m.role
            for m in db.query(OrganizationMembership)
            .filter(OrganizationMembership.organization_id == org_id)
            .all()
        }
        assert roles == {owner_id: "owner", admin_id: "admin"}
    finally:
        db.close()


def test_aud01_leave_organization_blocked_when_suspended_after_dependency_check():
    _, pa_headers = create_platform_admin()
    owner_id, org_id, _ = register_org_owner("aud01_lv_owner")
    member_id, _, member_headers = add_member(org_id, "aud01_lv_member", "recruiter")

    reached, release = Event(), Event()

    def do_leave() -> int:
        with TestClient(app) as local_client:
            return local_client.delete(
                f"/organizations/{org_id}/leave",
                headers=member_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_leave)
            assert reached.wait(timeout=10)
            assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
            release.set()
            leave_status = fut.result(timeout=10)

    assert leave_status == 409
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).status == "suspended"
        assert (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == member_id,
            )
            .count()
            == 1
        )
        assert (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == owner_id,
                OrganizationMembership.role == "owner",
            )
            .count()
            == 1
        )
    finally:
        db.close()


def test_aud01_update_member_role_blocked_when_suspended_after_dependency_check():
    _, pa_headers = create_platform_admin()
    _, org_id, owner_headers = register_org_owner("aud01_ur_owner")
    _, member_membership_id, _ = add_member(org_id, "aud01_ur_member", "recruiter")

    reached, release = Event(), Event()

    def do_update_role() -> int:
        with TestClient(app) as local_client:
            return local_client.patch(
                f"/organizations/{org_id}/members/{member_membership_id}",
                params={"role": "viewer"},
                headers=owner_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_update_role)
            assert reached.wait(timeout=10)
            assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
            release.set()
            update_status = fut.result(timeout=10)

    assert update_status == 409
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).status == "suspended"
        assert db.get(OrganizationMembership, member_membership_id).role == "recruiter"
    finally:
        db.close()


def test_aud01_remove_member_blocked_when_suspended_after_dependency_check():
    _, pa_headers = create_platform_admin()
    _, org_id, owner_headers = register_org_owner("aud01_rm_owner")
    _, member_membership_id, _ = add_member(org_id, "aud01_rm_member", "viewer")

    reached, release = Event(), Event()

    def do_remove() -> int:
        with TestClient(app) as local_client:
            return local_client.delete(
                f"/organizations/{org_id}/members/{member_membership_id}",
                headers=owner_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_remove)
            assert reached.wait(timeout=10)
            assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
            release.set()
            remove_status = fut.result(timeout=10)

    assert remove_status == 409
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).status == "suspended"
        assert db.get(OrganizationMembership, member_membership_id) is not None
    finally:
        db.close()


def test_aud01_concurrent_transfer_and_suspend_serialize_consistently():
    _, pa_headers = create_platform_admin()
    owner_id, org_id, owner_headers = register_org_owner("aud01_bar_owner")
    admin_id, _, _ = add_member(org_id, "aud01_bar_admin", "admin")
    barrier = Barrier(2)

    def do_transfer() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org_id}/transfer-ownership",
                json={"new_owner_user_id": admin_id},
                headers=owner_headers,
            ).status_code

    def do_suspend() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org_id}/suspend",
                headers=pa_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_tr = pool.submit(do_transfer)
        f_su = pool.submit(do_suspend)
        tr_status = f_tr.result(timeout=10)
        su_status = f_su.result(timeout=10)

    assert su_status == 200
    assert tr_status in {200, 409}
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).status == "suspended"
        owners = [
            m.user_id
            for m in db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.role == "owner",
            )
            .all()
        ]
        assert len(owners) == 1
        assert owners == ([admin_id] if tr_status == 200 else [owner_id])
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-02 — Invitation suspension, authorization, and accept-vs-revoke races
# ---------------------------------------------------------------------------


def test_aud02_create_invitation_blocked_when_suspended_after_dependency_check():
    _, pa_headers = create_platform_admin()
    _, org_id, owner_headers = register_org_owner("aud02_ci_sus_owner")
    invitee_email = unique_email("aud02_ci_sus_target")

    reached, release = Event(), Event()

    def do_invite() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                f"/organizations/{org_id}/invitations",
                json={"email": invitee_email, "role": "recruiter"},
                headers=owner_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_invite)
            assert reached.wait(timeout=10)
            assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
            release.set()
            inv_status = fut.result(timeout=10)

    assert inv_status == 409
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).status == "suspended"
        assert (
            db.query(OrganizationInvitation)
            .filter(OrganizationInvitation.organization_id == org_id)
            .count()
            == 0
        )
    finally:
        db.close()


def test_aud02_revoke_invitation_blocked_when_suspended_after_dependency_check():
    _, pa_headers = create_platform_admin()
    _, org_id, owner_headers = register_org_owner("aud02_ri_sus_owner")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("aud02_ri_sus_target"), "role": "viewer"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]

    reached, release = Event(), Event()

    def do_revoke() -> int:
        with TestClient(app) as local_client:
            return local_client.delete(
                f"/organizations/{org_id}/invitations/{inv_id}",
                headers=owner_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_revoke)
            assert reached.wait(timeout=10)
            assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
            release.set()
            rev_status = fut.result(timeout=10)

    assert rev_status == 409
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, inv_id)
        assert row.status == "pending" and row.revoked_at is None
    finally:
        db.close()


def test_aud02_accept_invitation_blocked_when_suspended_concurrently():
    _, pa_headers = create_platform_admin()
    _, org_id, owner_headers = register_org_owner("aud02_ai_sus_owner")
    invitee_email = unique_email("aud02_ai_sus_target")
    inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": invitee_email, "role": "recruiter"},
        headers=owner_headers,
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    raw_token = inv.json()["token"]
    invitee_id, invitee_token = register_account(invitee_email)

    reached, release = Event(), Event()

    def do_accept() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                "/organizations/invitations/accept",
                json={"token": raw_token},
                headers={"Authorization": f"Bearer {invitee_token}"},
            ).status_code

    # Pause right after the unlocked invitation locator read (or pre-fix unlocked org read)
    with pause_once_after_unlocked_query(
        ("FROM organization_invitations", "FROM organizations"),
        reached,
        release,
    ):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_accept)
            assert reached.wait(timeout=10)
            assert client.post(f"/organizations/{org_id}/suspend", headers=pa_headers).status_code == 200
            release.set()
            accept_status = fut.result(timeout=10)

    assert accept_status == 409
    db = SessionLocal()
    try:
        assert db.get(Organization, org_id).status == "suspended"
        row = db.get(OrganizationInvitation, inv_id)
        assert row.status == "pending" and row.accepted_at is None
        assert (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == invitee_id,
            )
            .count()
            == 0
        )
    finally:
        db.close()


def test_aud02_role_downgrade_blocks_in_flight_create_and_revoke_invitation():
    _, org_id, owner_headers = register_org_owner("aud02_dg_owner")
    _, admin_membership_id, admin_headers = add_member(org_id, "aud02_dg_admin", "admin")

    existing_inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("aud02_dg_existing"), "role": "viewer"},
        headers=owner_headers,
    )
    assert existing_inv.status_code == 201
    existing_inv_id = existing_inv.json()["id"]

    # 1. Downgrade admin -> viewer while admin's create_invitation is in-flight
    reached, release = Event(), Event()
    new_email = unique_email("aud02_dg_new")

    def do_create() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                f"/organizations/{org_id}/invitations",
                json={"email": new_email, "role": "viewer"},
                headers=admin_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached, release):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_create)
            assert reached.wait(timeout=10)
            patch_res = client.patch(
                f"/organizations/{org_id}/members/{admin_membership_id}",
                params={"role": "viewer"},
                headers=owner_headers,
            )
            assert patch_res.status_code == 200, patch_res.text
            release.set()
            create_status = fut.result(timeout=10)

    assert create_status == 403
    db = SessionLocal()
    try:
        assert (
            db.query(OrganizationInvitation)
            .filter(
                OrganizationInvitation.organization_id == org_id,
                func.lower(OrganizationInvitation.email) == new_email,
            )
            .count()
            == 0
        )
    finally:
        db.close()

    # 2. Promote back to admin, then downgrade while admin's revoke_invitation is in-flight
    assert (
        client.patch(
            f"/organizations/{org_id}/members/{admin_membership_id}",
            params={"role": "admin"},
            headers=owner_headers,
        ).status_code
        == 200
    )

    reached2, release2 = Event(), Event()

    def do_revoke() -> int:
        with TestClient(app) as local_client:
            return local_client.delete(
                f"/organizations/{org_id}/invitations/{existing_inv_id}",
                headers=admin_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached2, release2):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_revoke)
            assert reached2.wait(timeout=10)
            assert (
                client.patch(
                    f"/organizations/{org_id}/members/{admin_membership_id}",
                    params={"role": "viewer"},
                    headers=owner_headers,
                ).status_code
                == 200
            )
            release2.set()
            revoke_status = fut.result(timeout=10)

    assert revoke_status == 403
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, existing_inv_id)
        assert row.status == "pending" and row.revoked_at is None
    finally:
        db.close()


def test_aud02_membership_removal_blocks_in_flight_create_and_revoke_invitation():
    _, org_id, owner_headers = register_org_owner("aud02_rm_owner")
    _, admin1_membership_id, admin1_headers = add_member(org_id, "aud02_rm_admin1", "admin")
    _, admin2_membership_id, admin2_headers = add_member(org_id, "aud02_rm_admin2", "admin")

    existing_inv = client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": unique_email("aud02_rm_existing"), "role": "viewer"},
        headers=owner_headers,
    )
    assert existing_inv.status_code == 201
    existing_inv_id = existing_inv.json()["id"]

    # 1. Remove admin1 while admin1's create_invitation is in-flight
    reached1, release1 = Event(), Event()
    blocked_email = unique_email("aud02_rm_new")

    def do_create() -> int:
        with TestClient(app) as local_client:
            return local_client.post(
                f"/organizations/{org_id}/invitations",
                json={"email": blocked_email, "role": "recruiter"},
                headers=admin1_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached1, release1):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_create)
            assert reached1.wait(timeout=10)
            assert (
                client.delete(
                    f"/organizations/{org_id}/members/{admin1_membership_id}",
                    headers=owner_headers,
                ).status_code
                == 200
            )
            release1.set()
            create_status = fut.result(timeout=10)

    assert create_status == 403
    db = SessionLocal()
    try:
        assert (
            db.query(OrganizationInvitation)
            .filter(
                OrganizationInvitation.organization_id == org_id,
                func.lower(OrganizationInvitation.email) == blocked_email,
            )
            .count()
            == 0
        )
    finally:
        db.close()

    # 2. Remove admin2 while admin2's revoke_invitation is in-flight
    reached2, release2 = Event(), Event()

    def do_revoke() -> int:
        with TestClient(app) as local_client:
            return local_client.delete(
                f"/organizations/{org_id}/invitations/{existing_inv_id}",
                headers=admin2_headers,
            ).status_code

    with pause_once_after_unlocked_query("FROM organization_memberships", reached2, release2):
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do_revoke)
            assert reached2.wait(timeout=10)
            assert (
                client.delete(
                    f"/organizations/{org_id}/members/{admin2_membership_id}",
                    headers=owner_headers,
                ).status_code
                == 200
            )
            release2.set()
            revoke_status = fut.result(timeout=10)

    assert revoke_status == 403
    db = SessionLocal()
    try:
        row = db.get(OrganizationInvitation, existing_inv_id)
        assert row.status == "pending" and row.revoked_at is None
    finally:
        db.close()


def test_aud02_concurrent_accept_vs_revoke_and_admin_revoke_remain_atomic():
    _, pa_headers = create_platform_admin()
    _, org_id, owner_headers = register_org_owner("aud02_ar_owner")

    for use_admin_endpoint in (False, True):
        # A. Deterministic revoke-first while accept is paused after unlocked locator read
        email_det = unique_email(f"aud02_ar_det_{int(use_admin_endpoint)}")
        inv_det = client.post(
            f"/organizations/{org_id}/invitations",
            json={"email": email_det, "role": "recruiter"},
            headers=owner_headers,
        )
        assert inv_det.status_code == 201
        inv_det_id = inv_det.json()["id"]
        raw_det_token = inv_det.json()["token"]
        det_uid, det_jwt = register_account(email_det)

        reached, release = Event(), Event()

        def do_det_accept(raw_token=raw_det_token, token_jwt=det_jwt) -> int:
            with TestClient(app) as local_client:
                return local_client.post(
                    "/organizations/invitations/accept",
                    json={"token": raw_token},
                    headers={"Authorization": f"Bearer {token_jwt}"},
                ).status_code

        with pause_once_after_unlocked_query("FROM organization_invitations", reached, release):
            with ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(do_det_accept)
                assert reached.wait(timeout=10)
                if use_admin_endpoint:
                    rev_res = client.delete(
                        f"/organizations/{org_id}/admin/invitations/{inv_det_id}",
                        headers=pa_headers,
                    )
                else:
                    rev_res = client.delete(
                        f"/organizations/{org_id}/invitations/{inv_det_id}",
                        headers=owner_headers,
                    )
                assert rev_res.status_code == 200, rev_res.text
                release.set()
                accept_status = fut.result(timeout=10)

        assert accept_status == 400
        db = SessionLocal()
        try:
            row = db.get(OrganizationInvitation, inv_det_id)
            assert row.status == "revoked" and row.revoked_at is not None and row.accepted_at is None
            assert (
                db.query(OrganizationMembership)
                .filter(
                    OrganizationMembership.organization_id == org_id,
                    OrganizationMembership.user_id == det_uid,
                )
                .count()
                == 0
            )
        finally:
            db.close()

        # B. Barrier-synchronized concurrent race (no sleeps; verify both possible winners)
        email_bar = unique_email(f"aud02_ar_bar_{int(use_admin_endpoint)}")
        inv_bar = client.post(
            f"/organizations/{org_id}/invitations",
            json={"email": email_bar, "role": "viewer"},
            headers=owner_headers,
        )
        assert inv_bar.status_code == 201
        inv_bar_id = inv_bar.json()["id"]
        raw_bar_token = inv_bar.json()["token"]
        bar_uid, bar_jwt = register_account(email_bar)
        barrier = Barrier(2)

        def run_accept(sync_barrier=barrier, raw_token=raw_bar_token, token_jwt=bar_jwt) -> int:
            with TestClient(app) as local_client:
                sync_barrier.wait(timeout=10)
                return local_client.post(
                    "/organizations/invitations/accept",
                    json={"token": raw_token},
                    headers={"Authorization": f"Bearer {token_jwt}"},
                ).status_code

        def run_revoke(
            sync_barrier=barrier,
            use_admin=use_admin_endpoint,
            invitation_id=inv_bar_id,
        ) -> int:
            with TestClient(app) as local_client:
                sync_barrier.wait(timeout=10)
                if use_admin:
                    return local_client.delete(
                        f"/organizations/{org_id}/admin/invitations/{invitation_id}",
                        headers=pa_headers,
                    ).status_code
                return local_client.delete(
                    f"/organizations/{org_id}/invitations/{invitation_id}",
                    headers=owner_headers,
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_acc = pool.submit(run_accept)
            f_rev = pool.submit(run_revoke)
            st_acc = f_acc.result(timeout=10)
            st_rev = f_rev.result(timeout=10)

        db = SessionLocal()
        try:
            row = db.get(OrganizationInvitation, inv_bar_id)
            memberships = (
                db.query(OrganizationMembership)
                .filter(
                    OrganizationMembership.organization_id == org_id,
                    OrganizationMembership.user_id == bar_uid,
                )
                .count()
            )
            if st_acc == 200:
                assert st_rev == 409
                assert row.status == "accepted" and row.accepted_at is not None and row.revoked_at is None
                assert memberships == 1
            else:
                assert st_acc == 400
                assert st_rev == 200
                assert row.status == "revoked" and row.revoked_at is not None and row.accepted_at is None
                assert memberships == 0
        finally:
            db.close()


def test_aud02_concurrent_suspend_vs_accept_and_create_serialize_consistently():
    _, pa_headers = create_platform_admin()

    # 1. Barrier race: suspend vs accept_invitation
    _, org1_id, owner1_headers = register_org_owner("aud02_bar_sa_owner")
    inv_email = unique_email("aud02_bar_sa_invitee")
    inv = client.post(
        f"/organizations/{org1_id}/invitations",
        json={"email": inv_email, "role": "recruiter"},
        headers=owner1_headers,
    )
    assert inv.status_code == 201
    inv_id = inv.json()["id"]
    raw_token = inv.json()["token"]
    invitee_id, invitee_jwt = register_account(inv_email)
    b1 = Barrier(2)

    def do_accept() -> int:
        with TestClient(app) as local_client:
            b1.wait(timeout=10)
            return local_client.post(
                "/organizations/invitations/accept",
                json={"token": raw_token},
                headers={"Authorization": f"Bearer {invitee_jwt}"},
            ).status_code

    def do_suspend_1() -> int:
        with TestClient(app) as local_client:
            b1.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org1_id}/suspend",
                headers=pa_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_acc = pool.submit(do_accept)
        f_sus = pool.submit(do_suspend_1)
        st_acc = f_acc.result(timeout=10)
        st_sus = f_sus.result(timeout=10)

    assert st_sus == 200
    assert st_acc in {200, 409}
    db = SessionLocal()
    try:
        assert db.get(Organization, org1_id).status == "suspended"
        row = db.get(OrganizationInvitation, inv_id)
        memberships = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == org1_id,
                OrganizationMembership.user_id == invitee_id,
            )
            .count()
        )
        if st_acc == 200:
            assert row.status == "accepted" and row.accepted_at is not None
            assert memberships == 1
        else:
            assert row.status == "pending" and row.accepted_at is None
            assert memberships == 0
    finally:
        db.close()

    # 2. Barrier race: suspend vs create_invitation
    _, org2_id, owner2_headers = register_org_owner("aud02_bar_sc_owner")
    target_email = unique_email("aud02_bar_sc_target")
    b2 = Barrier(2)

    def do_create() -> int:
        with TestClient(app) as local_client:
            b2.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org2_id}/invitations",
                json={"email": target_email, "role": "viewer"},
                headers=owner2_headers,
            ).status_code

    def do_suspend_2() -> int:
        with TestClient(app) as local_client:
            b2.wait(timeout=10)
            return local_client.post(
                f"/organizations/{org2_id}/suspend",
                headers=pa_headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_cr = pool.submit(do_create)
        f_sus2 = pool.submit(do_suspend_2)
        st_cr = f_cr.result(timeout=10)
        st_sus2 = f_sus2.result(timeout=10)

    assert st_sus2 == 200
    assert st_cr in {201, 409}
    db = SessionLocal()
    try:
        assert db.get(Organization, org2_id).status == "suspended"
        inv_count = (
            db.query(OrganizationInvitation)
            .filter(
                OrganizationInvitation.organization_id == org2_id,
                func.lower(OrganizationInvitation.email) == target_email,
            )
            .count()
        )
        assert inv_count == (1 if st_cr == 201 else 0)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# AUD-03 — Isolated temporary-schema migration round-trip test for f3c8d1e92a14
# ---------------------------------------------------------------------------


def test_aud03_f3c8d1e92a14_downgrade_and_reupgrade_never_resurrects_revoked_invitations(monkeypatch):
    with isolated_migration_schema(monkeypatch, "aud03_mig") as (
        schema_name,
        alembic_cfg,
        isolated_engine,
    ):
        # 1. Upgrade isolated schema to revision immediately before f3c8d1e92a14
        command.upgrade(alembic_cfg, "e7a9c4b21f08")

        now = datetime.now(timezone.utc)
        future_exp = now + timedelta(days=7)
        past_exp = now - timedelta(days=1)

        inv_pending_id = str(uuid.uuid4())
        inv_dup_old_id = str(uuid.uuid4())
        inv_accepted_id = str(uuid.uuid4())
        inv_expired_id = str(uuid.uuid4())
        inv_revoked_id = str(uuid.uuid4())

        # 2. Seed pre-f3c8d1e92a14 records (accepted, expired, pending, and legacy duplicate pending)
        with isolated_engine.begin() as conn:
            user_id = conn.execute(
                text(
                    "INSERT INTO users (email, hashed_password, full_name) "
                    "VALUES (:email, :pw, 'Owner') RETURNING id"
                ),
                {"email": f"mig_owner_{schema_name}@example.com", "pw": "$2b$12$" + "a" * 53},
            ).scalar_one()
            org_id = conn.execute(
                text(
                    "INSERT INTO organizations (name, created_by) "
                    "VALUES ('Mig Test Org', :uid) RETURNING id"
                ),
                {"uid": user_id},
            ).scalar_one()

            def insert_pre_t6_invite(inv_id: str, email: str, created_at, expires_at, accepted_at):
                conn.execute(
                    text(
                        "INSERT INTO organization_invitations "
                        "(id, organization_id, email, role, token_hash, invited_by, created_at, expires_at, accepted_at) "
                        "VALUES (:id, :org_id, :email, 'recruiter', :th, :by, :created_at, :expires_at, :accepted_at)"
                    ),
                    {
                        "id": inv_id,
                        "org_id": org_id,
                        "email": email,
                        "th": hashlib.sha256(inv_id.encode()).hexdigest(),
                        "by": user_id,
                        "created_at": created_at,
                        "expires_at": expires_at,
                        "accepted_at": accepted_at,
                    },
                )

            insert_pre_t6_invite(inv_accepted_id, "accepted@example.com", now - timedelta(hours=3), future_exp, now - timedelta(hours=2))
            insert_pre_t6_invite(inv_expired_id, "expired@example.com", now - timedelta(days=8), past_exp, None)
            insert_pre_t6_invite(inv_dup_old_id, "pending@example.com", now - timedelta(hours=2), future_exp, None)
            insert_pre_t6_invite(inv_pending_id, "pending@example.com", now - timedelta(hours=1), future_exp, None)

        # 3. Upgrade through f3c8d1e92a14 and verify initial lifecycle state reconstruction
        command.upgrade(alembic_cfg, "f3c8d1e92a14")
        isolated_engine.dispose()

        with isolated_engine.begin() as conn:
            statuses_after_up1 = dict(
                conn.execute(text("SELECT id, status FROM organization_invitations")).all()
            )
            assert statuses_after_up1 == {
                inv_accepted_id: "accepted",
                inv_expired_id: "expired",
                inv_pending_id: "pending",
                inv_dup_old_id: "revoked",
            }

            # Insert a standalone revoked invitation with future expires_at and accepted_at IS NULL
            conn.execute(
                text(
                    "INSERT INTO organization_invitations "
                    "(id, organization_id, email, role, status, token_hash, invited_by, created_at, expires_at, accepted_at, revoked_at) "
                    "VALUES (:id, :org_id, 'revoked_only@example.com', 'viewer', 'revoked', :th, :by, :now, :exp, NULL, :now)"
                ),
                {
                    "id": inv_revoked_id,
                    "org_id": org_id,
                    "th": hashlib.sha256(inv_revoked_id.encode()).hexdigest(),
                    "by": user_id,
                    "now": now,
                    "exp": future_exp,
                },
            )

        # 4. Downgrade through f3c8d1e92a14
        command.downgrade(alembic_cfg, "e7a9c4b21f08")
        isolated_engine.dispose()

        insp_down = inspect(isolated_engine)
        cols_down = {c["name"] for c in insp_down.get_columns("organization_invitations", schema=schema_name)}
        assert "status" not in cols_down
        assert "revoked_at" not in cols_down

        with isolated_engine.connect() as conn:
            remaining_ids_down = {
                row[0] for row in conn.execute(text("SELECT id FROM organization_invitations")).all()
            }
            # Revoked invitations must NOT remain as usable unaccepted rows under pre-ORG-T6 schema
            assert inv_revoked_id not in remaining_ids_down
            assert inv_dup_old_id not in remaining_ids_down
            # Accepted, pending, and expired invitations are preserved
            assert {inv_accepted_id, inv_pending_id, inv_expired_id} == remaining_ids_down

        # 5. Re-upgrade through f3c8d1e92a14 (and head)
        command.upgrade(alembic_cfg, "head")
        isolated_engine.dispose()

        insp_up = inspect(isolated_engine)
        cols_up = {c["name"] for c in insp_up.get_columns("organization_invitations", schema=schema_name)}
        assert {"status", "revoked_at"} <= cols_up
        checks_up = {
            ck["name"] for ck in insp_up.get_check_constraints("organization_invitations", schema=schema_name)
        }
        assert {"ck_org_invitation_status", "ck_org_invitation_state_consistency"} <= checks_up
        indexes_up = {
            idx["name"] for idx in insp_up.get_indexes("organization_invitations", schema=schema_name)
        }
        assert "uq_org_invitation_pending_email" in indexes_up

        with isolated_engine.connect() as conn:
            rows_after_reup = {
                row[0]: (row[1], row[2], row[3])
                for row in conn.execute(
                    text("SELECT id, status, accepted_at, revoked_at FROM organization_invitations")
                ).all()
            }
            # Revoked invitations were NOT resurrected
            assert inv_revoked_id not in rows_after_reup
            assert inv_dup_old_id not in rows_after_reup
            # Legitimate pending, accepted, and expired records remain intact with expected states
            assert rows_after_reup[inv_pending_id][0] == "pending"
            assert rows_after_reup[inv_pending_id][1] is None
            assert rows_after_reup[inv_pending_id][2] is None
            assert rows_after_reup[inv_accepted_id][0] == "accepted"
            assert rows_after_reup[inv_accepted_id][1] is not None
            assert rows_after_reup[inv_expired_id][0] == "expired"
