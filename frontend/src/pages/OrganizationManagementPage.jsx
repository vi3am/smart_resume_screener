import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import {
  LuBriefcaseBusiness,
  LuCrown,
  LuEye,
  LuShieldCheck,
} from "react-icons/lu";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import ChangeRoleDialog from "../components/organization/ChangeRoleDialog.jsx";
import DeleteOrganizationDialog from "../components/organization/DeleteOrganizationDialog.jsx";
import InvitationsPanel from "../components/organization/InvitationsPanel.jsx";
import InviteMemberDialog from "../components/organization/InviteMemberDialog.jsx";
import MembershipLifecycleSection from "../components/organization/MembershipLifecycleSection.jsx";
import MembersPanel from "../components/organization/MembersPanel.jsx";
import OrganizationSettingsSection from "../components/organization/OrganizationSettingsSection.jsx";
import TransferOwnershipDialog from "../components/organization/TransferOwnershipDialog.jsx";
import Badge from "../components/ui/Badge.jsx";
import ConfirmDialog from "../components/ui/ConfirmDialog.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import RoleBadge from "../components/ui/RoleBadge.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  canManageMembers,
  canViewInvitations,
  getRoleLabel,
} from "../utils/organizationDomain.js";
import {
  getRoleProfile,
  normalizeRoleKey,
  summarizeMembersByRole,
} from "../utils/roleExperience.js";
import {
  loadOrganizationManagementData,
  submitCreateInvitation,
  submitDeleteOrganization,
  submitLeaveOrganization,
  submitRemoveMember,
  submitRevokeInvitation,
  submitTransferOwnership,
  submitUpdateMemberRole,
  submitUpdateOrganization,
} from "../utils/organizationWorkflow.js";

const EMPTY_LIST = [];

export default function OrganizationManagementPage() {
  const { refreshUser } = useAuth();
  const orgContext = useOrganization();
  const {
    activeOrganization,
    activeOrganizationId,
    activeRole,
    isActiveOrgSuspended,
    clearOrganizationSelection,
    refreshOrganizations,
  } = orgContext;
  const navigate = useNavigate();

  const [reloadNonce, setReloadNonce] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${activeRole ?? "none"}:${isActiveOrgSuspended ? "suspended" : "active"}:${reloadNonce}`;

  const [dataState, setDataState] = useState({
    key: null,
    members: [],
    membersError: "",
    invitations: [],
    invitationsError: "",
  });

  // One-time invitation token kept strictly in component memory, scoped to org ID.
  const [ephemeralInvite, setEphemeralInvite] = useState(null);
  const [successNotice, setSuccessNotice] = useState("");

  const [inviteDialogOpen, setInviteDialogOpen] = useState(false);
  const [inviteSubmitting, setInviteSubmitting] = useState(false);
  const [inviteError, setInviteError] = useState("");

  const [revokeTarget, setRevokeTarget] = useState(null);
  const [revokeSubmitting, setRevokeSubmitting] = useState(false);
  const [revokeError, setRevokeError] = useState("");

  const [roleTargetMember, setRoleTargetMember] = useState(null);
  const [roleSubmitting, setRoleSubmitting] = useState(false);
  const [roleError, setRoleError] = useState("");

  const [removeTargetMember, setRemoveTargetMember] = useState(null);
  const [removeSubmitting, setRemoveSubmitting] = useState(false);
  const [removeError, setRemoveError] = useState("");

  const [transferDialogOpen, setTransferDialogOpen] = useState(false);
  const [transferSubmitting, setTransferSubmitting] = useState(false);
  const [transferError, setTransferError] = useState("");

  const [leaveDialogOpen, setLeaveDialogOpen] = useState(false);
  const [leaveSubmitting, setLeaveSubmitting] = useState(false);
  const [leaveError, setLeaveError] = useState("");

  const [renameSubmitting, setRenameSubmitting] = useState(false);
  const [renameError, setRenameError] = useState("");

  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleteSubmitting, setDeleteSubmitting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const showInvitationsSection = canViewInvitations(orgContext);
  const canManage = canManageMembers(orgContext);

  // Scoped snapshot for the active fetchKey; prevents stale state flash across org switches.
  const isCurrentKey = dataState.key === fetchKey;
  const loadingData = Boolean(activeOrganizationId) && !isCurrentKey;
  const members = isCurrentKey ? dataState.members : EMPTY_LIST;
  const membersError = isCurrentKey ? dataState.membersError : "";
  const invitations = isCurrentKey ? dataState.invitations : EMPTY_LIST;
  const invitationsError = isCurrentKey ? dataState.invitationsError : "";

  const activeCreatedInvitation =
    ephemeralInvite && ephemeralInvite.organizationId === activeOrganizationId
      ? ephemeralInvite.invitation
      : null;

  useEffect(() => {
    return () => {
      setEphemeralInvite(null);
    };
  }, []);

  useEffect(() => {
    if (!activeOrganizationId) return undefined;
    let cancelled = false;
    const snapshotContext = {
      activeOrganization: { id: activeOrganizationId, role: activeRole },
      activeRole,
      isActiveOrgSuspended,
    };

    loadOrganizationManagementData({
      organizationId: activeOrganizationId,
      orgContext: snapshotContext,
    }).then((result) => {
      if (cancelled) return;
      setDataState({
        key: fetchKey,
        members: result.members,
        membersError: result.membersError,
        invitations: result.invitations,
        invitationsError: result.invitationsError,
      });
    });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, activeRole, isActiveOrgSuspended, fetchKey]);

  const triggerReload = useCallback(() => {
    setReloadNonce((prev) => prev + 1);
  }, []);

  async function handleCreateInvitation({ email, role }) {
    setInviteSubmitting(true);
    setInviteError("");
    const result = await submitCreateInvitation({
      organizationId: activeOrganizationId,
      orgContext,
      email,
      role,
    });
    setInviteSubmitting(false);

    if (!result.ok) {
      setInviteError(result.errorMessage);
      return;
    }

    setInviteDialogOpen(false);
    setSuccessNotice(`Invitation created for ${result.createdInvitation?.email ?? email}.`);
    setEphemeralInvite(
      result.createdInvitation?.token
        ? { organizationId: activeOrganizationId, invitation: result.createdInvitation }
        : null,
    );
    setDataState((prev) => ({
      ...prev,
      key: fetchKey,
      invitations: result.invitations,
      invitationsError: result.invitationsError,
    }));
  }

  async function handleConfirmRevokeInvitation() {
    if (!revokeTarget) return;
    setRevokeSubmitting(true);
    setRevokeError("");
    const result = await submitRevokeInvitation({
      organizationId: activeOrganizationId,
      orgContext,
      invitation: revokeTarget,
    });
    setRevokeSubmitting(false);

    if (!result.ok) {
      setRevokeError(result.errorMessage);
      return;
    }

    const revokedEmail = revokeTarget.email;
    setRevokeTarget(null);
    const revokeMsg = `Revoked pending invitation for ${revokedEmail}.`;
    setSuccessNotice(revokeMsg);
    toast.success(revokeMsg);
    setDataState((prev) => ({
      ...prev,
      key: fetchKey,
      invitations: result.invitations,
      invitationsError: result.invitationsError,
    }));
  }

  async function handleConfirmChangeRole(nextRole) {
    if (!roleTargetMember) return;
    setRoleSubmitting(true);
    setRoleError("");
    const result = await submitUpdateMemberRole({
      organizationId: activeOrganizationId,
      orgContext,
      member: roleTargetMember,
      nextRole,
    });
    setRoleSubmitting(false);

    if (!result.ok) {
      setRoleError(result.errorMessage);
      return;
    }

    const targetLabel = roleTargetMember.full_name?.trim() || roleTargetMember.email;
    setRoleTargetMember(null);
    const roleMsg = `Updated ${targetLabel}'s role to ${getRoleLabel(nextRole)}.`;
    setSuccessNotice(roleMsg);
    toast.success(roleMsg);
    setDataState((prev) => ({
      ...prev,
      key: fetchKey,
      members: result.members,
      membersError: result.membersError,
    }));
  }

  async function handleConfirmRemoveMember() {
    if (!removeTargetMember) return;
    setRemoveSubmitting(true);
    setRemoveError("");
    const result = await submitRemoveMember({
      organizationId: activeOrganizationId,
      orgContext,
      member: removeTargetMember,
    });
    setRemoveSubmitting(false);

    if (!result.ok) {
      setRemoveError(result.errorMessage);
      return;
    }

    const removedLabel = removeTargetMember.full_name?.trim() || removeTargetMember.email;
    setRemoveTargetMember(null);
    const removeMsg = `Removed ${removedLabel} from ${activeOrganization?.name || "the organization"}.`;
    setSuccessNotice(removeMsg);
    toast.success(removeMsg);
    setDataState((prev) => ({
      ...prev,
      key: fetchKey,
      members: result.members,
      membersError: result.membersError,
    }));
  }

  async function handleConfirmTransferOwnership(targetMember) {
    setTransferSubmitting(true);
    setTransferError("");
    const result = await submitTransferOwnership({
      organizationId: activeOrganizationId,
      orgContext,
      targetMember,
      refreshOrganizations,
      reloadLists: false,
    });
    setTransferSubmitting(false);

    if (!result.ok) {
      setTransferError(result.errorMessage);
      return;
    }

    const newOwnerLabel = targetMember.full_name?.trim() || targetMember.email;
    setTransferDialogOpen(false);
    const transferMsg = `Ownership transferred to ${newOwnerLabel}. Your organization role is now Admin.`;
    setSuccessNotice(transferMsg);
    toast.success(transferMsg);
    triggerReload();
  }

  async function handleConfirmLeaveOrganization() {
    setLeaveSubmitting(true);
    setLeaveError("");
    const result = await submitLeaveOrganization({
      organizationId: activeOrganizationId,
      orgContext,
      clearOrganizationSelection,
      refreshUser,
    });
    setLeaveSubmitting(false);

    if (!result.ok) {
      setLeaveError(result.errorMessage);
      return;
    }

    setEphemeralInvite(null);
    setLeaveDialogOpen(false);
    navigate(result.destination, { replace: true });
  }

  async function handleUpdateOrganizationName(nextName) {
    setRenameSubmitting(true);
    setRenameError("");
    const result = await submitUpdateOrganization({
      organizationId: activeOrganizationId,
      currentName: activeOrganization?.name ?? "",
      nextName,
      orgContext,
      refreshOrganizations,
    });
    setRenameSubmitting(false);

    if (!result.ok) {
      setRenameError(result.errorMessage);
      return;
    }

    const updatedName = result.organization?.name ?? nextName;
    const renameMsg = `Organization renamed to ${updatedName}.`;
    setSuccessNotice(renameMsg);
    toast.success(renameMsg);
  }

  async function handleConfirmDeleteOrganization(confirmName) {
    setDeleteSubmitting(true);
    setDeleteError("");
    const result = await submitDeleteOrganization({
      organizationId: activeOrganizationId,
      organizationName: activeOrganization?.name ?? "",
      confirmName,
      orgContext,
      clearOrganizationSelection,
      refreshUser,
    });
    setDeleteSubmitting(false);

    if (!result.ok) {
      setDeleteError(result.errorMessage);
      return;
    }

    setEphemeralInvite(null);
    setDeleteDialogOpen(false);
    toast.success(`Deleted ${activeOrganization?.name || "organization"}.`);
    navigate(result.destination, { replace: true });
  }

  const orgDisplayName = activeOrganization?.name || "Organization management";
  const normalizedRole = normalizeRoleKey(activeRole ?? activeOrganization?.role) ?? "viewer";
  const roleProfile = getRoleProfile(normalizedRole);
  const roleCounts = summarizeMembersByRole(members);

  return (
    <div className="space-y-4">
      <PageHeader
        title={orgDisplayName}
        badge={
          <Badge variant={isActiveOrgSuspended ? "warning" : "success"} dot>
            {isActiveOrgSuspended ? "Suspended" : "Active"}
          </Badge>
        }
      />

      {canManage && !loadingData && !membersError && members.length > 0 && (
        <section
          aria-label="Role distribution summary"
          className="surface-card rounded-[16px] overflow-hidden"
        >
          <dl className="px-5 py-3 grid grid-cols-2 sm:grid-cols-4 gap-y-3 gap-x-4 sm:gap-0 sm:divide-x sm:divide-[#e6e6e1] text-xs">
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuCrown className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Owners
              </dt>
              <dd className="mt-0.5 text-lg font-semibold font-display text-[#111111] tabular-nums">
                {roleCounts.owner}
              </dd>
            </div>
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuShieldCheck className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Admins
              </dt>
              <dd className="mt-0.5 text-lg font-semibold font-display text-[#111111] tabular-nums">
                {roleCounts.admin}
              </dd>
            </div>
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuBriefcaseBusiness className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Recruiters
              </dt>
              <dd className="mt-0.5 text-lg font-semibold font-display text-[#111111] tabular-nums">
                {roleCounts.recruiter}
              </dd>
            </div>
            <div className="sm:px-4 first:sm:pl-0 last:sm:pr-0">
              <dt className="text-[11px] font-medium text-[#6b6b6b] inline-flex items-center gap-1.5">
                <LuEye className="h-3 w-3 text-[#8a8a84] shrink-0" aria-hidden="true" />
                Viewers
              </dt>
              <dd className="mt-0.5 text-lg font-semibold font-display text-[#111111] tabular-nums">
                {roleCounts.viewer}
              </dd>
            </div>
          </dl>

          {normalizedRole === "admin" && (
            <div className="px-5 py-2 bg-[#fafaf8] border-t border-[#e6e6e1] flex items-center justify-end">
              <span className="rounded-full border border-role-admin-border bg-role-admin-bg px-2.5 py-0.5 text-[11px] font-medium text-role-admin-text">
                Recruiter &amp; Viewer scope
              </span>
            </div>
          )}
        </section>
      )}

      {!canManage && !isActiveOrgSuspended && (
        <section
          aria-label="My workspace role"
          className="surface-card rounded-[20px] px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 text-xs"
        >
          <div className="flex flex-wrap items-center gap-2.5 min-w-0">
            <RoleBadge role={normalizedRole} size="xs" />
            <span className="font-medium text-ink">{roleProfile.tagline}</span>
          </div>
        </section>
      )}

      {successNotice && (
        <GlobalNoticeBanner
          variant="success"
          title="Organization updated"
          message={successNotice}
          onDismiss={() => setSuccessNotice("")}
        />
      )}

      {normalizedRole === "owner" && (
        <OrganizationSettingsSection
          key={`org-settings-${activeOrganizationId}-${activeOrganization?.name ?? ""}`}
          organizationName={activeOrganization?.name ?? ""}
          orgContext={orgContext}
          submitting={renameSubmitting}
          serverError={renameError}
          onSubmit={handleUpdateOrganizationName}
        />
      )}

      <MembersPanel
        members={members}
        loading={loadingData}
        error={membersError}
        orgContext={orgContext}
        onRetry={triggerReload}
        onRefresh={triggerReload}
        onRequestChangeRole={(member) => {
          setRoleError("");
          setRoleTargetMember(member);
        }}
        onRequestRemoveMember={(member) => {
          setRemoveError("");
          setRemoveTargetMember(member);
        }}
      />

      {showInvitationsSection && (
        <InvitationsPanel
          invitations={invitations}
          loading={loadingData}
          error={invitationsError}
          orgContext={orgContext}
          createdInvitation={activeCreatedInvitation}
          onDismissCreatedInvitation={() => setEphemeralInvite(null)}
          onOpenInviteDialog={() => {
            setInviteError("");
            setInviteDialogOpen(true);
          }}
          onRequestRevokeInvitation={(invitation) => {
            setRevokeError("");
            setRevokeTarget(invitation);
          }}
          onRefresh={triggerReload}
          onRetry={triggerReload}
        />
      )}

      <MembershipLifecycleSection
        organizationName={orgDisplayName}
        members={members}
        membersLoading={loadingData}
        orgContext={orgContext}
        onOpenTransferDialog={() => {
          setTransferError("");
          setTransferDialogOpen(true);
        }}
        onOpenLeaveDialog={() => {
          setLeaveError("");
          setLeaveDialogOpen(true);
        }}
        onOpenDeleteDialog={() => {
          setDeleteError("");
          setDeleteDialogOpen(true);
        }}
      />

      {inviteDialogOpen && (
        <InviteMemberDialog
          key={`invite-${activeOrganizationId}`}
          open
          orgContext={orgContext}
          submitting={inviteSubmitting}
          serverError={inviteError}
          onSubmit={handleCreateInvitation}
          onClose={() => {
            if (!inviteSubmitting) setInviteDialogOpen(false);
          }}
        />
      )}

      {roleTargetMember && (
        <ChangeRoleDialog
          key={`role-${roleTargetMember.id}-${roleTargetMember.role}`}
          open
          member={roleTargetMember}
          orgContext={orgContext}
          submitting={roleSubmitting}
          serverError={roleError}
          onConfirm={handleConfirmChangeRole}
          onClose={() => {
            if (!roleSubmitting) setRoleTargetMember(null);
          }}
        />
      )}

      <ConfirmDialog
        open={Boolean(revokeTarget)}
        title="Revoke pending invitation?"
        description={
          revokeTarget
            ? `Revoke the ${getRoleLabel(revokeTarget.role)} invitation for ${revokeTarget.email}? The existing token will immediately stop working.`
            : ""
        }
        confirmLabel="Revoke invitation"
        confirmLoadingLabel="Revoking..."
        variant="danger"
        loading={revokeSubmitting}
        error={revokeError}
        onConfirm={handleConfirmRevokeInvitation}
        onCancel={() => {
          if (!revokeSubmitting) setRevokeTarget(null);
        }}
      />

      <ConfirmDialog
        open={Boolean(removeTargetMember)}
        title="Remove organization member?"
        description={
          removeTargetMember
            ? `Remove ${removeTargetMember.full_name?.trim() || removeTargetMember.email} (${removeTargetMember.email}) from ${orgDisplayName}? They will immediately lose access to this workspace's jobs and resumes.`
            : ""
        }
        confirmLabel="Remove member"
        confirmLoadingLabel="Removing..."
        variant="danger"
        loading={removeSubmitting}
        error={removeError}
        onConfirm={handleConfirmRemoveMember}
        onCancel={() => {
          if (!removeSubmitting) setRemoveTargetMember(null);
        }}
      />

      {transferDialogOpen && (
        <TransferOwnershipDialog
          key={`transfer-${activeOrganizationId}-${members.length}`}
          open
          organizationName={orgDisplayName}
          members={members}
          orgContext={orgContext}
          submitting={transferSubmitting}
          serverError={transferError}
          onConfirm={handleConfirmTransferOwnership}
          onClose={() => {
            if (!transferSubmitting) setTransferDialogOpen(false);
          }}
        />
      )}

      <ConfirmDialog
        open={leaveDialogOpen}
        title={`Leave ${orgDisplayName}?`}
        description={`Are you sure you want to leave ${orgDisplayName}? You will immediately lose access to all job postings and resumes in this organization unless an administrator invites you again.`}
        confirmLabel="Leave organization"
        confirmLoadingLabel="Leaving..."
        variant="danger"
        loading={leaveSubmitting}
        error={leaveError}
        onConfirm={handleConfirmLeaveOrganization}
        onCancel={() => {
          if (!leaveSubmitting) setLeaveDialogOpen(false);
        }}
      />

      {deleteDialogOpen && (
        <DeleteOrganizationDialog
          key={`delete-org-${activeOrganizationId}-${activeOrganization?.name ?? ""}`}
          open
          organizationName={activeOrganization?.name ?? orgDisplayName}
          submitting={deleteSubmitting}
          serverError={deleteError}
          onConfirm={handleConfirmDeleteOrganization}
          onClose={() => {
            if (!deleteSubmitting) setDeleteDialogOpen(false);
          }}
        />
      )}
    </div>
  );
}
