import { Link } from "react-router-dom";
import { LuArrowRight } from "react-icons/lu";
import { formatJobDate } from "../../utils/jobDomain.js";
import { formatOrganizationDate } from "../../utils/organizationDomain.js";
import { normalizeRoleKey } from "../../utils/roleExperience.js";
import Badge from "../ui/Badge.jsx";
import RoleBadge from "../ui/RoleBadge.jsx";
import {
  CompactListCard,
  JobSkillsBarChart,
  PipelineDonutChart,
  RoleBreakdownBars,
} from "./DashboardCharts.jsx";

function OwnerTeamCard({ members = [], invitations = [], teamReady = false }) {
  const pendingInvites = Array.isArray(invitations)
    ? invitations.filter(
        (inv) =>
          inv && (typeof inv.status !== "string" || inv.status.trim().toLowerCase() === "pending"),
      )
    : [];

  return (
    <section
      aria-label="Team and invitations"
      className="surface-card rounded-[16px] p-4 sm:p-5 flex flex-col justify-start gap-3.5"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <h2 className="text-sm font-semibold text-ink truncate">Team &amp; invites</h2>
          {teamReady && pendingInvites.length > 0 && (
            <Badge variant="warning" dot className="tabular-nums text-[11px]">
              {pendingInvites.length} pending
            </Badge>
          )}
        </div>
        <Link
          to="/organization"
          className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink transition-colors shrink-0"
        >
          <span>Manage</span>
          <LuArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>

      <RoleBreakdownBars members={members} loading={!teamReady} />

      {teamReady && pendingInvites.length > 0 && (
        <div className="mt-auto pt-2.5 border-t border-line space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
            Pending invites
          </p>
          <ul className="space-y-1.5">
            {pendingInvites.slice(0, 2).map((inv) => (
              <li
                key={inv.id}
                className="flex items-center justify-between gap-2 text-xs rounded-[10px] bg-[#f7f7f5] px-2.5 py-1.5"
              >
                <span className="truncate font-medium text-ink">{inv.email}</span>
                <RoleBadge role={inv.role} size="xs" showIcon={false} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export default function RoleDashboardWorkbench({
  role,
  jobs = [],
  members = [],
  invitations = [],
  teamReady = false,
}) {
  const roleKey = normalizeRoleKey(role) ?? "viewer";
  const safeJobs = Array.isArray(jobs) ? jobs : [];
  const activeJobs = safeJobs.filter((job) => job && !job.is_archived);
  const pendingInvites = Array.isArray(invitations)
    ? invitations.filter(
        (inv) =>
          inv && (typeof inv.status !== "string" || inv.status.trim().toLowerCase() === "pending"),
      )
    : [];

  if (roleKey === "owner") {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-8 flex flex-col [&>*]:flex-1">
          <JobSkillsBarChart
            jobs={safeJobs}
            title="Skill coverage"
            actionTo="/jobs"
            actionLabel="All jobs"
          />
        </div>
        <div className="lg:col-span-4 flex flex-col [&>*]:flex-1">
          <OwnerTeamCard
            members={members}
            invitations={pendingInvites}
            teamReady={teamReady}
          />
        </div>
      </div>
    );
  }

  if (roleKey === "admin") {
    const inviteItems = pendingInvites.slice(0, 4).map((inv) => ({
      key: inv.id,
      monogram: inv.email,
      title: inv.email,
      meta: `Expires ${formatOrganizationDate(inv.expires_at)}`,
      roleKey: inv.role,
      to: "/organization",
    }));

    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-8 flex flex-col [&>*]:flex-1">
          <PipelineDonutChart
            jobs={safeJobs}
            title="Pipeline status"
            actionTo="/jobs"
            actionLabel="All jobs"
          />
        </div>
        <div className="lg:col-span-4 flex flex-col [&>*]:flex-1">
          <CompactListCard
            title="Pending invitations"
            count={teamReady ? pendingInvites.length : null}
            actionTo="/organization"
            actionLabel="Manage"
            items={inviteItems}
            emptyTitle="No pending invitations"
            loading={!teamReady}
          />
        </div>
      </div>
    );
  }

  if (roleKey === "recruiter") {
    const queueItems = activeJobs.slice(0, 4).map((job) => {
      const skillCount = Array.isArray(job.required_skills) ? job.required_skills.length : 0;
      return {
        key: job.id,
        monogram: job.title,
        title: job.title,
        meta: `${skillCount} ${skillCount === 1 ? "skill" : "skills"} · ${formatJobDate(job.created_at)}`,
        ctaLabel: "Screen",
        to: `/jobs/${job.id}`,
      };
    });

    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-8 flex flex-col [&>*]:flex-1">
          <JobSkillsBarChart
            jobs={activeJobs.length > 0 ? activeJobs : safeJobs}
            title="Active roles"
            actionTo="/jobs"
            actionLabel="All jobs"
          />
        </div>
        <div className="lg:col-span-4 flex flex-col [&>*]:flex-1">
          <CompactListCard
            title="Screening queue"
            count={activeJobs.length}
            actionTo="/jobs"
            actionLabel="All jobs"
            items={queueItems}
            emptyTitle="No active jobs"
          />
        </div>
      </div>
    );
  }

  const reviewItems = activeJobs.slice(0, 4).map((job) => {
    const skillCount = Array.isArray(job.required_skills) ? job.required_skills.length : 0;
    return {
      key: job.id,
      monogram: job.title,
      title: job.title,
      meta: `${skillCount} ${skillCount === 1 ? "skill" : "skills"} · ${formatJobDate(job.created_at)}`,
      ctaLabel: "Review",
      to: `/jobs/${job.id}`,
    };
  });

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
      <div className="lg:col-span-8 flex flex-col [&>*]:flex-1">
        <PipelineDonutChart
          jobs={safeJobs}
          title="Open roles"
          actionTo="/jobs"
          actionLabel="All jobs"
        />
      </div>
      <div className="lg:col-span-4 flex flex-col [&>*]:flex-1">
        <CompactListCard
          title="Ready to review"
          count={activeJobs.length}
          badge="CSV"
          actionTo="/jobs"
          actionLabel="All jobs"
          items={reviewItems}
          emptyTitle="No active jobs"
        />
      </div>
    </div>
  );
}
