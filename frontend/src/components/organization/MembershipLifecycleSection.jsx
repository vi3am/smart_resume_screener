import { FiLogOut, FiRepeat, FiTrash2 } from "react-icons/fi";
import {
  canDeleteOrganization,
  canLeaveOrganization,
  canTransferOwnership,
  getEligibleOwnershipTransferTargets,
  normalizeOrganizationRole,
} from "../../utils/organizationDomain.js";
import Button from "../ui/Button.jsx";
import RoleBadge from "../ui/RoleBadge.jsx";

export default function MembershipLifecycleSection({
  organizationName = "this organization",
  members = [],
  membersLoading = false,
  orgContext,
  onOpenTransferDialog,
  onOpenLeaveDialog,
  onOpenDeleteDialog,
}) {
  const role = normalizeOrganizationRole(
    orgContext?.activeRole ?? orgContext?.activeOrganization?.role,
  );
  const isOwner = role === "owner";
  const allowTransfer = canTransferOwnership(orgContext);
  const allowLeave = canLeaveOrganization(orgContext);
  const allowDelete = canDeleteOrganization(orgContext);
  const transferTargets = getEligibleOwnershipTransferTargets(members, orgContext);

  return (
    <section
      className="surface-card divide-y divide-line overflow-hidden"
      aria-labelledby="org-lifecycle-heading"
    >
      <div className="px-5 py-4 border-b border-line">
        <h2 id="org-lifecycle-heading" className="text-base font-bold text-ink">
          Ownership &amp; membership
        </h2>
      </div>

      {isOwner && (
        <div className="p-5 border-l-4 border-l-role-owner-border bg-role-owner-soft/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-ink">Transfer ownership</h3>
              <RoleBadge role="owner" size="xs" soft labelOverride="Owner action" />
            </div>
            <p className="text-xs text-ink-muted max-w-2xl">
              Assign a new Owner (your role transitions to Admin).
            </p>
            {!membersLoading && transferTargets.length === 0 && (
              <p className="text-xs font-medium text-warning-text pt-0.5">
                Invite another active member first.
              </p>
            )}
          </div>
          <Button
            type="button"
            variant="secondary"
            disabled={!allowTransfer || membersLoading || transferTargets.length === 0}
            onClick={() => onOpenTransferDialog?.()}
            className="shrink-0"
          >
            <FiRepeat className="h-4 w-4" aria-hidden="true" />
            Transfer ownership
          </Button>
        </div>
      )}

      <div className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <h3 className="text-sm font-semibold text-ink">Leave organization</h3>
          <p className="text-xs text-ink-muted max-w-2xl">
            {isOwner
              ? "Transfer ownership before leaving."
              : `Remove your membership from ${organizationName}.`}
          </p>
        </div>

        {isOwner ? (
          <Button
            type="button"
            variant="secondary"
            disabled
            aria-disabled="true"
            className="shrink-0"
          >
            <FiLogOut className="h-4 w-4" aria-hidden="true" />
            Transfer ownership first
          </Button>
        ) : (
          <Button
            type="button"
            variant="danger"
            disabled={!allowLeave}
            onClick={() => onOpenLeaveDialog?.()}
            className="shrink-0"
          >
            <FiLogOut className="h-4 w-4" aria-hidden="true" />
            Leave organization
          </Button>
        )}
      </div>

      {isOwner && (
        <div className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-ink">Delete organization</h3>
              <RoleBadge role="owner" size="xs" soft labelOverride="Owner action" />
            </div>
            <p className="text-xs text-ink-muted max-w-2xl">
              Permanently delete {organizationName} and all of its jobs, resumes, scores, invitations, and memberships.
            </p>
          </div>
          <Button
            type="button"
            variant="danger"
            disabled={!allowDelete}
            onClick={() => onOpenDeleteDialog?.()}
            className="shrink-0"
          >
            <FiTrash2 className="h-4 w-4" aria-hidden="true" />
            Delete organization
          </Button>
        </div>
      )}
    </section>
  );
}
