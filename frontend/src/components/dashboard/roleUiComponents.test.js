import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { createServer } from "vite";

let viteServer;
let AuthContext;
let OrganizationContext;
let RoleBadge;
let AppShell;
let RoleDashboardHeader;
let RoleDashboardWorkbench;
let JobSkillsBarChart;
let PipelineDonutChart;
let RoleBreakdownBars;
let CompactListCard;
let MembersPanel;
let EmptyState;
let RiveIllustration;
let SelectOrganizationPage;
let OnboardingPage;
let AuthSplitLayout;
let AuthShowcasePanel;
let Input;

function renderWithProviders(
  element,
  {
    initialEntries = ["/workspace"],
    user = {
      id: 1,
      email: "user@acme.test",
      full_name: "Alex User",
      is_active: true,
      is_platform_admin: false,
      organizations: [{ id: 10, name: "Acme Corp", role: "recruiter" }],
    },
    activeOrg = { id: 10, name: "Acme Corp", role: "recruiter" },
    isSuspended = false,
  } = {},
) {
  const organizations = user?.organizations ?? [];
  const orgValue = {
    organizations,
    hasOrganizations: organizations.length > 0,
    activeOrganization: activeOrg,
    activeOrganizationId: activeOrg ? String(activeOrg.id) : null,
    activeRole: activeOrg?.role ?? null,
    isSwitching: false,
    suspendedOrganizations: isSuspended && activeOrg ? { [String(activeOrg.id)]: { detail: "Suspended" } } : {},
    isActiveOrgSuspended: isSuspended,
    activeSuspensionReason: isSuspended ? "Suspended for review" : "",
    selectOrganization: () => true,
    clearOrganizationSelection: () => {},
  };

  return renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      { initialEntries },
      React.createElement(
        AuthContext.Provider,
        {
          value: {
            user,
            isBootstrapping: false,
            isAuthenticated: Boolean(user),
            isPlatformAdmin: user?.is_platform_admin === true,
            logout: async () => {},
            authNotice: "",
            clearAuthNotice: () => {},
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
    roleBadgeMod,
    appShellMod,
    dashHeaderMod,
    dashWorkbenchMod,
    chartsMod,
    membersMod,
    emptyStateMod,
    riveIllustrationMod,
    selectOrgMod,
    onboardingMod,
    authSplitMod,
    authShowcaseMod,
    inputMod,
  ] = await Promise.all([
    viteServer.ssrLoadModule("/src/context/authContext.js"),
    viteServer.ssrLoadModule("/src/context/organizationContext.js"),
    viteServer.ssrLoadModule("/src/components/ui/RoleBadge.jsx"),
    viteServer.ssrLoadModule("/src/components/layout/AppShell.jsx"),
    viteServer.ssrLoadModule("/src/components/dashboard/RoleDashboardHeader.jsx"),
    viteServer.ssrLoadModule("/src/components/dashboard/RoleDashboardWorkbench.jsx"),
    viteServer.ssrLoadModule("/src/components/dashboard/DashboardCharts.jsx"),
    viteServer.ssrLoadModule("/src/components/organization/MembersPanel.jsx"),
    viteServer.ssrLoadModule("/src/components/ui/EmptyState.jsx"),
    viteServer.ssrLoadModule("/src/components/ui/RiveIllustration.jsx"),
    viteServer.ssrLoadModule("/src/pages/SelectOrganizationPage.jsx"),
    viteServer.ssrLoadModule("/src/pages/OnboardingPage.jsx"),
    viteServer.ssrLoadModule("/src/components/layout/AuthSplitLayout.jsx"),
    viteServer.ssrLoadModule("/src/components/auth/AuthShowcasePanel.jsx"),
    viteServer.ssrLoadModule("/src/components/ui/Input.jsx"),
  ]);

  AuthContext = authCtxMod.AuthContext;
  OrganizationContext = orgCtxMod.OrganizationContext;
  RoleBadge = roleBadgeMod.default;
  AppShell = appShellMod.default;
  RoleDashboardHeader = dashHeaderMod.default;
  RoleDashboardWorkbench = dashWorkbenchMod.default;
  JobSkillsBarChart = chartsMod.JobSkillsBarChart;
  PipelineDonutChart = chartsMod.PipelineDonutChart;
  RoleBreakdownBars = chartsMod.RoleBreakdownBars;
  CompactListCard = chartsMod.CompactListCard;
  MembersPanel = membersMod.default;
  EmptyState = emptyStateMod.default;
  RiveIllustration = riveIllustrationMod.default;
  SelectOrganizationPage = selectOrgMod.default;
  OnboardingPage = onboardingMod.default;
  AuthSplitLayout = authSplitMod.default;
  AuthShowcasePanel = authShowcaseMod.default;
  Input = inputMod.default;
});

after(async () => {
  await viteServer?.close();
});

test("RoleBadge renders all 4 active workspace roles and onboarding fallback cleanly", () => {
  for (const [roleKey, expectedLabel] of [
    ["owner", "Owner"],
    ["admin", "Admin"],
    ["recruiter", "Recruiter"],
    ["viewer", "Viewer"],
    ["onboarding", "Onboarding"],
  ]) {
    const html = renderToStaticMarkup(React.createElement(RoleBadge, { role: roleKey }));
    assert.match(html, new RegExp(expectedLabel));
  }
});

test("AppShell renders decluttered role-tailored sidebar labels without frontend admin routes", () => {
  const recruiterHtml = renderWithProviders(
    React.createElement(AppShell, null, React.createElement("div", null, "Content")),
    {
      initialEntries: ["/workspace"],
      activeOrg: { id: 10, name: "Acme Corp", role: "recruiter" },
    },
  );
  assert.match(recruiterHtml, /Hiring/);
  assert.match(recruiterHtml, /Dashboard/);
  assert.match(recruiterHtml, /Directory/);
  assert.doesNotMatch(recruiterHtml, /View permissions for|Scoring Engine|Control Plane|CONTROL PLANE|Global/);

  const viewerHtml = renderWithProviders(
    React.createElement(AppShell, null, React.createElement("div", null, "Content")),
    {
      initialEntries: ["/workspace"],
      user: {
        id: 1,
        email: "viewer@acme.test",
        full_name: "Vera Viewer",
        is_active: true,
        is_platform_admin: true,
        organizations: [{ id: 10, name: "Acme Corp", role: "viewer" }],
      },
      activeOrg: { id: 10, name: "Acme Corp", role: "viewer" },
    },
  );
  assert.match(viewerHtml, /Review mode/);
  assert.doesNotMatch(viewerHtml, /View permissions for|Scoring Engine|Control Plane/);

  const onboardingHtml = renderWithProviders(
    React.createElement(AppShell, null, React.createElement("div", null, "Onboarding Body")),
    {
      initialEntries: ["/onboarding"],
      user: {
        id: 3,
        email: "newuser@acme.test",
        full_name: "New User",
        is_active: true,
        is_platform_admin: false,
        organizations: [],
      },
      activeOrg: null,
    },
  );
  assert.match(onboardingHtml, /Onboarding/);
  assert.doesNotMatch(onboardingHtml, /View permissions for|Scoring Engine/);
});

test("Pure-SVG DashboardCharts render real job and team metrics cleanly", () => {
  const sampleJobs = [
    {
      id: 11,
      title: "Backend Engineer",
      required_skills: ["Python", "FastAPI", "PostgreSQL", "Docker"],
      min_education_level: "bachelor",
      is_archived: false,
    },
    {
      id: 12,
      title: "QA Analyst",
      required_skills: ["Pytest", "Playwright"],
      min_education_level: "bachelor",
      is_archived: true,
    },
  ];
  const sampleMembers = [
    { id: 1, role: "owner" },
    { id: 2, role: "admin" },
    { id: 3, role: "recruiter" },
    { id: 4, role: "viewer" },
  ];

  const barHtml = renderWithProviders(
    React.createElement(JobSkillsBarChart, { jobs: sampleJobs }),
  );
  assert.match(barHtml, /Skill coverage/);
  assert.match(barHtml, /href="\/jobs\/11"/);
  assert.match(barHtml, />4</);

  const donutHtml = renderWithProviders(
    React.createElement(PipelineDonutChart, { jobs: sampleJobs }),
  );
  assert.match(donutHtml, /<svg/);
  assert.match(donutHtml, /50%/);
  assert.match(donutHtml, /Active/);

  const barsHtml = renderToStaticMarkup(
    React.createElement(RoleBreakdownBars, { members: sampleMembers }),
  );
  assert.match(barsHtml, /Owner/);
  assert.match(barsHtml, /Recruiter/);

  const listHtml = renderWithProviders(
    React.createElement(CompactListCard, {
      title: "Pending invites",
      count: 1,
      items: [
        {
          key: 1,
          monogram: "R",
          title: "recruiter@acme.test",
          meta: "Recruiter · Nov 24",
          badgeText: "Pending",
          to: "/organization",
        },
      ],
    }),
  );
  assert.match(listHtml, /Pending invites/);
  assert.match(listHtml, /recruiter@acme\.test/);
  assert.match(listHtml, /Pending/);
});

test("RoleDashboardHeader and RoleDashboardWorkbench render visual Bento layouts per role", () => {
  const sampleMembers = [
    { id: 1, role: "owner" },
    { id: 2, role: "admin" },
    { id: 3, role: "recruiter" },
    { id: 4, role: "viewer" },
  ];
  const sampleInvites = [
    {
      id: "inv-1",
      email: "invitee@acme.test",
      role: "recruiter",
      status: "pending",
      expires_at: "2026-12-01T10:00:00Z",
    },
  ];
  const sampleJobs = [
    {
      id: 11,
      title: "Backend Engineer",
      required_skills: ["Python", "FastAPI"],
      min_education_level: "bachelor",
      created_at: "2026-11-20T10:00:00Z",
      is_archived: false,
    },
  ];

  const ownerHeaderHtml = renderWithProviders(
    React.createElement(RoleDashboardHeader, {
      role: "owner",
      activeOrganization: { id: 10, name: "Acme Corp", role: "owner" },
      writable: true,
    }),
  );
  assert.match(ownerHeaderHtml, /Governance\./);
  assert.match(ownerHeaderHtml, /Team/);
  assert.match(ownerHeaderHtml, /New job/);

  const ownerWorkbenchHtml = renderWithProviders(
    React.createElement(RoleDashboardWorkbench, {
      role: "owner",
      jobs: sampleJobs,
      members: sampleMembers,
      invitations: sampleInvites,
      teamReady: true,
    }),
  );
  assert.match(ownerWorkbenchHtml, /Skill coverage/);
  assert.match(ownerWorkbenchHtml, /Team &amp; invites/);
  assert.match(ownerWorkbenchHtml, /invitee@acme\.test/);

  const adminWorkbenchHtml = renderWithProviders(
    React.createElement(RoleDashboardWorkbench, {
      role: "admin",
      jobs: sampleJobs,
      members: sampleMembers,
      invitations: sampleInvites,
      teamReady: true,
    }),
  );
  assert.match(adminWorkbenchHtml, /Pipeline status/);
  assert.match(adminWorkbenchHtml, /Pending invitations/);
  assert.match(adminWorkbenchHtml, /invitee@acme\.test/);

  const recruiterWorkbenchHtml = renderWithProviders(
    React.createElement(RoleDashboardWorkbench, {
      role: "recruiter",
      jobs: sampleJobs,
    }),
  );
  assert.match(recruiterWorkbenchHtml, /Active roles/);
  assert.match(recruiterWorkbenchHtml, /Screening queue/);
  assert.match(recruiterWorkbenchHtml, /Backend Engineer/);

  const viewerHeaderHtml = renderWithProviders(
    React.createElement(RoleDashboardHeader, {
      role: "viewer",
      activeOrganization: { id: 10, name: "Acme Corp", role: "viewer" },
      writable: false,
    }),
  );
  assert.match(viewerHeaderHtml, /Review\./);
  assert.match(viewerHeaderHtml, /Read-only/);
  assert.doesNotMatch(viewerHeaderHtml, /New job/);

  const viewerWorkbenchHtml = renderWithProviders(
    React.createElement(RoleDashboardWorkbench, {
      role: "viewer",
      jobs: sampleJobs,
    }),
  );
  assert.match(viewerWorkbenchHtml, /Open roles/);
  assert.match(viewerWorkbenchHtml, /Ready to review/);
  assert.match(viewerWorkbenchHtml, /CSV/);
});

test("MembersPanel marks protected Owner and fellow Admin rows clearly for Admin actors", () => {
  const adminHtml = renderToStaticMarkup(
    React.createElement(MembersPanel, {
      members: [
        {
          id: 1,
          user_id: 10,
          email: "owner@acme.test",
          full_name: "Alice Owner",
          role: "owner",
          is_self: false,
          created_at: "2026-11-01T10:00:00Z",
        },
        {
          id: 2,
          user_id: 11,
          email: "other-admin@acme.test",
          full_name: "Evan Admin",
          role: "admin",
          is_self: false,
          created_at: "2026-11-02T10:00:00Z",
        },
        {
          id: 3,
          user_id: 12,
          email: "rec@acme.test",
          full_name: "Carol Recruiter",
          role: "recruiter",
          is_self: false,
          created_at: "2026-11-03T10:00:00Z",
        },
      ],
      orgContext: {
        activeOrganization: { id: 7, name: "Acme", role: "admin" },
        activeRole: "admin",
        isActiveOrgSuspended: false,
      },
    }),
  );

  assert.match(adminHtml, /Protected/);
  assert.doesNotMatch(adminHtml, /Change role for Alice Owner/);
  assert.doesNotMatch(adminHtml, /Change role for Evan Admin/);
  assert.match(adminHtml, /Change role for Carol Recruiter/);
});

test("SelectOrganizationPage, OnboardingPage, and PlatformAdminLandingPage render decluttered Bento views", () => {
  const selectOrgHtml = renderWithProviders(
    React.createElement(SelectOrganizationPage),
    {
      initialEntries: ["/select-organization"],
      user: {
        id: 1,
        email: "multi@acme.test",
        full_name: "Multi Role",
        is_active: true,
        is_platform_admin: true,
        organizations: [
          { id: 10, name: "Acme Corp", role: "owner" },
          { id: 11, name: "Beta Labs", role: "viewer" },
        ],
      },
      activeOrg: null,
    },
  );
  assert.doesNotMatch(selectOrgHtml, /Open Control Plane/);
  assert.match(selectOrgHtml, /Acme Corp/);
  assert.match(selectOrgHtml, /Beta Labs/);

  const onboardingHtml = renderWithProviders(
    React.createElement(OnboardingPage),
    {
      initialEntries: ["/onboarding"],
      user: {
        id: 2,
        email: "new@acme.test",
        full_name: "New Recruiter",
        is_active: true,
        is_platform_admin: false,
        organizations: [],
      },
      activeOrg: null,
    },
  );
  assert.match(onboardingHtml, /Path 1 · Create a workspace/);
  assert.match(onboardingHtml, /0 \/ 1 owned/);
  assert.match(onboardingHtml, /Path 2 · Join an existing team/);
  assert.doesNotMatch(onboardingHtml, /Open platform admin console/);

  const onboardingAtLimitHtml = renderWithProviders(
    React.createElement(OnboardingPage),
    {
      initialEntries: ["/onboarding"],
      user: {
        id: 3,
        email: "owner@acme.test",
        full_name: "Existing Owner",
        is_active: true,
        is_platform_admin: false,
        organizations: [{ id: 20, name: "Owned Org", role: "owner" }],
      },
      activeOrg: null,
    },
  );
  assert.match(onboardingAtLimitHtml, /Limit reached/);

  const headerUnderLimitHtml = renderWithProviders(
    React.createElement(RoleDashboardHeader, {
      role: "recruiter",
      writable: true,
      jobQuota: { usedCount: 2, maxJobs: 3, canCreate: true },
    }),
  );
  assert.match(headerUnderLimitHtml, /2 \/ 3 jobs/);
  assert.match(headerUnderLimitHtml, /New job/);

  const headerAtLimitHtml = renderWithProviders(
    React.createElement(RoleDashboardHeader, {
      role: "owner",
      writable: true,
      jobQuota: { usedCount: 3, maxJobs: 3, canCreate: false },
    }),
  );
  assert.match(headerAtLimitHtml, /3 \/ 3 jobs/);
  assert.match(headerAtLimitHtml, /Job limit reached \(3\/3\)/);
  assert.doesNotMatch(headerAtLimitHtml, /href="\/jobs\/new"/);

  const headerViewerHtml = renderWithProviders(
    React.createElement(RoleDashboardHeader, {
      role: "viewer",
      writable: false,
      jobQuota: { usedCount: 1, maxJobs: 3, canCreate: false },
    }),
  );
  assert.match(headerViewerHtml, /Read-only/);
  assert.match(headerViewerHtml, /1 \/ 3 jobs/);
  assert.doesNotMatch(headerViewerHtml, /New job/);
});

test("EmptyState and RiveIllustration render fallback safely under SSR without attempting canvas/WASM", () => {
  const emptyPresetHtml = renderToStaticMarkup(
    React.createElement(EmptyState, {
      icon: () => React.createElement("svg", { "data-fallback": "icon" }),
      rivePreset: "empty-jobs",
      title: "No jobs yet",
      description: "Create a job posting to start screening.",
    }),
  );
  assert.match(emptyPresetHtml, /No jobs yet/);
  assert.match(emptyPresetHtml, /Create a job posting to start screening\./);
  assert.match(emptyPresetHtml, /data-fallback="icon"/);

  const emptyExplicitSrcHtml = renderToStaticMarkup(
    React.createElement(EmptyState, {
      icon: () => React.createElement("svg", { "data-fallback": "explicit" }),
      rivePreset: "empty-jobs",
      riveSrc: "/animations/test.riv",
      title: "No jobs yet",
      description: "Fallback must render on SSR.",
    }),
  );
  assert.match(emptyExplicitSrcHtml, /data-fallback="explicit"/);
  assert.doesNotMatch(emptyExplicitSrcHtml, /<canvas/);

  const riveDirectHtml = renderToStaticMarkup(
    React.createElement(RiveIllustration, {
      src: "/animations/test.riv",
      fallback: React.createElement("span", null, "SSR Fallback"),
    }),
  );
  assert.match(riveDirectHtml, /SSR Fallback/);
  assert.doesNotMatch(riveDirectHtml, /<canvas/);
});

test("AuthShowcasePanel, AuthSplitLayout, and Input pill variant render safely under SSR", () => {
  const loginShowcaseHtml = renderToStaticMarkup(
    React.createElement(AuthShowcasePanel, { variant: "login" }),
  );
  assert.match(loginShowcaseHtml, /hybrid_v2/);
  assert.match(loginShowcaseHtml, /Sample preview/);
  assert.match(loginShowcaseHtml, /84%/);
  assert.doesNotMatch(loginShowcaseHtml, /<canvas/);

  const registerShowcaseHtml = renderToStaticMarkup(
    React.createElement(AuthShowcasePanel, { variant: "register" }),
  );
  assert.match(registerShowcaseHtml, /Role Workspaces/);
  assert.doesNotMatch(registerShowcaseHtml, /<canvas/);

  const loginSplitHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(
        AuthSplitLayout,
        {
          variant: "login",
          topLinkTo: "/register",
          topLinkLabel: "Create account",
          footerText: "Authorized hiring workspaces.",
        },
        React.createElement("div", null, "Login child slot"),
      ),
    ),
  );
  assert.match(loginSplitHtml, /Smart Resume Screener/);
  assert.match(loginSplitHtml, /hybrid_v2/);
  assert.match(loginSplitHtml, /Login child slot/);
  assert.match(loginSplitHtml, /84%/);

  const registerSplitHtml = renderToStaticMarkup(
    React.createElement(
      MemoryRouter,
      null,
      React.createElement(
        AuthSplitLayout,
        {
          variant: "register",
          topLinkTo: "/login",
          topLinkLabel: "Sign in",
          footerText: "Invite-only or approved workspaces.",
        },
        React.createElement("div", null, "Register child slot"),
      ),
    ),
  );
  assert.match(registerSplitHtml, /Smart Resume Screener/);
  assert.match(registerSplitHtml, /hybrid_v2/);
  assert.match(registerSplitHtml, /Register child slot/);
  assert.match(registerSplitHtml, /Role Workspaces/);

  const pillInputHtml = renderToStaticMarkup(
    React.createElement(Input, {
      id: "pill-email",
      rounded: "pill",
      placeholder: "recruiter@company.com",
    }),
  );
  assert.match(pillInputHtml, /rounded-full/);

  const defaultInputHtml = renderToStaticMarkup(
    React.createElement(Input, {
      id: "default-email",
      placeholder: "recruiter@company.com",
    }),
  );
  assert.match(defaultInputHtml, /rounded-lg/);
});
