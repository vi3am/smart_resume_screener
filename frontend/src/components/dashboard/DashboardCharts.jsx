import { Link } from "react-router-dom";
import {
  LuArrowRight,
  LuBriefcaseBusiness,
  LuCrown,
  LuEye,
  LuShieldCheck,
  LuUserCheck,
} from "react-icons/lu";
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
      className="surface-card rounded-[16px] p-4 sm:p-5 flex flex-col justify-between gap-3.5"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <h2 className="text-sm font-semibold text-ink truncate">{title}</h2>
          <div className="hidden sm:flex items-center gap-3 text-[11px] text-ink-muted ml-2">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#111111]" aria-hidden="true" />
              Peak
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#52524e]" aria-hidden="true" />
              Active
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#d8d8d2]" aria-hidden="true" />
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
            <LuArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </div>

      {sample.length === 0 ? (
        <div className="h-40 rounded-2xl bg-[#f7f7f5] border border-dashed border-line flex flex-col items-center justify-center gap-2 text-xs text-ink-muted">
          <LuBriefcaseBusiness className="h-4 w-4" aria-hidden="true" />
          <span>No job data yet</span>
        </div>
      ) : (
        <div className="relative pt-6">
          <div className="grid grid-cols-[24px_1fr] gap-2 items-end">
            {/* Y-axis ticks */}
            <div className="h-36 flex flex-col justify-between text-[10px] font-mono text-ink-muted tabular-nums pb-0.5">
              <span>{maxCount}</span>
              <span>{Math.round(maxCount / 2)}</span>
              <span>0</span>
            </div>

            {/* Bars + dotted guide grid */}
            <div
              className={`relative h-36 flex items-end gap-2 sm:gap-3 px-1 ${
                sample.length <= 4 ? "justify-around" : "justify-between"
              }`}
            >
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
                  ? "bg-[#d8d8d2]"
                  : isPeak
                    ? "bg-[#111111]"
                    : "bg-[#52524e] group-hover:bg-[#111111]";

                return (
                  <Link
                    key={job.id}
                    to={`/jobs/${job.id}`}
                    title={`${job.title}: ${count} ${count === 1 ? "skill" : "skills"}`}
                    aria-label={`${job.title}: ${count} ${count === 1 ? "required skill" : "required skills"}`}
                    className="group relative z-10 flex-1 max-w-[72px] flex items-end justify-center h-full min-w-0 rounded-[10px] hover:bg-[#f7f7f5] transition-colors px-1"
                  >
                    {isPeak && (
                      <div className="pointer-events-none absolute -top-6.5 left-1/2 -translate-x-1/2 flex flex-col items-center">
                        <span className="rounded-lg border border-[#e6e6e1] bg-white text-[#111111] px-2 py-0.5 text-[11px] font-semibold tabular-nums shadow-xs whitespace-nowrap">
                          {count}
                        </span>
                      </div>
                    )}
                    <span
                      className={`w-4 sm:w-5 rounded-t-md transition-all duration-200 ${barColor}`}
                      style={{ height: `${heightPct}%` }}
                    />
                  </Link>
                );
              })}
            </div>
          </div>

          {/* X-axis job title labels */}
          <div className="grid grid-cols-[24px_1fr] gap-2 mt-2">
            <span aria-hidden="true" />
            <div
              className={`flex items-center gap-2 sm:gap-3 px-1 ${
                sample.length <= 4 ? "justify-around" : "justify-between"
              }`}
            >
              {sample.map((job) => (
                <span
                  key={job.id}
                  className="flex-1 max-w-[72px] text-center text-[11px] font-medium text-ink-muted truncate"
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
      className="surface-card rounded-[16px] p-4 sm:p-5 flex flex-col justify-between gap-3.5"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-ink truncate">{title}</h2>
        {actionTo && (
          <Link
            to={actionTo}
            className="inline-flex items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink transition-colors shrink-0"
          >
            <span>{actionLabel}</span>
            <LuArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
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
                stroke="#f0f0ec"
                strokeWidth="13"
              />
              {activePct > 0 && (
                <circle
                  cx="56"
                  cy="56"
                  r={radius}
                  fill="none"
                  stroke="#111111"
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
                <span className="h-2.5 w-2.5 rounded-full bg-[#d8d8d2]" aria-hidden="true" />
                Archived
              </span>
              <span className="font-semibold text-ink tabular-nums">{archivedCount}</span>
            </li>
            <li className="flex items-center justify-between gap-4 pt-1.5 border-t border-line">
              <span className="text-ink-muted">Total</span>
              <span className="font-semibold text-ink tabular-nums">{total}</span>
            </li>
          </ul>
        </div>

        {topEducations.length > 0 && (
          <div className="space-y-1.5 min-w-[145px] sm:border-l sm:border-[#ededeb] sm:pl-5">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
              Education
            </p>
            <div className="flex flex-wrap sm:flex-col gap-1.5">
              {topEducations.map(([level, count]) => (
                <div
                  key={level}
                  className="inline-flex items-center justify-between gap-3 rounded-full bg-[#f7f7f5] border border-[#e6e6e1] px-2.5 py-1 text-[11px]"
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
    { key: "owner", label: "Owner", icon: LuCrown, count: counts.owner, barClass: "bg-[#111111]" },
    { key: "admin", label: "Admin", icon: LuShieldCheck, count: counts.admin, barClass: "bg-[#3a3a3a]" },
    { key: "recruiter", label: "Recruiter", icon: LuUserCheck, count: counts.recruiter, barClass: "bg-[#6b6b6b]" },
    { key: "viewer", label: "Viewer", icon: LuEye, count: counts.viewer, barClass: "bg-[#c4c4be]" },
  ];

  return (
    <ul className="space-y-2.5">
      {rows.map((row) => {
        const Icon = row.icon;
        const widthPct = row.count === 0 ? 0 : Math.max(10, Math.round((row.count / maxVal) * 100));
        return (
          <li key={row.key} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="inline-flex items-center gap-1.5 font-medium text-ink-secondary">
                <Icon className="h-3.5 w-3.5 text-[#6b6b6b]" aria-hidden="true" />
                <span>{row.label}</span>
              </span>
              <span className="font-semibold text-ink tabular-nums">{row.count}</span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-[#f2f2ee] overflow-hidden">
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
      className="surface-card rounded-[16px] p-4 sm:p-5 flex flex-col justify-start gap-3"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <h2 className="text-sm font-semibold text-ink truncate">{title}</h2>
          {count !== null && (
            <span className="rounded-full bg-[#f2f2ee] border border-[#e6e6e1] px-2 py-0.5 text-[11px] font-semibold text-ink-secondary tabular-nums">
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
            <LuArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        )}
      </div>

      {loading ? (
        <div className="space-y-2">
          {[0, 1, 2].map((idx) => (
            <Skeleton key={idx} className="h-9 w-full rounded-xl" label={idx === 0 ? `Loading ${title}` : undefined} />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl bg-[#f7f7f5] border border-dashed border-line py-6 px-4 text-center text-xs text-ink-muted">
          {emptyTitle}
        </div>
      ) : (
        <ul className="space-y-2">
          {items.map((item) => {
            const monogram =
              typeof item.monogram === "string" && item.monogram.trim()
                ? item.monogram.trim().charAt(0).toUpperCase()
                : "•";

            const rowInner = (
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className="h-7.5 w-7.5 rounded-full bg-white border border-[#e6e6e1] text-[#111111] font-display text-xs font-semibold flex items-center justify-center shrink-0"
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
                    <span className="inline-flex items-center gap-1 rounded-full bg-white border border-[#e6e6e1] text-[#111111] group-hover:bg-[#111111] group-hover:border-[#111111] group-hover:text-white px-2.5 py-1 text-[11px] font-medium transition-colors">
                      {item.ctaLabel}
                      <LuArrowRight className="h-3 w-3" aria-hidden="true" />
                    </span>
                  )}
                </div>
              </div>
            );

            return (
              <li
                key={item.key}
                className="rounded-[10px] bg-[#f7f7f5] hover:bg-[#f0f0ec] px-3 py-2 transition-colors"
              >
                {item.to ? (
                  <Link to={item.to} className="group block">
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
