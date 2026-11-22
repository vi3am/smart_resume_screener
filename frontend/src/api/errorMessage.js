import { isOrganizationSuspendedError } from "./orgContextStore.js";

function cleanValidationMessage(message) {
  if (typeof message !== "string") return "";
  return message.replace(/^Value error,\s*/i, "").trim();
}

function formatValidationField(loc) {
  if (!Array.isArray(loc) || loc.length === 0) return "";
  const filtered = loc.filter(
    (segment) => segment !== "body" && segment !== "query" && segment !== "path",
  );
  if (filtered.length === 0) return "";
  return filtered.map((segment) => String(segment)).join(".");
}

function formatFieldLabel(fieldName) {
  return fieldName
    .split(".")
    .map((part) => part.replace(/_/g, " "))
    .join(" / ");
}

/**
 * Extracts normalized error information from Axios / FastAPI responses,
 * including HTTP 422 Pydantic validation arrays.
 */
export function extractApiError(error, fallback = "Something went wrong. Please try again.") {
  const status = error?.response?.status ?? null;
  const data = error?.response?.data;
  const detail = data?.detail;
  const fieldErrors = {};

  if (typeof detail === "string" && detail.trim()) {
    return {
      status,
      message: detail.trim(),
      fieldErrors,
      isValidationError: status === 422,
      isNetworkError: false,
      isSuspendedOrganizationError: isOrganizationSuspendedError(error),
    };
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const messages = [];

    for (const item of detail) {
      if (typeof item === "string" && item.trim()) {
        messages.push(item.trim());
        continue;
      }
      if (!item || typeof item !== "object") continue;

      const rawMsg = cleanValidationMessage(item.msg);
      if (!rawMsg) continue;

      const field = formatValidationField(item.loc);
      if (field) {
        if (!fieldErrors[field]) fieldErrors[field] = rawMsg;
        messages.push(`${formatFieldLabel(field)}: ${rawMsg}`);
      } else {
        messages.push(rawMsg);
      }
    }

    if (messages.length > 0) {
      return {
        status,
        message: messages.join("; "),
        fieldErrors,
        isValidationError: status === 422,
        isNetworkError: false,
        isSuspendedOrganizationError: false,
      };
    }
  }

  const isNetworkError = Boolean(error && !error.response);
  const message = isNetworkError
    ? "Unable to reach the server. Check your connection and try again."
    : (typeof error?.message === "string" && error.message.trim()) || fallback;

  return {
    status,
    message,
    fieldErrors,
    isValidationError: status === 422,
    isNetworkError,
    isSuspendedOrganizationError: isOrganizationSuspendedError(error),
  };
}

export function getErrorMessage(error, fallback = "Something went wrong. Please try again.") {
  return extractApiError(error, fallback).message;
}
