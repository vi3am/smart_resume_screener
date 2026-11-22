import assert from "node:assert/strict";
import test from "node:test";

import { extractApiError, getErrorMessage } from "./errorMessage.js";

test("extractApiError returns FastAPI string detail messages directly", () => {
  const error = {
    response: {
      status: 401,
      data: { detail: "Invalid credentials" },
    },
  };

  const parsed = extractApiError(error);
  assert.equal(parsed.status, 401);
  assert.equal(parsed.message, "Invalid credentials");
  assert.equal(parsed.isValidationError, false);
  assert.equal(parsed.isSuspendedOrganizationError, false);
  assert.equal(getErrorMessage(error), "Invalid credentials");
});

test("extractApiError parses FastAPI 422 Pydantic validation arrays and field errors", () => {
  const error = {
    response: {
      status: 422,
      data: {
        detail: [
          {
            loc: ["body", "email"],
            msg: "value is not a valid email address",
          },
          {
            loc: ["body", "password"],
            msg: "Value error, Password must be at least 8 characters",
          },
        ],
      },
    },
  };

  const parsed = extractApiError(error);
  assert.equal(parsed.status, 422);
  assert.equal(parsed.isValidationError, true);
  assert.deepEqual(parsed.fieldErrors, {
    email: "value is not a valid email address",
    password: "Password must be at least 8 characters",
  });
  assert.equal(
    parsed.message,
    "email: value is not a valid email address; password: Password must be at least 8 characters",
  );
});

test("extractApiError flags HTTP 409 suspended organization responses", () => {
  const error = {
    response: {
      status: 409,
      data: { detail: "Organization is suspended" },
    },
  };

  const parsed = extractApiError(error);
  assert.equal(parsed.status, 409);
  assert.equal(parsed.isSuspendedOrganizationError, true);
  assert.equal(parsed.message, "Organization is suspended");
});

test("extractApiError handles network errors without response objects", () => {
  const error = new Error("Network Error");
  const parsed = extractApiError(error);
  assert.equal(parsed.status, null);
  assert.equal(parsed.isNetworkError, true);
  assert.match(parsed.message, /Unable to reach the server/i);
});
