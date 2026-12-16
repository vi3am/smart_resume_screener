import assert from "node:assert/strict";
import test from "node:test";
import { resolveOrganizationHeader } from "./orgContextStore.js";
import {
  createOrganization,
  createOrganizationInvitation,
  deleteOrganization,
  getOrganizationQuota,
  leaveOrganization,
  listOrganizationInvitations,
  listOrganizationMembers,
  removeOrganizationMember,
  revokeOrganizationInvitation,
  transferOrganizationOwnership,
  updateOrganization,
  updateOrganizationMemberRole,
} from "./organizationsApi.js";

function createMockClient(handlers = {}) {
  const calls = [];
  const client = {
    async get(url, config) {
      calls.push({ method: "GET", url, config });
      return handlers.get ? handlers.get(url, config) : { data: [] };
    },
    async post(url, body, config) {
      calls.push({ method: "POST", url, body, config });
      return handlers.post ? handlers.post(url, body, config) : { data: {} };
    },
    async patch(url, body, config) {
      calls.push({ method: "PATCH", url, body, config });
      return handlers.patch ? handlers.patch(url, body, config) : { data: {} };
    },
    async delete(url, config) {
      calls.push({ method: "DELETE", url, config });
      return handlers.delete ? handlers.delete(url, config) : { data: {} };
    },
  };
  return { client, calls };
}

test("listOrganizationMembers calls GET /organizations/{id}/members and falls back to []", async () => {
  const sampleMembers = [
    {
      id: 1,
      user_id: 10,
      email: "owner@example.com",
      full_name: "Alice Owner",
      role: "owner",
      is_self: true,
      created_at: "2026-11-01T10:00:00Z",
    },
  ];
  const { client, calls } = createMockClient({
    get: async () => ({ data: sampleMembers }),
  });

  const result = await listOrganizationMembers(7, client);
  assert.deepEqual(result, sampleMembers);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/organizations/7/members");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), "7");

  const { client: nullClient } = createMockClient({
    get: async () => ({ data: null }),
  });
  assert.deepEqual(await listOrganizationMembers("7", nullClient), []);
});

test("listOrganizationInvitations calls GET /organizations/{id}/invitations", async () => {
  const pending = [
    {
      id: "inv-123",
      email: "new.recruiter@example.com",
      role: "recruiter",
      created_at: "2026-11-20T09:00:00Z",
      expires_at: "2026-11-27T09:00:00Z",
    },
  ];
  const { client, calls } = createMockClient({
    get: async () => ({ data: pending }),
  });

  const result = await listOrganizationInvitations("12", client);
  assert.deepEqual(result, pending);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/organizations/12/invitations");
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "12"), "12");
});

test("createOrganizationInvitation sends POST /organizations/{id}/invitations with normalized email and allowed role", async () => {
  const response = {
    id: "inv-99",
    email: "candidate.lead@example.com",
    role: "admin",
    token: "secret-one-time-token-value-123456",
    expires_at: "2026-11-28T00:00:00Z",
  };
  const { client, calls } = createMockClient({
    post: async () => ({ data: response }),
  });

  const created = await createOrganizationInvitation(
    5,
    { email: "  Candidate.Lead@Example.COM ", role: "admin" },
    client,
  );
  assert.deepEqual(created, response);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/organizations/5/invitations");
  assert.deepEqual(calls[0].body, {
    email: "candidate.lead@example.com",
    role: "admin",
  });
});

test("revokeOrganizationInvitation sends DELETE /organizations/{id}/invitations/{invitationId}", async () => {
  const { client, calls } = createMockClient({
    delete: async () => ({ data: { id: "uuid/special", status: "revoked", revoked: true } }),
  });

  const result = await revokeOrganizationInvitation(9, "uuid/special", client);
  assert.equal(result.revoked, true);
  assert.equal(calls[0].method, "DELETE");
  assert.equal(calls[0].url, "/organizations/9/invitations/uuid%2Fspecial");
});

test("updateOrganizationMemberRole sends PATCH with query param ?role=... and null body", async () => {
  const updatedMember = {
    id: 44,
    user_id: 22,
    email: "member@example.com",
    full_name: "Member",
    role: "recruiter",
    is_self: false,
    created_at: "2026-11-05T08:00:00Z",
  };
  const { client, calls } = createMockClient({
    patch: async () => ({ data: updatedMember }),
  });

  const result = await updateOrganizationMemberRole(3, 44, "recruiter", client);
  assert.deepEqual(result, updatedMember);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "PATCH");
  assert.equal(calls[0].url, "/organizations/3/members/44");
  assert.equal(calls[0].body, null);
  assert.deepEqual(calls[0].config, { params: { role: "recruiter" } });
});

test("removeOrganizationMember calls DELETE /organizations/{id}/members/{membershipId}", async () => {
  const { client, calls } = createMockClient({
    delete: async () => ({ data: { deleted: true } }),
  });

  const result = await removeOrganizationMember("8", "51", client);
  assert.deepEqual(result, { deleted: true });
  assert.equal(calls[0].method, "DELETE");
  assert.equal(calls[0].url, "/organizations/8/members/51");
});

test("transferOrganizationOwnership sends POST /organizations/{id}/transfer-ownership with { new_owner_user_id }", async () => {
  const payload = {
    organization_id: 8,
    previous_owner_user_id: 1,
    previous_owner_role: "admin",
    new_owner_user_id: 25,
    new_owner_role: "owner",
  };
  const { client, calls } = createMockClient({
    post: async () => ({ data: payload }),
  });

  const result = await transferOrganizationOwnership(8, "25", client);
  assert.deepEqual(result, payload);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/organizations/8/transfer-ownership");
  assert.deepEqual(calls[0].body, { new_owner_user_id: 25 });
});

test("leaveOrganization calls DELETE /organizations/{id}/leave", async () => {
  const { client, calls } = createMockClient({
    delete: async () => ({ data: { organization_id: 8, left: true } }),
  });

  const result = await leaveOrganization(8, client);
  assert.deepEqual(result, { organization_id: 8, left: true });
  assert.equal(calls[0].method, "DELETE");
  assert.equal(calls[0].url, "/organizations/8/leave");
});

test("rejects invalid IDs, roles, emails, and invitation IDs before issuing network requests", async () => {
  const { client, calls } = createMockClient();

  for (const badId of [null, undefined, "", "0", 0, -2, "abc", "1/../2"]) {
    await assert.rejects(() => listOrganizationMembers(badId, client), /Invalid organization ID/i);
    await assert.rejects(() => listOrganizationInvitations(badId, client), /Invalid organization ID/i);
    await assert.rejects(() => leaveOrganization(badId, client), /Invalid organization ID/i);
    await assert.rejects(
      () => createOrganizationInvitation(badId, { email: "a@b.com", role: "recruiter" }, client),
      /Invalid organization ID/i,
    );
    await assert.rejects(() => updateOrganizationMemberRole(7, badId, "viewer", client), /Invalid membership ID/i);
    await assert.rejects(() => removeOrganizationMember(7, badId, client), /Invalid membership ID/i);
    await assert.rejects(() => transferOrganizationOwnership(7, badId, client), /Invalid user ID/i);
  }

  for (const badRole of ["owner", "platform_admin", "", null, "guest"]) {
    await assert.rejects(
      () => createOrganizationInvitation(7, { email: "a@b.com", role: badRole }, client),
      /Invalid organization role/i,
    );
    await assert.rejects(
      () => updateOrganizationMemberRole(7, 15, badRole, client),
      /Invalid organization role/i,
    );
  }

  for (const badEmail of ["", "   ", "not-an-email", null]) {
    await assert.rejects(
      () => createOrganizationInvitation(7, { email: badEmail, role: "recruiter" }, client),
      /Invalid email address/i,
    );
  }

  for (const badInviteId of ["", "   ", null, undefined]) {
    await assert.rejects(
      () => revokeOrganizationInvitation(7, badInviteId, client),
      /Invalid invitation ID/i,
    );
  }

  assert.equal(calls.length, 0);
});

test("propagates backend HTTP errors without swallowing response details", async () => {
  const conflictError = {
    response: {
      status: 409,
      data: { detail: "Transfer organization ownership before leaving the organization" },
    },
  };
  const forbiddenError = {
    response: {
      status: 403,
      data: { detail: "Only an owner can invite organization admins" },
    },
  };
  const { client } = createMockClient({
    delete: async () => {
      throw conflictError;
    },
    post: async () => {
      throw forbiddenError;
    },
  });

  await assert.rejects(
    () => leaveOrganization(7, client),
    (err) => err === conflictError,
  );
  await assert.rejects(
    () => createOrganizationInvitation(7, { email: "a@b.com", role: "admin" }, client),
    (err) => err === forbiddenError,
  );
});

test("updateOrganization sends PATCH /organizations/{id} with trimmed name and deleteOrganization sends DELETE with confirm_name", async () => {
  const { client, calls } = createMockClient({
    patch: async () => ({
      data: { id: 7, name: "Renamed Acme", role: "owner", created_at: "2026-11-01T10:00:00Z" },
    }),
    delete: async () => ({
      data: { id: 7, name: "Renamed Acme", deleted: true },
    }),
  });

  const updated = await updateOrganization(7, { name: "  Renamed Acme  " }, client);
  assert.equal(updated.name, "Renamed Acme");
  assert.equal(calls[0].method, "PATCH");
  assert.equal(calls[0].url, "/organizations/7");
  assert.deepEqual(calls[0].body, { name: "Renamed Acme" });

  const deleted = await deleteOrganization(7, { confirmName: "  Renamed Acme  " }, client);
  assert.equal(deleted.deleted, true);
  assert.equal(calls[1].method, "DELETE");
  assert.equal(calls[1].url, "/organizations/7");
  assert.deepEqual(calls[1].config, { data: { confirm_name: "Renamed Acme" } });

  for (const badName of ["", "   ", "A".repeat(161), null]) {
    await assert.rejects(
      () => updateOrganization(7, { name: badName }, client),
      /Invalid organization name/i,
    );
    await assert.rejects(
      () => deleteOrganization(7, { confirmName: badName }, client),
      /Invalid confirmation name/i,
    );
  }
});

test("getOrganizationQuota and createOrganization use global requests without X-Organization-ID", async () => {
  const quotaPayload = {
    owned_count: 0,
    max_owned: 1,
    remaining: 1,
    is_exempt: false,
    can_create: true,
  };
  const createdOrg = {
    id: 21,
    name: "Acme Hiring",
    role: "owner",
    status: "active",
    created_at: "2026-12-16T10:00:00Z",
  };
  const { client, calls } = createMockClient({
    get: async () => ({ data: quotaPayload }),
    post: async () => ({ data: createdOrg }),
  });

  const quota = await getOrganizationQuota(client);
  assert.deepEqual(quota, quotaPayload);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/organizations/quota");
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), null);

  const created = await createOrganization({ name: "  Acme Hiring  " }, client);
  assert.deepEqual(created, createdOrg);
  assert.equal(calls[1].method, "POST");
  assert.equal(calls[1].url, "/organizations/");
  assert.deepEqual(calls[1].body, { name: "Acme Hiring" });
  assert.deepEqual(calls[1].config, { skipOrgHeader: true });
  assert.equal(resolveOrganizationHeader(calls[1].url, calls[1].config, "7"), null);

  for (const badName of ["", "   ", "A".repeat(161), null]) {
    await assert.rejects(
      () => createOrganization({ name: badName }, client),
      /Invalid organization name/i,
    );
  }
});
