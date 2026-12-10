import { useState } from "react";
import { toast } from "sonner";
import {
  FiCopy,
  FiEye,
  FiEyeOff,
  FiLink,
  FiMail,
  FiPlus,
  FiRefreshCw,
  FiX,
} from "react-icons/fi";
import {
  buildInvitationAcceptLink,
  canRevokeInvitation,
  formatOrganizationDateTime,
  getInvitableRoles,
} from "../../utils/organizationDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import RoleBadge from "../ui/RoleBadge.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function OneTimeTokenNotice({
  createdInvitation,
  acceptOrigin,
  onDismiss,
}) {
  const [revealToken, setRevealToken] = useState(false);
  const [copyFeedback, setCopyFeedback] = useState("");

  if (!createdInvitation?.token) return null;

  const token = createdInvitation.token;
  const inviteLink = buildInvitationAcceptLink(token, acceptOrigin);
  const maskedToken = `${token.slice(0, 4)}${"•".repeat(16)}${token.slice(-4)}`;

  async function handleCopy(value, label) {
    if (!value) return;
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value);
        toast.success(`${label} copied to clipboard.`);
        setCopyFeedback(`${label} copied to clipboard.`);
      } else {
        setCopyFeedback(`Clipboard access is unavailable here. Reveal and copy the ${label.toLowerCase()} manually.`);
      }
    } catch {
      setCopyFeedback(`Could not copy ${label.toLowerCase()} automatically. Reveal and copy it manually.`);
    }
  }

  return (
    <div
      className="mx-5 mt-5 rounded-lg border border-brand-border bg-brand-soft p-4 space-y-3"
      role="region"
      aria-label="One-time invitation token"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <p className="text-sm font-bold text-ink">
            Invitation created for{" "}
            <span className="break-all">{createdInvitation.email}</span>
          </p>
          <p className="text-xs text-ink-secondary leading-relaxed">
            This one-time invitation token is shown only now and cannot be
            retrieved again after you dismiss this notice or leave this page.
            Share it securely with the invitee.
          </p>
        </div>
        <button
          type="button"
          onClick={() => onDismiss?.()}
          aria-label="Dismiss one-time invitation token"
          className="min-h-10 min-w-10 -mr-1.5 -mt-1.5 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface transition-colors shrink-0"
        >
          <FiX className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs text-ink-secondary">
        <RoleBadge role={createdInvitation.role} size="xs" />
        <span>
          Expires {formatOrganizationDateTime(createdInvitation.expires_at)}
        </span>
        {createdInvitation.email_sent ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-success-bg border border-success-border px-2 py-0.5 text-[11px] font-medium text-success-text">
            <FiMail className="h-3 w-3" aria-hidden="true" />
            Invitation email sent
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full bg-surface border border-line px-2 py-0.5 text-[11px] font-medium text-ink-muted">
            Email not sent automatically — copy link below
          </span>
        )}
      </div>

      <div className="rounded-md border border-line bg-surface px-3 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <code className="font-mono text-xs text-ink break-all select-all">
          {revealToken ? token : maskedToken}
        </code>
        <button
          type="button"
          aria-pressed={revealToken}
          onClick={() => setRevealToken((prev) => !prev)}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-brand hover:text-brand-hover min-h-9 px-2 rounded-md shrink-0 self-start sm:self-center"
        >
          {revealToken ? (
            <>
              <FiEyeOff className="h-3.5 w-3.5" aria-hidden="true" />
              Hide token
            </>
          ) : (
            <>
              <FiEye className="h-3.5 w-3.5" aria-hidden="true" />
              Show token
            </>
          )}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="primary"
          size="sm"
          onClick={() => void handleCopy(token, "Token")}
        >
          <FiCopy className="h-3.5 w-3.5" aria-hidden="true" />
          Copy token
        </Button>

        {inviteLink && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => void handleCopy(inviteLink, "Invitation link")}
          >
            <FiLink className="h-3.5 w-3.5" aria-hidden="true" />
            Copy invite link
          </Button>
        )}

        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onDismiss?.()}
        >
          Done, hide token
        </Button>
      </div>

      {copyFeedback && (
        <p role="status" aria-live="polite" className="text-xs font-medium text-brand">
          {copyFeedback}
        </p>
      )}
    </div>
  );
}

export default function InvitationsPanel({
  invitations = [],
  loading = false,
  error = "",
  orgContext,
  createdInvitation = null,
  acceptOrigin = typeof window !== "undefined" ? window.location.origin : "",
  onDismissCreatedInvitation,
  onOpenInviteDialog,
  onRequestRevokeInvitation,
  onRefresh,
  onRetry,
}) {
  const invitableRoles = getInvitableRoles(orgContext);

  return (
    <section className="surface-card overflow-hidden" aria-labelledby="org-invitations-heading">
      <div className="px-5 py-4 border-b border-line flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <h2 id="org-invitations-heading" className="text-base font-bold text-ink">
            Pending invitations
          </h2>
          {!loading && !error && (
            <span className="text-xs font-medium text-ink-muted tabular-nums">
              · {invitations.length} pending
            </span>
          )}
          {invitableRoles.length > 0 && (
            <span className="rounded-full bg-surface-subtle border border-line px-2 py-0.5 text-[11px] font-medium text-ink-muted">
              {invitableRoles.includes("admin")
                ? "Admin · Recruiter · Viewer"
                : "Recruiter · Viewer"}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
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
          {invitableRoles.length > 0 && (
            <Button
              type="button"
              variant="primary"
              size="sm"
              onClick={() => onOpenInviteDialog?.()}
            >
              <FiPlus className="h-3.5 w-3.5" aria-hidden="true" />
              Invite member
            </Button>
          )}
        </div>
      </div>

      <OneTimeTokenNotice
        key={createdInvitation?.id || "empty"}
        createdInvitation={createdInvitation}
        acceptOrigin={acceptOrigin}
        onDismiss={onDismissCreatedInvitation}
      />

      {loading && (
        <div className="p-5 space-y-3" role="status" aria-live="polite">
          {[0, 1].map((idx) => (
            <div key={idx} className="flex items-center justify-between gap-4 py-1">
              <div className="space-y-2 flex-1 min-w-0">
                <Skeleton
                  className="h-4 w-52 max-w-full"
                  label={idx === 0 ? "Loading pending invitations" : undefined}
                />
                <Skeleton className="h-3 w-36 max-w-full" />
              </div>
              <Skeleton className="h-8 w-20 shrink-0" />
            </div>
          ))}
        </div>
      )}

      {!loading && error && (
        <div className="p-5">
          <GlobalNoticeBanner
            variant="error"
            title="Unable to load pending invitations"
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

      {!loading && !error && invitations.length === 0 && (
        <div className="p-5">
          <EmptyState
            icon={FiMail}
            title="No pending invitations"
            description="Invite teammates by email and share their one-time token or link so they can join this organization."
            action={
              invitableRoles.length > 0 ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => onOpenInviteDialog?.()}
                >
                  <FiPlus className="h-3.5 w-3.5" aria-hidden="true" />
                  Invite member
                </Button>
              ) : null
            }
            className="border-0 shadow-none p-4"
          />
        </div>
      )}

      {!loading && !error && invitations.length > 0 && (
        <>
          {/* Desktop table */}
          <div className="hidden md:block overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Invited email</th>
                  <th scope="col">Assigned role</th>
                  <th scope="col">Expires</th>
                  <th scope="col" className="text-right">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {invitations.map((invite) => {
                  const canRevoke = canRevokeInvitation(orgContext, invite);
                  return (
                    <tr key={invite.id} className="hover:bg-surface-hover transition-colors">
                      <td className="font-medium text-ink break-all">
                        {invite.email}
                      </td>
                      <td>
                        <RoleBadge role={invite.role} size="xs" />
                      </td>
                      <td className="text-xs text-ink-secondary whitespace-nowrap">
                        {formatOrganizationDateTime(invite.expires_at)}
                      </td>
                      <td className="text-right">
                        {canRevoke ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            aria-label={`Revoke invitation for ${invite.email}`}
                            onClick={() => onRequestRevokeInvitation?.(invite)}
                            className="text-danger-text hover:bg-danger-bg hover:text-danger-text"
                          >
                            Revoke
                          </Button>
                        ) : (
                          <span className="text-xs text-ink-muted">Owner only</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile cards */}
          <ul className="md:hidden divide-y divide-line">
            {invitations.map((invite) => {
              const canRevoke = canRevokeInvitation(orgContext, invite);
              return (
                <li key={invite.id} className="p-4 space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-sm font-semibold text-ink break-all min-w-0">
                      {invite.email}
                    </p>
                    <RoleBadge role={invite.role} size="xs" />
                  </div>
                  <p className="text-xs text-ink-muted">
                    Expires {formatOrganizationDateTime(invite.expires_at)}
                  </p>
                  <div className="pt-1">
                    {canRevoke ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        aria-label={`Revoke invitation for ${invite.email}`}
                        onClick={() => onRequestRevokeInvitation?.(invite)}
                        className="text-danger-text hover:bg-danger-bg hover:text-danger-text"
                      >
                        Revoke invitation
                      </Button>
                    ) : (
                      <span className="text-xs text-ink-muted">
                        Only the organization owner can revoke admin invitations.
                      </span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
