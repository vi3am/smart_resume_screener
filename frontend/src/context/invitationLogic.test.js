import assert from "node:assert/strict";
import test from "node:test";
import {
  classifyInvitationError,
  resolvePostInvitationDestination,
  validateInvitationToken,
} from "./invitationLogic.js";

test("validateInvitationToken rejects missing, short, long, and whitespace tokens without echoing token", () => {
  const missing = validateInvitationToken("");
  assert.equal(missing.valid, false);

  const shortToken = "abc123_secret_short";
  const shortRes = validateInvitationToken(shortToken);
  assert.equal(shortRes.valid, false);
  assert.equal(shortRes.error.includes(shortToken), false);

  const longToken = "x".repeat(129);
  const longRes = validateInvitationToken(longToken);
  assert.equal(longRes.valid, false);
  assert.equal(longRes.error.includes(longToken), false);

  const spacedToken = `${"a".repeat(20)} ${"b".repeat(20)}`;
  assert.equal(validateInvitationToken(spacedToken).valid, false);

  const goodToken = "a".repeat(48);
  const goodRes = validateInvitationToken(`  ${goodToken}  `);
  assert.equal(goodRes.valid, true);
  assert.equal(goodRes.token, goodToken);
});

test("classifyInvitationError distinguishes invalid/expired, mismatch, suspended, already-member, and already-accepted", () => {
  const invalid = classifyInvitationError({
    response: { status: 400, data: { detail: "Invitation is invalid, expired, revoked, or already used" } },
  });
  assert.equal(invalid.code, "INVALID_OR_UNAVAILABLE");

  const mismatch = classifyInvitationError({
    response: { status: 403, data: { detail: "Sign in with the email address that received this invitation" } },
  });
  assert.equal(mismatch.code, "EMAIL_MISMATCH");

  const unverified = classifyInvitationError({
    response: { status: 403, data: { detail: "Verify your email address before accepting an organization invitation" } },
  });
  assert.equal(unverified.code, "EMAIL_UNVERIFIED");

  const suspended = classifyInvitationError({
    response: { status: 409, data: { detail: "Organization is suspended" } },
  });
  assert.equal(suspended.code, "ORGANIZATION_SUSPENDED");

  const member = classifyInvitationError({
    response: { status: 409, data: { detail: "You are already a member of this organization" } },
  });
  assert.equal(member.code, "ALREADY_MEMBER");

  const accepted = classifyInvitationError({
    response: { status: 409, data: { detail: "This invitation has already been accepted" } },
  });
  assert.equal(accepted.code, "ALREADY_ACCEPTED");
});

test("resolvePostInvitationDestination routes to explicit org selection when membership is verified", () => {
  assert.equal(
    resolvePostInvitationDestination([{ id: 7, name: "Acme", role: "recruiter" }]),
    "/select-organization",
  );
  assert.equal(resolvePostInvitationDestination([]), "/onboarding");
});
