import apiClient from "./client.js";

/**
 * Organization invitation preview & acceptance API client.
 * Both endpoints require authentication and are global (never send X-Organization-ID).
 */

export async function previewInvitation(token) {
  const { data } = await apiClient.post(
    "/organizations/invitations/preview",
    { token },
    { skipOrgHeader: true },
  );
  return data;
}

export async function acceptInvitation(token) {
  const { data } = await apiClient.post(
    "/organizations/invitations/accept",
    { token },
    { skipOrgHeader: true },
  );
  return data;
}
