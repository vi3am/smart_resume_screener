import { FiLogOut, FiRepeat } from "react-icons/fi";
import {
  canLeaveOrganization,
  canTransferOwnership,
  getEligibleOwnershipTransferTargets,
  normalizeOrganizationRole,
} from "../../utils/organizationDomain.js";
import Button from "../ui/Button.jsx";

export default function MembershipLifecycleSection({
  organizationName = "this organization",
  members = [],
  membersLoading = false,
  orgContext,
  onOpenTransferDialog,
  onOpenLeaveDialog,
}) {
  const role = normalizeOrganizationRole(
    orgContext?.activeRole ?? orgContext?.activeOrganization?.role,
  );
  const isOwner = role === "owner";
  const allowTransfer = canTransferOwnership(orgContext);
  const allowLeave = canLeaveOrganization(orgContext);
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
        <p className="text-xs text-ink-muted mt-0.5">
          Manage organization ownership handoff or leave this workspace.
        </p>
      </div>

      {isOwner && (
        <div className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="min-w-0 space-y-1">
            <h3 className="text-sm font-semibold text-ink">Transfer ownership</h3>
            <p className="text-xs text-ink-muted max-w-2xl leading-relaxed">
              Transfer Owner privileges for {organizationName} to another member.
              Your role will immediately transition to Admin.
            </p>
            {!membersLoading && transferTargets.length === 0 && (
              <p className="text-xs font-medium text-warning-text pt-0.5">
                Invite at least one other active member before transferring ownership.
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
          <p className="text-xs text-ink-muted max-w-2xl leading-relaxed">
            {isOwner
              ? "As the organization owner, you must transfer ownership to another member before leaving this organization."
              : `Remove your membership from ${organizationName}. You will lose access to its job postings and candidate data unless re-invited.`}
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
    </section>
  );
}
