/**
 * Pure utilities for organization selection validation and UI preference storage.
 *
 * Rules:
 * - Only persist the selected organization ID (never tokens or full user payloads).
 * - Validate every candidate selection strictly against /auth/me memberships.
 * - NEVER fall back to memberships[0] when a selection is missing or invalid.
 */

export const ORG_PREFERENCE_STORAGE_KEY = "srs.selectedOrganizationId";

export function normalizeOrgId(value) {
  if (value === null || value === undefined || value === "") return null;
  const trimmed = String(value).trim();
  if (!/^\d+$/.test(trimmed) || Number(trimmed) <= 0) return null;
  return trimmed;
}

export function resolveSelectedOrganization(memberships, candidateId) {
  if (!Array.isArray(memberships) || memberships.length === 0) {
    return null;
  }

  const normalizedId = normalizeOrgId(candidateId);
  if (!normalizedId) {
    return null;
  }

  return (
    memberships.find((org) => normalizeOrgId(org?.id) === normalizedId) || null
  );
}

export function readSavedOrganizationId(storage = globalThis?.localStorage) {
  try {
    if (!storage || typeof storage.getItem !== "function") return null;
    return normalizeOrgId(storage.getItem(ORG_PREFERENCE_STORAGE_KEY));
  } catch {
    return null;
  }
}

export function writeSavedOrganizationId(organizationId, storage = globalThis?.localStorage) {
  const normalized = normalizeOrgId(organizationId);
  try {
    if (!storage) return;
    if (!normalized) {
      storage.removeItem?.(ORG_PREFERENCE_STORAGE_KEY);
      return;
    }
    storage.setItem?.(ORG_PREFERENCE_STORAGE_KEY, normalized);
  } catch {
    // Ignore storage quota / privacy mode errors.
  }
}

export function clearSavedOrganizationId(storage = globalThis?.localStorage) {
  try {
    storage?.removeItem?.(ORG_PREFERENCE_STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}
