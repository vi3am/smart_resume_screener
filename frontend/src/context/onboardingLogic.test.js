import assert from "node:assert/strict";
import test from "node:test";
import {
  classifyOrganizationRequestError,
  formatOrganizationRequestStatus,
  hasPendingOrganizationRequest,
  shouldPromptMembershipRefresh,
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
