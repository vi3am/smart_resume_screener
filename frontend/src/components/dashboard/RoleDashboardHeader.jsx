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
}) {
  const roleKey = normalizeRoleKey(role) ?? "viewer";
  const title = HEADER_TITLES[roleKey] ?? HEADER_TITLES.viewer;
  const secondaryTo = roleKey === "owner" || roleKey === "admin" ? "/organization" : "/jobs";
  const secondaryLabel =
    roleKey === "owner" || roleKey === "admin" ? "Team" : "All jobs";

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
        )}
      </div>
    </section>
  );
}
