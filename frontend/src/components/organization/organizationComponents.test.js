import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { createServer } from "vite";

let viteServer;
let MembersPanel;
let InvitationsPanel;
let InviteMemberDialog;
let ChangeRoleDialog;
let TransferOwnershipDialog;
let MembershipLifecycleSection;
let OrganizationSettingsSection;
let DeleteOrganizationDialog;
let DeleteAccountDialog;
let ConfirmDialog;

function makeCtx(role, extra = {}) {
  return {
    activeOrganization: { id: 7, name: "Acme Talent", role },
    activeRole: role,
    isActiveOrgSuspended: false,
    ...extra,
  };
}

const SAMPLE_MEMBERS = [
  {
    id: 1,
    user_id: 10,
    email: "owner@acme.test",
    full_name: "Alice Owner",
    role: "owner",
    is_self: true,
    created_at: "2026-11-01T10:00:00Z",
  },
  {
    id: 2,
    user_id: 11,
    email: "admin@acme.test",
    full_name: "Bob Admin",
    role: "admin",
    is_self: false,
    created_at: "2026-11-02T10:00:00Z",
  },
  {
    id: 3,
    user_id: 12,
    email: "recruiter@acme.test",
    full_name: "Carol Recruiter",
    role: "recruiter",
    is_self: false,
    created_at: "2026-11-03T10:00:00Z",
  },
  {
    id: 4,
    user_id: 13,
    email: "viewer@acme.test",
    full_name: null,
    role: "viewer",
    is_self: false,
    created_at: "2026-11-04T10:00:00Z",
  },
];

const SAMPLE_INVITES = [
  {
    id: "inv-admin",
    email: "new.admin@acme.test",
    role: "admin",
    created_at: "2026-11-20T09:00:00Z",
    expires_at: "2026-11-27T09:00:00Z",
  },
  {
    id: "inv-rec",
    email: "new.recruiter@acme.test",
    role: "recruiter",
    created_at: "2026-11-20T10:00:00Z",
    expires_at: "2026-11-27T10:00:00Z",
  },
];

before(async () => {
  viteServer = await createServer({
    logLevel: "silent",
    server: { middlewareMode: true },
    appType: "custom",
  });
  const [
    membersMod,
    invitesMod,
    inviteDialogMod,
    changeRoleMod,
    transferMod,
    lifecycleMod,
    settingsMod,
    deleteDialogMod,
    deleteAccountMod,
    confirmMod,
  ] = await Promise.all([
    viteServer.ssrLoadModule("/src/components/organization/MembersPanel.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/InvitationsPanel.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/InviteMemberDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/ChangeRoleDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/TransferOwnershipDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/MembershipLifecycleSection.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/OrganizationSettingsSection.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/DeleteOrganizationDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/auth/DeleteAccountDialog.jsx"),
    viteServer.ssrLoadModule("/src/components/ui/ConfirmDialog.jsx"),
  ]);

  MembersPanel = membersMod.default;
  InvitationsPanel = invitesMod.default;
  InviteMemberDialog = inviteDialogMod.default;
  ChangeRoleDialog = changeRoleMod.default;
  TransferOwnershipDialog = transferMod.default;
  MembershipLifecycleSection = lifecycleMod.default;
  OrganizationSettingsSection = settingsMod.default;
  DeleteOrganizationDialog = deleteDialogMod.default;
  DeleteAccountDialog = deleteAccountMod.default;
  ConfirmDialog = confirmMod.default;
});

after(async () => {
  await viteServer?.close();
});

test("Toaster component imports and renders safely without SSR errors", async () => {
  const sonnerMod = await viteServer.ssrLoadModule("/src/components/ui/sonner.jsx");
  assert.ok(sonnerMod.Toaster, "Toaster export must be present");
  const html = renderToStaticMarkup(React.createElement(sonnerMod.Toaster));
  assert.ok(typeof html === "string", "Toaster must render static markup safely");
});

test("BrandMark, Badge dot indicator, PageHeader, and AuthSplitLayout render cleanly", async () => {
  const [brandMarkMod, badgeMod, pageHeaderMod, authSplitMod] = await Promise.all([
    viteServer.ssrLoadModule("/src/components/ui/BrandMark.jsx"),
    viteServer.ssrLoadModule("/src/components/ui/Badge.jsx"),
    viteServer.ssrLoadModule("/src/components/ui/PageHeader.jsx"),
    viteServer.ssrLoadModule("/src/components/layout/AuthSplitLayout.jsx"),
  ]);

  const brandHtml = renderToStaticMarkup(
    React.createElement(brandMarkMod.default, { size: "md" }),
  );
  assert.match(brandHtml, /<svg/);

  const badgeHtml = renderToStaticMarkup(
    React.createElement(badgeMod.default, { variant: "success", dot: true }, "Active"),
  );
  assert.match(badgeHtml, /Active/);
  assert.match(badgeHtml, /rounded-full/);

  const headerHtml = renderToStaticMarkup(
    React.createElement(pageHeaderMod.default, {
      title: "Senior Engineer",
      badge: React.createElement(badgeMod.default, { variant: "success", dot: true }, "Active"),
      description: "Role details",
    }),
  );
  assert.match(headerHtml, /Senior Engineer/);
  assert.match(headerHtml, /Active/);

  const authHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(
        authSplitMod.default,
        {
          topLinkTo: "/register",
          topLinkLabel: "Create account",
          footerText: "Authorized access",
        },
        React.createElement("div", null, "Sign in form content"),
      ),
    ),
  );
  assert.match(authHtml, /Smart Resume Screener/);
  assert.match(authHtml, /hybrid_v2/);
  assert.match(authHtml, /Sign in form content/);
});

test("MembersPanel renders loading, empty, and error-retry states accurately", () => {
  const loadingHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: [],
      loading: true,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(loadingHtml, /Loading organization members/);

  const emptyHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: [],
      loading: false,
      orgContext: makeCtx("viewer"),
    }),
  );
  assert.match(emptyHtml, /No members returned/);

  const errorHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: [],
      loading: false,
      error: "Database unreachable",
      orgContext: makeCtx("owner"),
      onRetry: () => {},
    }),
  );
  assert.match(errorHtml, /Unable to load organization members/);
  assert.match(errorHtml, /Database unreachable/);
  assert.match(errorHtml, /Retry/);
});

test("MembersPanel renders real member data and enforces role & platform-admin boundaries", () => {
  const ownerHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: SAMPLE_MEMBERS,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(ownerHtml, /Alice Owner/);
  assert.match(ownerHtml, /owner@acme\.test/);
  assert.match(ownerHtml, /You/);
  assert.match(ownerHtml, /viewer@acme\.test/);
  assert.match(ownerHtml, /Name not provided/);
  assert.match(ownerHtml, /Change role for Bob Admin/);
  assert.match(ownerHtml, /Remove Bob Admin/);
  assert.match(ownerHtml, /Change role for Carol Recruiter/);
  assert.doesNotMatch(ownerHtml, /Change role for Alice Owner/);
  assert.doesNotMatch(ownerHtml, /Remove Alice Owner/);

  // Admin cannot change or remove another admin or self, but can manage recruiter/viewer
  const adminHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: SAMPLE_MEMBERS.map((m) => ({
        ...m,
        is_self: m.role === "admin",
      })),
      orgContext: makeCtx("admin"),
    }),
  );
  assert.doesNotMatch(adminHtml, /Change role for Bob Admin/);
  assert.doesNotMatch(adminHtml, /Remove Bob Admin/);
  assert.match(adminHtml, /Change role for Carol Recruiter/);
  assert.match(adminHtml, /Remove Carol Recruiter/);

  // Viewer + Platform Admin flag MUST NOT unlock management controls
  const viewerPlatformAdminHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: SAMPLE_MEMBERS,
      orgContext: makeCtx("viewer", { isPlatformAdmin: true }),
    }),
  );
  assert.doesNotMatch(viewerPlatformAdminHtml, /Change role/);
  assert.doesNotMatch(viewerPlatformAdminHtml, /Remove /);
});

test("InvitationsPanel renders pending list, loading/empty/error states, admin restrictions, and ephemeral token banner", () => {
  const loadingHtml = renderToStaticMarkup(
    React.createElement(InvitationsPanel, {
      invitations: [],
      loading: true,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(loadingHtml, /Loading pending invitations/);

  const emptyHtml = renderToStaticMarkup(
    React.createElement(InvitationsPanel, {
      invitations: [],
      loading: false,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(emptyHtml, /No pending invitations/);
  assert.doesNotMatch(emptyHtml, /One-time invitation token/);

  const errorHtml = renderToStaticMarkup(
    React.createElement(InvitationsPanel, {
      invitations: [],
      loading: false,
      error: "Failed to load pending invitations",
      orgContext: makeCtx("owner"),
      onRetry: () => {},
    }),
  );
  assert.match(errorHtml, /Unable to load pending invitations/);
  assert.match(errorHtml, /Failed to load pending invitations/);
  assert.match(errorHtml, /Retry/);

  const adminListHtml = renderToStaticMarkup(
    React.createElement(InvitationsPanel, {
      invitations: SAMPLE_INVITES,
      orgContext: makeCtx("admin"),
    }),
  );
  assert.match(adminListHtml, /new\.admin@acme\.test/);
  assert.match(adminListHtml, /new\.recruiter@acme\.test/);
  assert.doesNotMatch(adminListHtml, /Revoke invitation for new\.admin@acme\.test/);
  assert.match(adminListHtml, /Owner only/);
  assert.match(adminListHtml, /Revoke invitation for new\.recruiter@acme\.test/);

  const withOneTimeTokenHtml = renderToStaticMarkup(
    React.createElement(InvitationsPanel, {
      invitations: SAMPLE_INVITES,
      orgContext: makeCtx("owner"),
      acceptOrigin: "http://127.0.0.1:5173",
      createdInvitation: {
        id: "inv-created",
        email: "invitee@acme.test",
        role: "recruiter",
        token: "abcd1234secretTokenValue5678wxyz",
        expires_at: "2026-11-28T09:00:00Z",
      },
    }),
  );
  assert.match(withOneTimeTokenHtml, /Invitation created for/);
  assert.match(withOneTimeTokenHtml, /invitee@acme\.test/);
  assert.match(withOneTimeTokenHtml, /abcd••••••••••••••••wxyz/);
  assert.doesNotMatch(withOneTimeTokenHtml, /secretTokenValue/);
  assert.match(withOneTimeTokenHtml, /Copy token/);
  assert.match(withOneTimeTokenHtml, /Copy invite link/);
  assert.match(withOneTimeTokenHtml, /Show token/);
  assert.match(withOneTimeTokenHtml, /Done, hide token/);
});

test("InviteMemberDialog limits roles by actor and renders error feedback", () => {
  const adminDialogHtml = renderToStaticMarkup(
    React.createElement(InviteMemberDialog, {
      open: true,
      orgContext: makeCtx("admin"),
      serverError: "An active invitation already exists for this email",
    }),
  );
  assert.match(adminDialogHtml, /Invite organization member/);
  assert.match(adminDialogHtml, /Email address/);
  assert.match(adminDialogHtml, /Organization role/);
  assert.match(adminDialogHtml, /Recruiter/);
  assert.match(adminDialogHtml, /Viewer/);
  assert.doesNotMatch(adminDialogHtml, /<option value="admin"[^>]*>/);
  assert.match(adminDialogHtml, /An active invitation already exists for this email/);

  const ownerDialogHtml = renderToStaticMarkup(
    React.createElement(InviteMemberDialog, {
      open: true,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(ownerDialogHtml, /<option value="admin"[^>]*>/);
  assert.match(ownerDialogHtml, /<option value="recruiter"[^>]*>/);
  assert.match(ownerDialogHtml, /<option value="viewer"[^>]*>/);
});

test("ChangeRoleDialog shows current role, limits selectable roles, and requires explicit confirmation", () => {
  const member = SAMPLE_MEMBERS[2]; // Carol Recruiter
  const initialHtml = renderToStaticMarkup(
    React.createElement(ChangeRoleDialog, {
      open: true,
      member,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(initialHtml, /Change member role/);
  assert.match(initialHtml, /Current role:/);
  assert.match(initialHtml, /Recruiter/);
  assert.match(initialHtml, /<option value="admin"[^>]*>/);
  assert.match(initialHtml, /disabled=""/);

  const changedPreviewHtml = renderToStaticMarkup(
    React.createElement(ChangeRoleDialog, {
      open: true,
      member,
      initialRole: "admin",
      orgContext: makeCtx("owner"),
      serverError: "Cannot modify role right now",
    }),
  );
  assert.match(changedPreviewHtml, /Confirm granting Admin privileges/);
  assert.match(changedPreviewHtml, /I confirm updating Carol Recruiter/);
  assert.match(changedPreviewHtml, /Confirm role change/);
  assert.match(changedPreviewHtml, /Cannot modify role right now/);

  const adminActorHtml = renderToStaticMarkup(
    React.createElement(ChangeRoleDialog, {
      open: true,
      member,
      orgContext: makeCtx("admin"),
    }),
  );
  assert.doesNotMatch(adminActorHtml, /<option value="admin"[^>]*>/);
  assert.match(adminActorHtml, /<option value="recruiter"[^>]*>/);
  assert.match(adminActorHtml, /<option value="viewer"[^>]*>/);
});

test("TransferOwnershipDialog lists eligible members only, requires confirmation checkbox, and shows errors", () => {
  const html = renderToStaticMarkup(
    React.createElement(TransferOwnershipDialog, {
      open: true,
      organizationName: "Acme Talent",
      members: SAMPLE_MEMBERS,
      orgContext: makeCtx("owner"),
      serverError: "Target user must be active to receive organization ownership",
    }),
  );
  assert.match(html, /Transfer organization ownership/);
  assert.match(html, /Your role will change to Admin/);
  assert.doesNotMatch(html, /owner@acme\.test/);
  assert.match(html, /Bob Admin \(admin@acme\.test\)/);
  assert.match(html, /Carol Recruiter \(recruiter@acme\.test\)/);
  assert.match(html, /I understand that transferring ownership/);
  assert.match(html, /disabled=""/);
  assert.match(html, /Target user must be active to receive organization ownership/);
});

test("MembershipLifecycleSection and ConfirmDialog enforce owner leave block and destructive confirmations", () => {
  const ownerSectionHtml = renderToStaticMarkup(
    React.createElement(MembershipLifecycleSection, {
      organizationName: "Acme Talent",
      members: SAMPLE_MEMBERS,
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(ownerSectionHtml, /Transfer ownership/);
  assert.match(ownerSectionHtml, /Transfer ownership before leaving|Transfer ownership first/);
  assert.match(ownerSectionHtml, /Delete organization/);
  assert.doesNotMatch(ownerSectionHtml, />Leave organization<\/button>/);

  const memberSectionHtml = renderToStaticMarkup(
    React.createElement(MembershipLifecycleSection, {
      organizationName: "Acme Talent",
      members: SAMPLE_MEMBERS,
      orgContext: makeCtx("recruiter"),
    }),
  );
  assert.doesNotMatch(memberSectionHtml, /Transfer Owner privileges/);
  assert.doesNotMatch(memberSectionHtml, /Delete organization/);
  assert.match(memberSectionHtml, /Leave organization/);

  const confirmLeaveHtml = renderToStaticMarkup(
    React.createElement(ConfirmDialog, {
      open: true,
      title: "Leave Acme Talent?",
      description: "You will lose access unless re-invited.",
      confirmLabel: "Leave organization",
      error: "Transfer organization ownership before leaving the organization",
    }),
  );
  assert.match(confirmLeaveHtml, /Leave Acme Talent\?/);
  assert.match(confirmLeaveHtml, /Transfer organization ownership before leaving the organization/);
});

test("OrganizationSettingsSection and DeleteOrganizationDialog render owner controls and confirmation prompt", () => {
  const collapsedHtml = renderToStaticMarkup(
    React.createElement(OrganizationSettingsSection, {
      organizationName: "Acme Talent",
      orgContext: makeCtx("owner"),
    }),
  );
  assert.match(collapsedHtml, /Organization details/);
  assert.match(collapsedHtml, /Acme Talent/);
  assert.match(collapsedHtml, /Rename/);
  assert.doesNotMatch(collapsedHtml, /<input/);
  assert.doesNotMatch(collapsedHtml, /Owner action/);

  const editingHtml = renderToStaticMarkup(
    React.createElement(OrganizationSettingsSection, {
      organizationName: "Acme Talent",
      orgContext: makeCtx("owner"),
      defaultEditing: true,
    }),
  );
  assert.match(editingHtml, /Organization details/);
  assert.match(editingHtml, /value="Acme Talent"/);
  assert.match(editingHtml, /11 \/ 160/);
  assert.match(editingHtml, /Cancel/);
  assert.match(editingHtml, /Save name/);
  assert.match(editingHtml, /disabled=""/);

  const deleteDialogHtml = renderToStaticMarkup(
    React.createElement(DeleteOrganizationDialog, {
      open: true,
      organizationName: "Acme Talent",
      serverError: "Confirmation name does not match the organization name",
    }),
  );
  assert.match(deleteDialogHtml, /Delete Acme Talent\?/);
  assert.match(deleteDialogHtml, /Type &quot;Acme Talent&quot; to confirm/);
  assert.match(deleteDialogHtml, /Confirmation name does not match the organization name/);
  assert.match(deleteDialogHtml, /disabled=""/);
});

test("DeleteAccountDialog renders warning popup and password or OTP confirmation modes", () => {
  const pwHtml = renderToStaticMarkup(
    React.createElement(DeleteAccountDialog, {
      open: true,
      email: "user@acme.test",
      hasPassword: true,
      serverError: "Invalid password",
    }),
  );
  assert.match(pwHtml, /Delete your account\?/);
  assert.match(pwHtml, /Warning: This action cannot be undone/);
  assert.match(pwHtml, /Confirm your password/);
  assert.match(pwHtml, /Invalid password/);
  assert.match(pwHtml, /disabled=""/);

  const otpHtml = renderToStaticMarkup(
    React.createElement(DeleteAccountDialog, {
      open: true,
      email: "oauth@acme.test",
      hasPassword: false,
    }),
  );
  assert.match(otpHtml, /Send verification code/);
});
