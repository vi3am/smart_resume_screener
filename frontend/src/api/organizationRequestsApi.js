import apiClient from "./client.js";

/**
 * Organization access request API client (global authenticated endpoints).
 * Uses the single shared apiClient instance with skipOrgHeader: true.
 */

export async function fetchMyOrganizationRequests() {
  const { data } = await apiClient.get("/organization-requests/mine", {
    skipOrgHeader: true,
  });
  return Array.isArray(data) ? data : [];
}

export async function submitOrganizationRequest(payload) {
  const { data } = await apiClient.post("/organization-requests/", payload, {
    skipOrgHeader: true,
  });
  return data;
}

export async function cancelOrganizationRequest(requestId) {
  const { data } = await apiClient.post(
    `/organization-requests/${requestId}/cancel`,
    {},
    { skipOrgHeader: true },
  );
  return data;
}
