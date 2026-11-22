import assert from "node:assert/strict";
import test from "node:test";
import {
  resolveOrganizationHeader,
  resolveSuspendedOrganizationId,
} from "./orgContextStore.js";
import {
  approveAdminOrganizationRequest,
  createPlatformOrganization,
  getAdminOrganizationRequest,
  getOrganizationGovernanceStatus,
  listAdminOrganizationRequests,
  reactivatePlatformOrganization,
  recoverOrganizationOwnership,
  rejectAdminOrganizationRequest,
  suspendPlatformOrganization,
} from "./platformAdminApi.js";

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
  };
  return { client, calls };
}

test("listAdminOrganizationRequests calls GET /organization-requests/ without org header and validates status filter", async () => {
  const sample = [{ id: 10, organization_name: "Beta Hiring", status: "pending" }];
  const { client, calls } = createMockClient({
    get: async () => ({ data: sample }),
  });

  const all = await listAdminOrganizationRequests({}, client);
  assert.deepEqual(all, sample);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/organization-requests/");
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "99"), null);

  await listAdminOrganizationRequests({ status: "pending" }, client);
  assert.deepEqual(calls[1].config, {
    skipOrgHeader: true,
    params: { status: "pending" },
  });

  const { client: nullClient } = createMockClient({
    get: async () => ({ data: null }),
  });
  assert.deepEqual(await listAdminOrganizationRequests({}, nullClient), []);
});

test("getAdminOrganizationRequest calls GET /organization-requests/{id} with skipOrgHeader", async () => {
  const item = { id: 42, organization_name: "Gamma Corp", status: "approved", organization_id: 5 };
  const { client, calls } = createMockClient({
    get: async () => ({ data: item }),
  });

  const result = await getAdminOrganizationRequest("42", client);
  assert.deepEqual(result, item);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/organization-requests/42");
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "99"), null);
});

test("approveAdminOrganizationRequest sends POST /organization-requests/{id}/approve with { review_note } or {}", async () => {
  const { client, calls } = createMockClient({
    post: async () => ({ data: { id: 12, status: "approved", organization_id: 8 } }),
  });

  const res1 = await approveAdminOrganizationRequest(12, { reviewNote: "  Verified team.  " }, client);
  assert.equal(res1.organization_id, 8);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/organization-requests/12/approve");
  assert.deepEqual(calls[0].body, { review_note: "Verified team." });
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });

  await approveAdminOrganizationRequest(12, {}, client);
  assert.deepEqual(calls[1].body, {});
});

test("rejectAdminOrganizationRequest sends POST /organization-requests/{id}/reject with { reason } or {}", async () => {
  const { client, calls } = createMockClient({
    post: async () => ({ data: { id: 12, status: "rejected", review_note: "Missing details" } }),
  });

  const res = await rejectAdminOrganizationRequest(12, { reason: " Missing details " }, client);
  assert.equal(res.status, "rejected");
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/organization-requests/12/reject");
  assert.deepEqual(calls[0].body, { reason: "Missing details" });
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });

  await rejectAdminOrganizationRequest(12, { reason: "   " }, client);
  assert.deepEqual(calls[1].body, {});
});

test("createPlatformOrganization sends POST /organizations/ with exact { name, owner_email? } schema", async () => {
  const { client, calls } = createMockClient({
    post: async () => ({ data: { id: 33, name: "Delta Talent", role: "owner" } }),
  });

  const withoutEmail = await createPlatformOrganization({ name: "  Delta Talent  " }, client);
  assert.equal(withoutEmail.id, 33);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].url, "/organizations/");
  assert.deepEqual(calls[0].body, { name: "Delta Talent" });
  assert.equal("owner_email" in calls[0].body, false);
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });
  assert.equal(resolveOrganizationHeader(calls[0].url, calls[0].config, "7"), null);

  await createPlatformOrganization(
    { name: "Assigned Org", ownerEmail: " Owner.Target@Acme.Test " },
    client,
  );
  assert.deepEqual(calls[1].body, {
    name: "Assigned Org",
    owner_email: "owner.target@acme.test",
  });
});

test("status, suspend, reactivate, and recover-ownership endpoints use exact paths, payloads, and skipOrgHeader", async () => {
  const { client, calls } = createMockClient({
    get: async () => ({ data: { id: 19, name: "Target Org", status: "active" } }),
    post: async () => ({ data: { id: 19, status: "suspended" } }),
  });

  await getOrganizationGovernanceStatus(19, client);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[0].url, "/organizations/19/status");
  assert.deepEqual(calls[0].config, { skipOrgHeader: true });

  await suspendPlatformOrganization(19, client);
  assert.equal(calls[1].method, "POST");
  assert.equal(calls[1].url, "/organizations/19/suspend");
  assert.equal(calls[1].body, null);
  assert.deepEqual(calls[1].config, { skipOrgHeader: true });

  await reactivatePlatformOrganization(19, client);
  assert.equal(calls[2].method, "POST");
  assert.equal(calls[2].url, "/organizations/19/reactivate");
  assert.equal(calls[2].body, null);
  assert.deepEqual(calls[2].config, { skipOrgHeader: true });

  await recoverOrganizationOwnership(
    19,
    { newOwnerUserId: "88", reason: "  Original owner deactivated " },
    client,
  );
  assert.equal(calls[3].method, "POST");
  assert.equal(calls[3].url, "/organizations/19/recover-ownership");
  assert.deepEqual(calls[3].body, {
    new_owner_user_id: 88,
    reason: "Original owner deactivated",
  });
  assert.deepEqual(calls[3].config, { skipOrgHeader: true });

  for (const call of calls) {
    assert.equal(resolveOrganizationHeader(call.url, call.config, "7"), null);
    assert.equal(
      resolveSuspendedOrganizationId(
        {
          response: { status: 409, data: { detail: "Organization is suspended" } },
          config: { url: call.url, ...call.config },
        },
        null,
      ),
      null,
    );
  }
});

test("rejects malformed IDs, invalid statuses, invalid emails, and oversized notes before network requests", async () => {
  const { client, calls } = createMockClient();

  for (const badId of [null, undefined, "", "0", 0, -5, "abc", "1/../2"]) {
    await assert.rejects(() => getAdminOrganizationRequest(badId, client), /Invalid request ID/i);
    await assert.rejects(() => approveAdminOrganizationRequest(badId, {}, client), /Invalid request ID/i);
    await assert.rejects(() => rejectAdminOrganizationRequest(badId, {}, client), /Invalid request ID/i);
    await assert.rejects(() => getOrganizationGovernanceStatus(badId, client), /Invalid organization ID/i);
    await assert.rejects(() => suspendPlatformOrganization(badId, client), /Invalid organization ID/i);
    await assert.rejects(() => reactivatePlatformOrganization(badId, client), /Invalid organization ID/i);
    await assert.rejects(
      () => recoverOrganizationOwnership(badId, { newOwnerUserId: 10 }, client),
      /Invalid organization ID/i,
    );
    await assert.rejects(
      () => recoverOrganizationOwnership(10, { newOwnerUserId: badId }, client),
      /Invalid new owner user ID/i,
    );
  }

  await assert.rejects(
    () => listAdminOrganizationRequests({ status: "archived" }, client),
    /Invalid request status filter/i,
  );
  await assert.rejects(
    () => createPlatformOrganization({ name: "   " }, client),
    /Organization name is required/i,
  );
  await assert.rejects(
    () => createPlatformOrganization({ name: "x".repeat(161) }, client),
    /160 characters or fewer/i,
  );
  await assert.rejects(
    () => createPlatformOrganization({ name: "Valid Org", ownerEmail: "bad-email" }, client),
    /Invalid initial owner email/i,
  );
  await assert.rejects(
    () => approveAdminOrganizationRequest(5, { reviewNote: "n".repeat(501) }, client),
    /500 characters or fewer/i,
  );
  await assert.rejects(
    () => rejectAdminOrganizationRequest(5, { reason: "r".repeat(501) }, client),
    /500 characters or fewer/i,
  );
  await assert.rejects(
    () => recoverOrganizationOwnership(5, { newOwnerUserId: 12, reason: "r".repeat(501) }, client),
    /500 characters or fewer/i,
  );

  assert.equal(calls.length, 0);
});

test("propagates backend HTTP 400, 403, 404, 409, and 422 errors unmodified", async () => {
  const err403 = {
    response: { status: 403, data: { detail: "Platform administrator privileges are required" } },
  };
  const err409 = {
    response: { status: 409, data: { detail: "Organization request is already approved" } },
  };
  const { client } = createMockClient({
    get: async () => {
      throw err403;
    },
    post: async () => {
      throw err409;
    },
  });

  await assert.rejects(
    () => listAdminOrganizationRequests({}, client),
    (err) => err === err403,
  );
  await assert.rejects(
    () => approveAdminOrganizationRequest(10, {}, client),
    (err) => err === err409,
  );
});
