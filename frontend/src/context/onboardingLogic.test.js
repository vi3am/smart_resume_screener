import assert from "node:assert/strict";
import test from "node:test";
import {
  classifyCreateOrganizationError,
  classifyOrganizationRequestError,
  deriveOrganizationQuotaSummary,
  formatOrganizationRequestStatus,
  hasPendingOrganizationRequest,
  shouldPromptMembershipRefresh,
  validateCreateOrganizationFields,
  validateOrganizationRequestFields,
} from "./onboardingLogic.js";

test("validateOrganizationRequestFields enforces name and justification bounds", () => {
  const blank = validateOrganizationRequestFields({
    organizationName: "   ",
    justification: "",
  });
  assert.equal(blank.valid, false);
  assert.ok(blank.fieldErrors.organization_name);

  const tooLongName = validateOrganizationRequestFields({
    organizationName: "A".repeat(161),
    justification: "",
  });
  assert.equal(tooLongName.valid, false);
  assert.ok(tooLongName.fieldErrors.organization_name);

  const tooLongJustification = validateOrganizationRequestFields({
    organizationName: "Acme Hiring",
    justification: "x".repeat(1001),
  });
  assert.equal(tooLongJustification.valid, false);
  assert.ok(tooLongJustification.fieldErrors.justification);

  const valid = validateOrganizationRequestFields({
    organizationName: "  Acme Hiring  ",
    justification: "  Recruiting team workspace  ",
  });
  assert.equal(valid.valid, true);
  assert.equal(valid.payload.organization_name, "Acme Hiring");
  assert.equal(valid.payload.justification, "Recruiting team workspace");
});

test("hasPendingOrganizationRequest detects existing pending request accurately", () => {
  assert.equal(hasPendingOrganizationRequest([]), false);
  assert.equal(
    hasPendingOrganizationRequest([{ id: 1, status: "rejected" }, { id: 2, status: "cancelled" }]),
    false,
  );
  assert.equal(
    hasPendingOrganizationRequest([{ id: 1, status: "approved" }, { id: 2, status: "pending" }]),
    true,
  );
});

test("classifyOrganizationRequestError handles duplicate pending HTTP 409 cleanly", () => {
  const result = classifyOrganizationRequestError({
    response: {
      status: 409,
      data: { detail: "You already have a pending organization request" },
    },
  });
  assert.equal(result.isDuplicatePending, true);
  assert.doesNotMatch(result.message, /HTTP 409/i);
  assert.match(result.message, /pending/i);
});

test("formatOrganizationRequestStatus maps all backend-supported statuses", () => {
  assert.deepEqual(formatOrganizationRequestStatus("pending"), { label: "Pending review", variant: "warning" });
  assert.deepEqual(formatOrganizationRequestStatus("approved"), { label: "Approved", variant: "success" });
  assert.deepEqual(formatOrganizationRequestStatus("rejected"), { label: "Rejected", variant: "danger" });
  assert.deepEqual(formatOrganizationRequestStatus("cancelled"), { label: "Cancelled", variant: "neutral" });
});

test("shouldPromptMembershipRefresh flags approved request not yet in /auth/me memberships", () => {
  const requests = [{ id: 5, status: "approved", organization_id: 42 }];
  assert.equal(shouldPromptMembershipRefresh(requests, []), true);
  assert.equal(
    shouldPromptMembershipRefresh(requests, [{ id: 42, name: "Acme", role: "owner" }]),
    false,
  );
});

test("validateCreateOrganizationFields enforces non-blank and max-length bounds", () => {
  const blank = validateCreateOrganizationFields({ name: "   " });
  assert.equal(blank.valid, false);
  assert.ok(blank.fieldErrors.name);

  const tooLong = validateCreateOrganizationFields({ name: "A".repeat(161) });
  assert.equal(tooLong.valid, false);
  assert.ok(tooLong.fieldErrors.name);

  const valid = validateCreateOrganizationFields({ name: "  Acme Hiring  " });
  assert.equal(valid.valid, true);
  assert.deepEqual(valid.payload, { name: "Acme Hiring" });
});

test("classifyCreateOrganizationError detects HTTP 403 ownership limit errors", () => {
  const limitErr = classifyCreateOrganizationError({
    response: {
      status: 403,
      data: {
        detail: "Organization ownership limit reached (1 organization maximum per user).",
      },
    },
  });
  assert.equal(limitErr.isLimitReached, true);
  assert.match(limitErr.message, /limit/i);

  const otherErr = classifyCreateOrganizationError({
    response: { status: 400, data: { detail: "Bad request" } },
  });
  assert.equal(otherErr.isLimitReached, false);
});

test("deriveOrganizationQuotaSummary uses live server quota and falls back cleanly", () => {
  assert.deepEqual(
    deriveOrganizationQuotaSummary(
      { owned_count: 1, max_owned: 1, remaining: 0, is_exempt: false, can_create: false },
      [],
      false,
    ),
    {
      ownedCount: 1,
      maxOwned: 1,
      remaining: 0,
      isExempt: false,
      canCreate: false,
      loaded: true,
    },
  );

  // Fallback counts only owned memberships, not admin/recruiter/viewer memberships.
  const fallback = deriveOrganizationQuotaSummary(
    null,
    [
      { id: 1, role: "recruiter" },
      { id: 2, role: "admin" },
    ],
    false,
  );
  assert.equal(fallback.ownedCount, 0);
  assert.equal(fallback.maxOwned, 1);
  assert.equal(fallback.canCreate, true);
  assert.equal(fallback.loaded, false);

  const adminFallback = deriveOrganizationQuotaSummary(null, [{ id: 1, role: "owner" }], true);
  assert.equal(adminFallback.isExempt, true);
  assert.equal(adminFallback.remaining, null);
  assert.equal(adminFallback.canCreate, true);
});
