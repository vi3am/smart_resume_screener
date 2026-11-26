import { FiEdit2, FiLock, FiRefreshCw, FiTrash2, FiUsers } from "react-icons/fi";
import {
  canChangeMemberRole,
  canRemoveMember,
  formatOrganizationDate,
  normalizeOrganizationRole,
  sortOrganizationMembers,
} from "../../utils/organizationDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import RoleBadge from "../ui/RoleBadge.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function getMemberInitials(member) {
  const source = member?.full_name?.trim() || member?.email?.trim() || "M";
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

function MemberActionButtons({
  member,
  orgContext,
  onRequestChangeRole,
  onRequestRemoveMember,
  compact = false,
}) {
  const allowRoleChange = canChangeMemberRole(orgContext, member);
  const allowRemove = canRemoveMember(orgContext, member);
  const actorRole = normalizeOrganizationRole(
    orgContext?.activeRole ?? orgContext?.activeOrganization?.role,
  );
  const targetRole = normalizeOrganizationRole(member?.role);

  if (!allowRoleChange && !allowRemove) {
    if (
      actorRole === "admin"
      && !member?.is_self
      && (targetRole === "owner" || targetRole === "admin")
    ) {
      return (
        <div className={`flex items-center gap-1.5 text-xs text-ink-muted ${compact ? "pt-1" : "justify-end"}`}>
          <FiLock className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>Protected</span>
        </div>
      );
    }
    return null;
  }

  const displayName = member.full_name?.trim() || member.email;

  return (
    <div className={`flex flex-wrap items-center gap-2 ${compact ? "pt-1" : "justify-end"}`}>
      {allowRoleChange && (
        <Button
          type="button"
          variant="secondary"
          size="sm"
          aria-label={`Change role for ${displayName}`}
          onClick={() => onRequestChangeRole?.(member)}
        >
          <FiEdit2 className="h-3.5 w-3.5" aria-hidden="true" />
          Change role
        </Button>
      )}
      {allowRemove && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={`Remove ${displayName}`}
          onClick={() => onRequestRemoveMember?.(member)}
          className="text-danger-text hover:bg-danger-bg hover:text-danger-text"
        >
          <FiTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
          Remove
        </Button>
      )}
    </div>
  );
}

export default function MembersPanel({
  members = [],
  loading = false,
  error = "",
  orgContext,
  onRetry,
  onRefresh,
  onRequestChangeRole,
  onRequestRemoveMember,
}) {
  const orderedMembers = sortOrganizationMembers(members);
  const showActionsColumn = orderedMembers.some(
    (member) => canChangeMemberRole(orgContext, member) || canRemoveMember(orgContext, member),
  );

  return (
    <section className="surface-card overflow-hidden" aria-labelledby="org-members-heading">
      <div className="px-5 py-4 border-b border-line flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <h2 id="org-members-heading" className="text-base font-bold text-ink">
            Organization members
          </h2>
          {!loading && !error && (
            <span className="text-xs font-medium text-ink-muted tabular-nums">
              · {orderedMembers.length} {orderedMembers.length === 1 ? "member" : "members"}
            </span>
          )}
        </div>

        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={loading}
          onClick={() => onRefresh?.()}
        >
          <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      {loading && (
        <div className="p-5 space-y-3" role="status" aria-live="polite">
          {[0, 1, 2].map((idx) => (
            <div key={idx} className="flex items-center justify-between gap-4 py-1">
              <div className="space-y-2 flex-1 min-w-0">
                <Skeleton
                  className="h-4 w-44 max-w-full"
                  label={idx === 0 ? "Loading organization members" : undefined}
                />
                <Skeleton className="h-3 w-56 max-w-full" />
              </div>
              <Skeleton className="h-6 w-20 shrink-0" />
            </div>
          ))}
        </div>
      )}

      {!loading && error && (
        <div className="p-5">
          <GlobalNoticeBanner
            variant="error"
            title="Unable to load organization members"
            message={error}
            action={
              onRetry ? (
                <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
                  <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Retry
                </Button>
              ) : null
            }
          />
        </div>
      )}

      {!loading && !error && orderedMembers.length === 0 && (
        <div className="p-5">
          <EmptyState
            icon={FiUsers}
            title="No members returned"
            description="No organization members were returned for this workspace."
            className="border-0 shadow-none p-4"
          />
        </div>
      )}

      {!loading && !error && orderedMembers.length > 0 && (
        <>
          {/* Desktop table */}
          <div className="hidden md:block overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Member</th>
                  <th scope="col">Role</th>
                  <th scope="col">Joined</th>
                  {showActionsColumn && (
                    <th scope="col" className="text-right">
                      Actions
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {orderedMembers.map((member) => {
                  const hasName = Boolean(member.full_name?.trim());
                  return (
                    <tr key={member.id} className="hover:bg-surface-hover transition-colors">
                      <td className="min-w-0">
                        <div className="flex items-center gap-3 min-w-0">
                          <span
                            className="h-8 w-8 rounded-full bg-brand-soft border border-brand-border text-brand font-semibold text-xs flex items-center justify-center shrink-0"
                            aria-hidden="true"
                          >
                            {getMemberInitials(member)}
                          </span>
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-semibold text-ink break-words">
                                {hasName ? member.full_name.trim() : member.email}
                              </span>
                              {member.is_self && <Badge variant="neutral">You</Badge>}
                            </div>
                            <p className="text-xs text-ink-muted mt-0.5 break-all">
                              {hasName ? member.email : "Name not provided"}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td>
                        <RoleBadge role={member.role} size="xs" />
                      </td>
                      <td className="text-xs text-ink-secondary whitespace-nowrap tabular-nums">
                        {formatOrganizationDate(member.created_at)}
                      </td>
                      {showActionsColumn && (
                        <td>
                          <MemberActionButtons
                            member={member}
                            orgContext={orgContext}
                            onRequestChangeRole={onRequestChangeRole}
                            onRequestRemoveMember={onRequestRemoveMember}
                          />
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile cards (375px safe, zero horizontal overflow) */}
          <ul className="md:hidden divide-y divide-line">
            {orderedMembers.map((member) => {
              const hasName = Boolean(member.full_name?.trim());
              return (
                <li key={member.id} className="p-4 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <p className="text-sm font-semibold text-ink break-words">
                          {hasName ? member.full_name.trim() : member.email}
                        </p>
                        {member.is_self && <Badge variant="neutral">You</Badge>}
                      </div>
                      <p className="text-xs text-ink-muted mt-0.5 break-all">
                        {hasName ? member.email : "Name not provided"}
                      </p>
                    </div>
                    <RoleBadge role={member.role} size="xs" />
                  </div>

                  <p className="text-xs text-ink-muted">
                    Joined {formatOrganizationDate(member.created_at)}
                  </p>

                  <MemberActionButtons
                    member={member}
                    orgContext={orgContext}
                    onRequestChangeRole={onRequestChangeRole}
                    onRequestRemoveMember={onRequestRemoveMember}
                    compact
                  />
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
