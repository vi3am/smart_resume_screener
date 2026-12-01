import assert from "node:assert/strict";
import test from "node:test";
import {
  buildPostRegisterNavigationState,
  consumeOneTimeLocationFlag,
  resolvePostAuthDestination,
  resolveSafeRedirectPath,
  shouldRedirectAuthenticatedAuthRoute,
  validateEmailOnly,
  validateLoginFields,
  validateNewPasswordFields,
  validateOtpCode,
  validatePasswordChangeFields,
  validatePasswordResetFields,
  validateRegistrationFields,
} from "./authValidation.js";

test("validateLoginFields requires both email and password", () => {
  const emptyResult = validateLoginFields({ email: "   ", password: "" });
  assert.equal(emptyResult.valid, false);
  assert.ok(emptyResult.fieldErrors.email);
  assert.ok(emptyResult.fieldErrors.password);

  const validResult = validateLoginFields({
    email: "recruiter@example.com",
    password: "password123",
  });
  assert.equal(validResult.valid, true);
  assert.deepEqual(validResult.fieldErrors, {});
});

test("validateRegistrationFields enforces backend password rules and password confirmation", () => {
  const shortPw = validateRegistrationFields({
    email: "recruiter@example.com",
    password: "short",
    confirmPassword: "short",
  });
  assert.equal(shortPw.valid, false);
  assert.ok(shortPw.fieldErrors.password);

  // 25 3-byte UTF-8 characters = 75 bytes (> 72 UTF-8 byte bcrypt limit)
  const overByteLimit = "€".repeat(25);
  const longBytes = validateRegistrationFields({
    email: "recruiter@example.com",
    password: overByteLimit,
    confirmPassword: overByteLimit,
  });
  assert.equal(longBytes.valid, false);
  assert.ok(longBytes.fieldErrors.password);
  assert.doesNotMatch(longBytes.fieldErrors.password, /UTF-8 bytes/i);

  const mismatch = validateRegistrationFields({
    email: "recruiter@example.com",
    password: "password123",
    confirmPassword: "password124",
  });
  assert.equal(mismatch.valid, false);
  assert.ok(mismatch.fieldErrors.confirmPassword);

  const valid = validateRegistrationFields({
    email: " recruiter@example.com ",
    password: "password123",
    confirmPassword: "password123",
  });
  assert.equal(valid.valid, true);
  assert.deepEqual(valid.fieldErrors, {});
});

test("resolveSafeRedirectPath rejects external, protocol-relative, and auth loop paths", () => {
  assert.equal(resolveSafeRedirectPath({ pathname: "//evil.example/steal" }), null);
  assert.equal(resolveSafeRedirectPath({ pathname: "https://evil.example" }), null);
  assert.equal(resolveSafeRedirectPath({ pathname: "javascript:alert(1)" }), null);
  assert.equal(resolveSafeRedirectPath({ pathname: "/login" }), null);
  assert.equal(resolveSafeRedirectPath({ pathname: "/register" }), null);
  assert.equal(
    resolveSafeRedirectPath({ pathname: "/invitations/accept", search: "" }),
    "/invitations/accept",
  );
  assert.equal(
    resolveSafeRedirectPath({ pathname: "/jobs", search: "?tab=active" }),
    "/jobs?tab=active",
  );
});

test("resolvePostAuthDestination preserves safe return path and never auto-selects organizations[0]", () => {
  const singleOrgProfile = {
    is_platform_admin: false,
    organizations: [{ id: 10, name: "Acme", role: "recruiter" }],
  };

  // No saved selection -> must go to explicit org selection, never /workspace
  assert.equal(
    resolvePostAuthDestination(singleOrgProfile, null, null),
    "/select-organization",
  );

  // Invalid saved selection -> must go to explicit org selection
  assert.equal(
    resolvePostAuthDestination(singleOrgProfile, null, "999"),
    "/select-organization",
  );

  // Valid saved selection -> /workspace
  assert.equal(
    resolvePostAuthDestination(singleOrgProfile, null, "10"),
    "/workspace",
  );

  // Zero-org user (including platform_admin flag) -> /onboarding
  assert.equal(
    resolvePostAuthDestination({ is_platform_admin: false, organizations: [] }, null, null),
    "/onboarding",
  );
  assert.equal(
    resolvePostAuthDestination({ is_platform_admin: true, organizations: [] }, null, null),
    "/onboarding",
  );

  // Invitation return destination takes precedence over default routing
  assert.equal(
    resolvePostAuthDestination(
      { is_platform_admin: false, organizations: [] },
      { pathname: "/invitations/accept" },
      null,
    ),
    "/invitations/accept",
  );
});

test("shouldRedirectAuthenticatedAuthRoute defers auto-redirect while form submission is in flight", () => {
  // Reproduces Step 6C.1 Defect #1: during register()/login() submission, isAuthenticated
  // flips true before navigate(..., { state: { registrationSuccess: true } }) runs.
  assert.equal(
    shouldRedirectAuthenticatedAuthRoute({ isAuthenticated: true, submitting: true }),
    false,
  );
  // Already-authenticated user visiting /register or /login directly must still redirect immediately.
  assert.equal(
    shouldRedirectAuthenticatedAuthRoute({ isAuthenticated: true, submitting: false }),
    true,
  );
  assert.equal(
    shouldRedirectAuthenticatedAuthRoute({ isAuthenticated: false, submitting: false }),
    false,
  );
});

test("buildPostRegisterNavigationState and consumeOneTimeLocationFlag preserve and clear registrationSuccess once", () => {
  const plainState = buildPostRegisterNavigationState({ pendingInvitationToken: null });
  assert.deepEqual(plainState, { registrationSuccess: true });

  const inviteState = buildPostRegisterNavigationState({ pendingInvitationToken: "tok_123" });
  assert.deepEqual(inviteState, {
    registrationSuccess: true,
    invitationToken: "tok_123",
  });

  // Consuming removes only the one-time flag so reload / revisit does not repeat banner
  const firstRead = consumeOneTimeLocationFlag(plainState, "registrationSuccess");
  assert.deepEqual(firstRead, { consumed: true, nextState: null });

  const secondRead = consumeOneTimeLocationFlag(firstRead.nextState, "registrationSuccess");
  assert.deepEqual(secondRead, { consumed: false, nextState: null });

  // Preserves unrelated state keys when stripping the one-time flag
  const inviteRead = consumeOneTimeLocationFlag(inviteState, "registrationSuccess");
  assert.deepEqual(inviteRead, {
    consumed: true,
    nextState: { invitationToken: "tok_123" },
  });
});

test("validateEmailOnly and validateOtpCode validate OTP inputs", () => {
  assert.equal(validateEmailOnly({ email: "invalid" }).valid, false);
  assert.equal(validateEmailOnly({ email: " recruiter@example.com " }).valid, true);

  assert.equal(validateOtpCode("12345").valid, false);
  assert.equal(validateOtpCode("abcdef").valid, false);
  assert.deepEqual(validateOtpCode(" 482910 "), {
    valid: true,
    cleanedCode: "482910",
    errorMessage: "",
  });
});

test("validatePasswordChangeFields and validatePasswordResetFields validate password rules and matching", () => {
  assert.equal(resolveSafeRedirectPath({ pathname: "/forgot-password" }), null);

  const samePw = validatePasswordChangeFields({
    currentPassword: "SamePassword123!",
    newPassword: "SamePassword123!",
    confirmPassword: "SamePassword123!",
  });
  assert.equal(samePw.valid, false);
  assert.match(samePw.fieldErrors.newPassword, /different/);

  const mismatchChange = validatePasswordChangeFields({
    currentPassword: "OldPassword123!",
    newPassword: "NewPassword123!",
    confirmPassword: "OtherPassword123!",
  });
  assert.equal(mismatchChange.valid, false);
  assert.equal(mismatchChange.fieldErrors.confirmPassword, "Passwords do not match.");

  const validChange = validatePasswordChangeFields({
    currentPassword: "OldPassword123!",
    newPassword: "NewPassword123!",
    confirmPassword: "NewPassword123!",
  });
  assert.equal(validChange.valid, true);

  const badReset = validatePasswordResetFields({
    code: "123",
    newPassword: "short",
    confirmPassword: "other",
  });
  assert.equal(badReset.valid, false);
  assert.ok(badReset.fieldErrors.code);
  assert.ok(badReset.fieldErrors.newPassword);
  assert.ok(badReset.fieldErrors.confirmPassword);

  const validReset = validatePasswordResetFields({
    code: " 123456 ",
    newPassword: "ResetPassword123!",
    confirmPassword: "ResetPassword123!",
  });
  assert.equal(validReset.valid, true);
  assert.equal(validReset.cleanedCode, "123456");

  const mismatchNewOnly = validateNewPasswordFields({
    newPassword: "ResetPassword123!",
    confirmPassword: "DifferentPassword123!",
  });
  assert.equal(mismatchNewOnly.valid, false);
  assert.equal(mismatchNewOnly.fieldErrors.confirmPassword, "Passwords do not match.");

  const validNewOnly = validateNewPasswordFields({
    newPassword: "ResetPassword123!",
    confirmPassword: "ResetPassword123!",
  });
  assert.equal(validNewOnly.valid, true);
});
