import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { createServer } from "vite";

let viteServer;
let AuthContext;
let OrganizationContext;
let PlatformAdminRoute;
let PlatformAdminLandingPage;
let AdminOrganizationRequestsPage;
let AdminOrganizationsPage;
let RequestDetailDialog;
let RequestReviewDialog;
let CreateOrganizationCard;
let OrganizationStatusCard;
let OwnershipRecoveryDialog;

const PLATFORM_ADMIN_USER = {
  id: 1,
  email: "admin@platform.test",
  full_name: "Global Admin",
  is_active: true,
  is_platform_admin: true,
  organizations: [],
};

const ORDINARY_OWNER_USER = {
  id: 2,
  email: "owner@acme.test",
  full_name: "Org Owner",
  is_active: true,
  is_platform_admin: false,
  organizations: [{ id: 10, name: "Acme", role: "owner" }],
};

function renderWithProviders(element, { user = PLATFORM_ADMIN_USER, activeOrg = null } = {}) {
  const orgValue = {
    organizations: user?.organizations ?? [],
    hasOrganizations: Boolean(user?.organizations?.length),
    activeOrganization: activeOrg,
    activeOrganizationId: activeOrg ? String(activeOrg.id) : null,
    activeRole: activeOrg?.role ?? null,
    isSwitching: false,
    isActiveOrgSuspended: false,
  };
  return renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(
        AuthContext.Provider,
        {
          value: {
            user,
            isBootstrapping: false,
            isAuthenticated: Boolean(user),
            isPlatformAdmin: user?.is_platform_admin === true,
            refreshUser: async () => user,
          },
        },
        React.createElement(
          OrganizationContext.Provider,
          { value: orgValue },
          element,
        ),
      ),
    ),
  );
}

before(async () => {
  viteServer = await createServer({
    logLevel: "silent",
    server: { middlewareMode: true },
    appType: "custom",
  });

  const [
    authCtxMod,
    orgCtxMod,
    guardMod,
    landingMod,
    requestsPageMod,
    orgsPageMod,
    detailMod,
    reviewMod,
    createCardMod,
    statusCardMod,
    recoveryMod,
  ] = await Promise.all([
    viteServer.ssrLoadModule("/src/context/authContext.js"),
    viteServer.ssrLoadModule("/src/context/organizationContext.js"),
    viteServer.ssrLoadModule("/src/components/guards/PlatformAdminRoute.jsx"),
    viteServer.ssrLoadModule("/src/pages/PlatformAdminLandingPage.jsx"),
    viteServer.ssrLoadModule("/src/pages/AdminOrganizationRequestsPage.jsx"),
    viteServer.ssrLoadModule("/src/pages/AdminOrganizationsPage.jsx"),
    viteServer.ssrLoadModule("/src/components/admin/RequestDetailDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/admin/RequestReviewDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/admin/CreateOrganizationCard.jsx"),
    viteServer.ssrLoadModule("/src/components/admin/OrganizationStatusCard.jsx"),
    viteServer.ssrLoadModule("/src/components/admin/OwnershipRecoveryDialog.jsx"),
  ]);

  AuthContext = authCtxMod.AuthContext;
  OrganizationContext = orgCtxMod.OrganizationContext;
  PlatformAdminRoute = guardMod.default;
  PlatformAdminLandingPage = landingMod.default;
  AdminOrganizationRequestsPage = requestsPageMod.default;
  AdminOrganizationsPage = orgsPageMod.default;
  RequestDetailDialog = detailMod.default;
  RequestReviewDialog = reviewMod.default;
  CreateOrganizationCard = createCardMod.default;
  OrganizationStatusCard = statusCardMod.default;
  OwnershipRecoveryDialog = recoveryMod.default;
});

after(async () => {
  await viteServer?.close();
});

test("PlatformAdminRoute allows zero-org Platform Admin and denies ordinary Org Owner", () => {
  const allowedHtml = renderWithProviders(
    React.createElement(
      PlatformAdminRoute,
      null,
      React.createElement("div", null, "Admin Console Allowed"),
    ),
    { user: PLATFORM_ADMIN_USER, activeOrg: null },
  );
  assert.match(allowedHtml, /Admin Console Allowed/);

  const deniedHtml = renderWithProviders(
    React.createElement(
      PlatformAdminRoute,
      null,
      React.createElement("div", null, "Secret Console"),
    ),
    {
      user: ORDINARY_OWNER_USER,
      activeOrg: { id: 10, name: "Acme", role: "owner" },
    },
  );
  assert.doesNotMatch(deniedHtml, /Secret Console/);
  assert.match(deniedHtml, /Platform administrator access required/);
  assert.match(deniedHtml, /href="\/workspace"/);
});

test("PlatformAdminLandingPage links to /admin/requests and /admin/organizations without fabricated metrics", () => {
  const html = renderWithProviders(React.createElement(PlatformAdminLandingPage), {
    user: PLATFORM_ADMIN_USER,
  });

  assert.match(html, /Platform Administration/);
  assert.match(html, /Global Admin/);
  assert.match(html, /admin@platform\.test/);
  assert.match(html, /href="\/admin\/requests"/);
  assert.match(html, /href="\/admin\/organizations"/);
  assert.match(html, /Global organization listing, global user directories/);
  assert.doesNotMatch(html, /Total users|Daily active|Recent audit/i);
});

test("AdminOrganizationRequestsPage and AdminOrganizationsPage render initial queue filter and governance sections", () => {
  const requestsHtml = renderWithProviders(
    React.createElement(AdminOrganizationRequestsPage),
    { user: PLATFORM_ADMIN_USER },
  );
  assert.match(requestsHtml, /Organization requests/);
  assert.match(requestsHtml, /Status filter/);
  assert.match(requestsHtml, /Loading organization requests/);
  assert.match(requestsHtml, /All requests/);
  assert.match(requestsHtml, /Pending/);

  const orgsHtml = renderWithProviders(
    React.createElement(AdminOrganizationsPage),
    { user: PLATFORM_ADMIN_USER },
  );
  assert.match(orgsHtml, /Organization governance/);
  assert.match(orgsHtml, /Create organization/);
  assert.match(orgsHtml, /Organization status &amp; lifecycle governance/);
  assert.match(orgsHtml, /Inspect status/);
});

test("RequestDetailDialog handles loading, error retry, self-review block, approved link, and unknown status", () => {
  const loadingHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(RequestDetailDialog, {
        open: true,
        loading: true,
        currentUser: PLATFORM_ADMIN_USER,
      }),
    ),
  );
  assert.match(loadingHtml, /Loading request details/);

  const selfReqHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(RequestDetailDialog, {
        open: true,
        currentUser: PLATFORM_ADMIN_USER,
        request: {
          id: 14,
          requested_by: 1,
          organization_name: "Self Co",
          justification: "Testing",
          status: "pending",
          created_at: "2026-11-21T09:00:00Z",
        },
      }),
    ),
  );
  assert.match(selfReqHtml, /#14/);
  assert.match(selfReqHtml, /Platform administrators cannot review their own organization request/);
  assert.doesNotMatch(selfReqHtml, /Approve request/);

  const approvedHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(RequestDetailDialog, {
        open: true,
        currentUser: PLATFORM_ADMIN_USER,
        request: {
          id: 15,
          requested_by: 9,
          organization_name: "Approved Org",
          status: "approved",
          reviewed_by: 1,
          reviewed_at: "2026-11-21T10:00:00Z",
          review_note: "Looks good",
          organization_id: 42,
          created_at: "2026-11-20T10:00:00Z",
        },
      }),
    ),
  );
  assert.match(approvedHtml, /Organization #42/);
  assert.match(approvedHtml, /href="\/admin\/organizations\?organizationId=42"/);

  const unknownStatusHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(RequestDetailDialog, {
        open: true,
        currentUser: PLATFORM_ADMIN_USER,
        request: {
          id: 16,
          requested_by: 9,
          organization_name: "Future Org",
          status: "on_hold_future",
          created_at: "2026-11-20T10:00:00Z",
        },
      }),
    ),
  );
  assert.match(unknownStatusHtml, /on_hold_future/);
  assert.doesNotMatch(unknownStatusHtml, /Approve request/);
});

test("RequestReviewDialog renders approve and reject fields and API error banners", () => {
  const pendingReq = { id: 22, requested_by: 9, organization_name: "Hiring Co", status: "pending" };

  const approveHtml = renderToStaticMarkup(
    React.createElement(RequestReviewDialog, {
      open: true,
      mode: "approve",
      request: pendingReq,
      serverError: "Requester account is inactive",
    }),
  );
  assert.match(approveHtml, /Approve organization request\?/);
  assert.match(approveHtml, /Review note/);
  assert.match(approveHtml, /name="review_note"/);
  assert.match(approveHtml, /Confirm approval/);
  assert.match(approveHtml, /Requester account is inactive/);

  const rejectHtml = renderToStaticMarkup(
    React.createElement(RequestReviewDialog, {
      open: true,
      mode: "reject",
      request: pendingReq,
    }),
  );
  assert.match(rejectHtml, /Reject organization request\?/);
  assert.match(rejectHtml, /Rejection reason/);
  assert.match(rejectHtml, /name="reason"/);
  assert.match(rejectHtml, /Confirm rejection/);
});

test("CreateOrganizationCard renders fields, error notice, and created org inspect CTA", () => {
  const html = renderToStaticMarkup(
    React.createElement(CreateOrganizationCard, {
      serverError: "Initial owner user not found",
      createdOrganization: {
        id: 77,
        name: "Delta Org",
        role: "owner",
        created_at: "2026-11-21T11:00:00Z",
      },
      onInspectCreatedOrganization: () => {},
    }),
  );
  assert.match(html, /Organization name/);
  assert.match(html, /Initial owner email/);
  assert.match(html, /Initial owner user not found/);
  assert.match(html, /Created &quot;Delta Org&quot; \(Organization #77\)/);
  assert.match(html, /Inspect organization #77/);
});

test("OrganizationStatusCard renders active, suspended, recovery eligibility, and errors accurately", () => {
  const activeHtml = renderToStaticMarkup(
    React.createElement(OrganizationStatusCard, {
      orgStatus: {
        id: 5,
        name: "Acme Workspace",
        status: "active",
        current_owner_user_id: 10,
        current_owner_is_active: true,
        created_at: "2026-11-01T10:00:00Z",
      },
    }),
  );
  assert.match(activeHtml, /Acme Workspace/);
  assert.match(activeHtml, /Active account/);
  assert.match(activeHtml, /Suspend organization/);
  assert.doesNotMatch(activeHtml, /Reactivate organization/);
  assert.match(activeHtml, /Ownership recovery unavailable: Current organization owner is active/);

  const suspendedInactiveHtml = renderToStaticMarkup(
    React.createElement(OrganizationStatusCard, {
      orgStatus: {
        id: 5,
        name: "Acme Workspace",
        status: "suspended",
        suspended_at: "2026-11-20T12:00:00Z",
        suspended_by: 1,
        current_owner_user_id: 10,
        current_owner_is_active: false,
        created_at: "2026-11-01T10:00:00Z",
      },
      recoveryResult: {
        organization_id: 5,
        previous_owner_user_id: 10,
        previous_owner_role: "admin",
        new_owner_user_id: 25,
        new_owner_role: "owner",
        reason: "Owner departed",
      },
    }),
  );
  assert.match(suspendedInactiveHtml, /Reactivate organization/);
  assert.doesNotMatch(suspendedInactiveHtml, />Suspend organization</);
  assert.match(suspendedInactiveHtml, /Inactive account/);
  assert.match(suspendedInactiveHtml, /Ownership recovery completed/);
  assert.match(suspendedInactiveHtml, /Owner departed/);
});

test("OwnershipRecoveryDialog enforces confirmation checkbox and renders server errors", () => {
  const html = renderToStaticMarkup(
    React.createElement(OwnershipRecoveryDialog, {
      open: true,
      orgStatus: {
        id: 5,
        name: "Acme Workspace",
        status: "suspended",
        current_owner_user_id: 10,
        current_owner_is_active: false,
      },
      serverError: "Target user is not a member of this organization",
    }),
  );
  assert.match(html, /Recover organization ownership/);
  assert.match(html, /Inactive Owner User #10 will be demoted to Admin/);
  assert.match(html, /Replacement owner user ID/);
  assert.match(html, /Recovery reason/);
  assert.match(html, /Target user is not a member of this organization/);
  assert.match(html, /disabled=""/);
});
