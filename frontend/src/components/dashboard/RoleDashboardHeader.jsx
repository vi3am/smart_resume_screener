import { Link } from "react-router-dom";
import { FiPlus, FiUsers } from "react-icons/fi";
import { normalizeRoleKey } from "../../utils/roleExperience.js";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import RoleBadge from "../ui/RoleBadge.jsx";

const HEADER_TITLES = {
  owner: { prefix: "Workspace ", emphasis: "Governance." },
  admin: { prefix: "Hiring ", emphasis: "Operations." },
  recruiter: { prefix: "Screening ", emphasis: "Workbench." },
  viewer: { prefix: "Candidate ", emphasis: "Review." },
};

export default function RoleDashboardHeader({
  role,
  activeOrganization,
  writable = false,
  isSuspended = false,
}) {
  const roleKey = normalizeRoleKey(role) ?? "viewer";
  const title = HEADER_TITLES[roleKey] ?? HEADER_TITLES.viewer;
  const secondaryTo = roleKey === "owner" || roleKey === "admin" ? "/organization" : "/jobs";
  const secondaryLabel =
    roleKey === "owner" || roleKey === "admin" ? "Team" : "All jobs";

  return (
    <section className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div className="flex flex-wrap items-center gap-2.5 min-w-0">
        <h1 className="text-2xl sm:text-[28px] font-medium font-display text-ink tracking-[-0.035em]">
          <span className="text-ink-muted font-normal">{title.prefix}</span>
          {title.emphasis}
        </h1>
        {activeOrganization && (
          <span className="text-xs font-medium text-ink-muted truncate max-w-[180px]">
            · {activeOrganization.name}
          </span>
        )}
        <RoleBadge role={roleKey} size="sm" />
        {roleKey === "viewer" && !isSuspended && (
          <Badge variant="neutral" dot>
            Read-only
          </Badge>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 shrink-0">
        <Button as={Link} to={secondaryTo} variant="secondary" size="sm">
          {(roleKey === "owner" || roleKey === "admin") && (
            <FiUsers className="h-3.5 w-3.5" aria-hidden="true" />
          )}
          {secondaryLabel}
        </Button>
        {writable && (
          <Button as={Link} to="/jobs/new" variant="primary" size="sm">
            <FiPlus className="h-3.5 w-3.5" aria-hidden="true" />
            New job
          </Button>
        )}
      </div>
    </section>
  );
}
