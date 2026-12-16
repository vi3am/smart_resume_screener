import { Link } from "react-router-dom";
import { LuPlus, LuUsers } from "react-icons/lu";
import { normalizeRoleKey } from "../../utils/roleExperience.js";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

const HEADER_TITLES = {
  owner: { prefix: "Workspace ", emphasis: "Governance." },
  admin: { prefix: "Hiring ", emphasis: "Operations." },
  recruiter: { prefix: "Screening ", emphasis: "Workbench." },
  viewer: { prefix: "Candidate ", emphasis: "Review." },
};

export default function RoleDashboardHeader({
  role,
  writable = false,
  isSuspended = false,
  jobQuota = null,
}) {
  const roleKey = normalizeRoleKey(role) ?? "viewer";
  const title = HEADER_TITLES[roleKey] ?? HEADER_TITLES.viewer;
  const secondaryTo = roleKey === "owner" || roleKey === "admin" ? "/organization" : "/jobs";
  const secondaryLabel =
    roleKey === "owner" || roleKey === "admin" ? "Team" : "All jobs";

  const hasQuota = jobQuota && typeof jobQuota === "object";
  const usedJobs = hasQuota ? (jobQuota.usedCount ?? jobQuota.used_count ?? 0) : null;
  const maxJobs = hasQuota ? (jobQuota.maxJobs ?? jobQuota.max_jobs ?? 3) : null;
  const isAtJobLimit = hasQuota ? usedJobs >= maxJobs : false;
  const canCreateJob = hasQuota
    ? (jobQuota.canCreate ?? jobQuota.can_create ?? (writable && !isAtJobLimit))
    : writable;

  return (
    <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-2.5 min-w-0">
        <h1 className="text-[22px] sm:text-[26px] font-medium font-display text-[#111111] tracking-[-0.03em] leading-[1.15]">
          <span className="text-[#6b6b6b] font-normal">{title.prefix}</span>
          {title.emphasis}
        </h1>
        {roleKey === "viewer" && !isSuspended && (
          <Badge variant="neutral" dot>
            Read-only
          </Badge>
        )}
        {hasQuota && !isSuspended && (
          <Badge
            variant={isAtJobLimit ? "warning" : "neutral"}
            dot={isAtJobLimit}
            className="tabular-nums"
          >
            {usedJobs} / {maxJobs} jobs
          </Badge>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2.5 shrink-0">
        <Button
          as={Link}
          to={secondaryTo}
          variant="secondary"
          size="sm"
          className="min-h-9 rounded-full! border-[#e2e2dc]! bg-white! hover:bg-[#f7f7f5]! text-[#111111]! font-medium px-4 shadow-none!"
        >
          {(roleKey === "owner" || roleKey === "admin") && (
            <LuUsers className="h-3.5 w-3.5 text-[#595959]" aria-hidden="true" />
          )}
          {secondaryLabel}
        </Button>
        {writable && (
          canCreateJob ? (
            <div className="kd-glow-wrap">
              <Button
                as={Link}
                to="/jobs/new"
                variant="primary"
                size="sm"
                className="min-h-9 rounded-full! bg-[#111111]! hover:bg-black! hover:-translate-y-px border-transparent! text-white! font-medium px-4 shadow-none!"
              >
                <LuPlus className="h-3.5 w-3.5" aria-hidden="true" />
                New job
              </Button>
            </div>
          ) : (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled
              title={`Job description limit reached (${usedJobs}/${maxJobs}). Delete an existing job to create a new one.`}
              className="min-h-9 rounded-full! px-4"
            >
              Job limit reached ({usedJobs}/{maxJobs})
            </Button>
          )
        )}
      </div>
    </section>
  );
}
