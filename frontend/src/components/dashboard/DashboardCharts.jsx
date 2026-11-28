import { Link } from "react-router-dom";
import { FiArrowRight, FiBriefcase } from "react-icons/fi";
import { formatJobEducationLabel } from "../../utils/jobDomain.js";
import { summarizeMembersByRole } from "../../utils/roleExperience.js";
import Badge from "../ui/Badge.jsx";
import RoleBadge from "../ui/RoleBadge.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function shortLabel(text, max = 9) {
  if (typeof text !== "string" || !text.trim()) return "Job";
  const trimmed = text.trim();
  return trimmed.length > max ? `${trimmed.slice(0, max - 1)}…` : trimmed;
}

export function JobSkillsBarChart({
  jobs = [],
  title = "Skill coverage",
  actionTo = "/jobs",
  actionLabel = "View all",
}) {
  const sample = Array.isArray(jobs) ? jobs.slice(0, 8) : [];
  const counts = sample.map((job) =>
    Array.isArray(job?.required_skills) ? job.required_skills.length : 0,
  );
  const maxCount = Math.max(1, ...counts);
  const peakIndex = counts.length > 0 ? counts.indexOf(Math.max(...counts)) : -1;

  return (
    <section
      aria-label={title}
      className="surface-card rounded-[24px] p-5 sm:p-6 flex flex-col justify-between gap-4"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <h2 className="text-sm font-semibold text-ink truncate">{title}</h2>
          <div className="hidden sm:flex items-center gap-3 text-[11px] text-ink-muted ml-2">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#059669]" aria-hidden="true" />
              Peak
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#111111]" aria-hidden="true" />
              Active
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#d4d7dd]" aria-hidden="true" />
              Archived
            </span>
          </div>
        </div>

        {actionTo && (
          <Link
            to={actionTo}
            className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink transition-colors shrink-0"
          >
            <span>{actionLabel}</span>
            <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </div>

      {sample.length === 0 ? (
        <div className="h-44 rounded-2xl bg-surface-subtle/50 border border-dashed border-line flex flex-col items-center justify-center gap-2 text-xs text-ink-muted">
          <FiBriefcase className="h-4 w-4" aria-hidden="true" />
          <span>No job data yet</span>
        </div>
      ) : (
        <div className="relative pt-6">
          <div className="grid grid-cols-[24px_1fr] gap-2 items-end">
            {/* Y-axis ticks */}
            <div className="h-36 flex flex-col justify-between text-[10px] font-mono text-ink-muted tabular-nums pb-1">
              <span>{maxCount}</span>
              <span>{Math.round(maxCount / 2)}</span>
              <span>0</span>
            </div>

            {/* Bars + dotted guide grid */}
            <div className="relative h-36 flex items-end justify-between gap-2 sm:gap-3 px-1">
              <div
                className="pointer-events-none absolute inset-0 flex flex-col justify-between"
                aria-hidden="true"
              >
                <div className="border-b border-dotted border-line" />
                <div className="border-b border-dotted border-line" />
                <div className="border-b border-line" />
              </div>

              {sample.map((job, idx) => {
                const count = counts[idx];
                const heightPct = count === 0 ? 8 : Math.max(14, Math.round((count / maxCount) * 100));
                const isPeak = idx === peakIndex && count > 0;
                const barColor = job.is_archived
                  ? "bg-[#d4d7dd]"
                  : isPeak
                    ? "bg-[#059669]"
                    : "bg-[#111111]";

                return (
                  <Link
                    key={job.id}
                    to={`/jobs/${job.id}`}
                    title={`${job.title}: ${count} ${count === 1 ? "skill" : "skills"}`}
                    aria-label={`${job.title}: ${count} ${count === 1 ? "required skill" : "required skills"}`}
                    className="group relative z-10 flex-1 flex flex-col items-center justify-end h-full min-w-0"
                  >
                    {isPeak && (
                      <div className="mb-1.5 flex flex-col items-center">
                        <span className="rounded-full bg-[#111111] text-white px-2.5 py-0.5 text-[10px] font-semibold tabular-nums shadow-xs whitespace-nowrap">
                          {count}
                        </span>
                        <span className="mt-1 h-1.5 w-1.5 rounded-full bg-[#059669]" aria-hidden="true" />
                      </div>
                    )}
                    <div className="w-full flex items-end justify-center flex-1 min-h-0">
                      <span
                        className={`w-2.5 sm:w-3 rounded-full transition-all duration-200 group-hover:opacity-80 ${barColor}`}
                        style={{ height: `${heightPct}%` }}
                      />
                    </div>
                  </Link>
                );
              })}
            </div>
          </div>

          {/* X-axis job title labels */}
          <div className="grid grid-cols-[24px_1fr] gap-2 mt-2">
            <span aria-hidden="true" />
            <div className="flex items-center justify-between gap-2 sm:gap-3 px-1">
              {sample.map((job) => (
                <span
                  key={job.id}
                  className="flex-1 text-center text-[10px] font-medium text-ink-muted truncate"
                >
                  {shortLabel(job.title, 8)}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

export function PipelineDonutChart({
  jobs = [],
  title = "Pipeline status",
  actionTo = "/jobs",
  actionLabel = "All jobs",
}) {
  const list = Array.isArray(jobs) ? jobs : [];
  const total = list.length;
  const activeCount = list.filter((job) => job && !job.is_archived).length;
  const archivedCount = total - activeCount;
  const activePct = total > 0 ? Math.round((activeCount / total) * 100) : 0;

  const eduCounts = new Map();
  for (const job of list) {
    if (!job?.min_education_level) continue;
    eduCounts.set(
      job.min_education_level,
      (eduCounts.get(job.min_education_level) ?? 0) + 1,
    );
  }
  const topEducations = Array.from(eduCounts.entries()).slice(0, 3);

  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  const activeStroke = (activePct / 100) * circumference;

  return (
    <section
      aria-label={title}
      className="surface-card rounded-[24px] p-5 sm:p-6 flex flex-col justify-between gap-4"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-ink truncate">{title}</h2>
        {actionTo && (
          <Link
            to={actionTo}
            className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink transition-colors shrink-0"
          >
            <span>{actionLabel}</span>
            <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-5">
        <div className="flex items-center gap-5">
          <div className="relative h-28 w-28 shrink-0">
            <svg viewBox="0 0 112 112" className="h-full w-full -rotate-90" aria-hidden="true">
              <circle
                cx="56"
                cy="56"
                r={radius}
                fill="none"
                stroke="#eef0f2"
                strokeWidth="13"
              />
              {activePct > 0 && (
                <circle
                  cx="56"
                  cy="56"
                  r={radius}
                  fill="none"
                  stroke="#059669"
                  strokeWidth="13"
                  strokeLinecap="round"
                  strokeDasharray={`${activeStroke} ${circumference}`}
                />
              )}
            </svg>
            <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
              <span className="font-display text-xl font-semibold text-ink tabular-nums leading-none">
                {activePct}%
              </span>
              <span className="text-[10px] font-medium text-ink-muted mt-1">
                Active
              </span>
            </div>
          </div>

          <ul className="space-y-2 text-xs">
            <li className="flex items-center justify-between gap-4">
              <span className="inline-flex items-center gap-2 text-ink-secondary">
                <span className="h-2.5 w-2.5 rounded-full bg-[#059669]" aria-hidden="true" />
                Active
              </span>
              <span className="font-semibold text-ink tabular-nums">{activeCount}</span>
            </li>
            <li className="flex items-center justify-between gap-4">
              <span className="inline-flex items-center gap-2 text-ink-secondary">
                <span className="h-2.5 w-2.5 rounded-full bg-[#e6e6e1]" aria-hidden="true" />
                Archived
              </span>
              <span className="font-semibold text-ink tabular-nums">{archivedCount}</span>
            </li>
            <li className="flex items-center justify-between gap-4 pt-1 border-t border-line">
              <span className="text-ink-muted">Total</span>
              <span className="font-semibold text-ink tabular-nums">{total}</span>
            </li>
          </ul>
        </div>

        {topEducations.length > 0 && (
          <div className="space-y-1.5 min-w-[140px]">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
              Education
            </p>
            <div className="flex flex-wrap sm:flex-col gap-1.5">
              {topEducations.map(([level, count]) => (
                <div
                  key={level}
                  className="inline-flex items-center justify-between gap-3 rounded-full bg-surface-subtle border border-line px-2.5 py-1 text-[11px]"
                >
                  <span className="text-ink-secondary truncate">
                    {formatJobEducationLabel(level)}
                  </span>
                  <span className="font-semibold text-ink tabular-nums">{count}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export function RoleBreakdownBars({ members = [], loading = false }) {
  if (loading) {
    return (
      <div className="space-y-2.5">
        {[0, 1, 2, 3].map((idx) => (
          <Skeleton key={idx} className="h-5 w-full" label={idx === 0 ? "Loading team breakdown" : undefined} />
        ))}
      </div>
    );
  }

  const counts = summarizeMembersByRole(members);
  const maxVal = Math.max(1, counts.owner, counts.admin, counts.recruiter, counts.viewer);
  const rows = [
    { key: "owner", label: "Owner", count: counts.owner, barClass: "bg-[#111111]" },
    { key: "admin", label: "Admin", count: counts.admin, barClass: "bg-[#52524e]" },
    { key: "recruiter", label: "Recruiter", count: counts.recruiter, barClass: "bg-[#059669]" },
    { key: "viewer", label: "Viewer", count: counts.viewer, barClass: "bg-[#a3a39e]" },
  ];

  return (
    <ul className="space-y-2.5">
      {rows.map((row) => {
        const widthPct = row.count === 0 ? 0 : Math.max(10, Math.round((row.count / maxVal) * 100));
        return (
          <li key={row.key} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-ink-secondary">{row.label}</span>
              <span className="font-semibold text-ink tabular-nums">{row.count}</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-surface-subtle overflow-hidden">
              <div
                className={`h-full rounded-full transition-[width] duration-300 ${row.barClass}`}
                style={{ width: `${widthPct}%` }}
              />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function CompactListCard({
  title,
  count = null,
  badge = null,
  actionTo,
  actionLabel = "View all",
  items = [],
  emptyTitle = "Nothing here yet",
  loading = false,
}) {
  return (
    <section
      aria-label={title}
      className="surface-card rounded-[24px] p-5 sm:p-6 flex flex-col justify-between gap-3.5"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <h2 className="text-sm font-semibold text-ink truncate">{title}</h2>
          {count !== null && (
            <span className="rounded-full bg-surface-subtle border border-line px-2 py-0.5 text-[11px] font-semibold text-ink-secondary tabular-nums">
              {count}
            </span>
          )}
          {badge && (
            <Badge variant="neutral" className="text-[10px]">
              {badge}
            </Badge>
          )}
        </div>

        {actionTo && (
          <Link
            to={actionTo}
            className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink transition-colors shrink-0"
          >
            <span>{actionLabel}</span>
            <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </div>

      {loading ? (
        <div className="space-y-2.5">
          {[0, 1, 2].map((idx) => (
            <Skeleton key={idx} className="h-10 w-full rounded-xl" label={idx === 0 ? `Loading ${title}` : undefined} />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl bg-surface-subtle/50 border border-dashed border-line py-7 px-4 text-center text-xs text-ink-muted">
          {emptyTitle}
        </div>
      ) : (
        <ul className="divide-y divide-line">
          {items.map((item) => {
            const monogram =
              typeof item.monogram === "string" && item.monogram.trim()
                ? item.monogram.trim().charAt(0).toUpperCase()
                : "•";

            const rowInner = (
              <div className="flex items-center justify-between gap-3 py-2.5">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className="h-9 w-9 rounded-full bg-[#f4f5f6] border border-line text-[#111111] font-display text-xs font-semibold flex items-center justify-center shrink-0"
                    aria-hidden="true"
                  >
                    {monogram}
                  </span>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-ink truncate">{item.title}</p>
                    {item.meta && (
                      <p className="text-[11px] text-ink-muted truncate">{item.meta}</p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {item.roleKey ? (
                    <RoleBadge role={item.roleKey} size="xs" showIcon={false} />
                  ) : item.badgeText ? (
                    <Badge variant={item.badgeVariant ?? "neutral"} className="text-[11px]">
                      {item.badgeText}
                    </Badge>
                  ) : null}
                  {item.ctaLabel && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-[#f4f5f6] text-[#111111] group-hover:bg-[#111111] group-hover:text-white px-3 py-1 text-[11px] font-medium transition-colors">
                      {item.ctaLabel}
                      <FiArrowRight className="h-3 w-3" aria-hidden="true" />
                    </span>
                  )}
                </div>
              </div>
            );

            return (
              <li key={item.key}>
                {item.to ? (
                  <Link
                    to={item.to}
                    className="group block rounded-xl px-2 -mx-2 hover:bg-surface-hover transition-colors"
                  >
                    {rowInner}
                  </Link>
                ) : (
                  rowInner
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
