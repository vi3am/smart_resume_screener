import assert from "node:assert/strict";
import test from "node:test";

import {
  clearSavedOrganizationId,
  ORG_PREFERENCE_STORAGE_KEY,
  readSavedOrganizationId,
  resolveSelectedOrganization,
  writeSavedOrganizationId,
} from "./organizationUtils.js";

function createMemoryStorage() {
  const map = new Map();
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
    _map: map,
  };
}

const memberships = [
  { id: 10, name: "Northstar Labs", role: "owner" },
  { id: 22, name: "Harbor Health", role: "recruiter" },
];

test("resolveSelectedOrganization never auto-selects the first organization", () => {
  assert.equal(resolveSelectedOrganization(memberships, null), null);
  assert.equal(resolveSelectedOrganization(memberships, ""), null);
  assert.equal(resolveSelectedOrganization(memberships, "999"), null);
  assert.equal(resolveSelectedOrganization([], "10"), null);
});

test("resolveSelectedOrganization matches only verified memberships from /auth/me", () => {
  assert.deepEqual(resolveSelectedOrganization(memberships, "22"), memberships[1]);
  assert.deepEqual(resolveSelectedOrganization(memberships, 10), memberships[0]);
});

test("organization preference storage persists only valid positive integer IDs", () => {
  const storage = createMemoryStorage();

  assert.equal(readSavedOrganizationId(storage), null);

  writeSavedOrganizationId(22, storage);
  assert.equal(storage._map.get(ORG_PREFERENCE_STORAGE_KEY), "22");
  assert.equal(readSavedOrganizationId(storage), "22");

  writeSavedOrganizationId("invalid", storage);
  assert.equal(readSavedOrganizationId(storage), null);

  writeSavedOrganizationId("10", storage);
  clearSavedOrganizationId(storage);
  assert.equal(readSavedOrganizationId(storage), null);
});
