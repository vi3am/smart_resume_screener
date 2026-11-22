import { useId, useRef, useState } from "react";
import { FiShield } from "react-icons/fi";
import {
  getAssignableRolesForMember,
  getRoleBadgeVariant,
  getRoleDescription,
  getRoleLabel,
  normalizeOrganizationRole,
} from "../../utils/organizationDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Select from "../ui/Select.jsx";
import OrganizationDialogFrame from "./OrganizationDialogFrame.jsx";

export default function ChangeRoleDialog({
  open,
  member,
  orgContext,
  submitting = false,
  serverError = "",
  initialRole = "",
  onConfirm,
  onClose,
}) {
  const assignableRoles = getAssignableRolesForMember(orgContext, member);
  const currentRole = normalizeOrganizationRole(member?.role) ?? "";
  const defaultNextRole = assignableRoles.includes(initialRole)
    ? initialRole
    : currentRole || assignableRoles[0] || "";

  const [nextRole, setNextRole] = useState(defaultNextRole);
  const [confirmed, setConfirmed] = useState(false);
  const selectRef = useRef(null);
  const confirmCheckboxId = useId();

  const hasRoleChanged = Boolean(nextRole) && nextRole !== currentRole;
  const isAdminPromotion = nextRole === "admin" && currentRole !== "admin";
  const displayName = member?.full_name?.trim() || member?.email || "Selected member";
  const roleChangedHelp = nextRole
    ? getRoleDescription(nextRole)
    : "No assignable roles are available for this member.";

  async function handleSubmit(event) {
    event.preventDefault();
    if (!hasRoleChanged || !confirmed || submitting) return;
    await onConfirm?.(nextRole);
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title="Change member role"
      description={`Review and update organization permissions for ${displayName}.`}
      icon={FiShield}
      tone={isAdminPromotion ? "warning" : "brand"}
      busy={submitting}
      initialFocusRef={selectRef}
      onClose={onClose}
    >
      {member && (
        <div className="rounded-lg border border-line bg-surface-subtle px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-sm">
          <div className="min-w-0">
            <p className="font-semibold text-ink truncate">{displayName}</p>
            {member.full_name?.trim() && (
              <p className="text-xs text-ink-muted break-all">{member.email}</p>
            )}
          </div>
          <div className="flex items-center gap-1.5 text-xs text-ink-muted">
            <span>Current role:</span>
            <Badge variant={getRoleBadgeVariant(currentRole)}>
              {getRoleLabel(currentRole)}
            </Badge>
          </div>
        </div>
      )}

      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to update member role"
          message={serverError}
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Field
          id="change-member-role-select"
          label="New organization role"
          required
          helpText={roleChangedHelp}
        >
          <Select
            ref={selectRef}
            id="change-member-role-select"
            name="next_role"
            value={nextRole}
            disabled={submitting || assignableRoles.length === 0}
            aria-describedby="change-member-role-select-help"
            onChange={(event) => {
              setNextRole(event.target.value);
              setConfirmed(false);
            }}
          >
            {assignableRoles.map((roleOption) => (
              <option key={roleOption} value={roleOption}>
                {getRoleLabel(roleOption)}
              </option>
            ))}
          </Select>
        </Field>

        {hasRoleChanged && (
          <div className="space-y-3">
            <GlobalNoticeBanner
              variant={isAdminPromotion ? "warning" : "info"}
              title={
                isAdminPromotion
                  ? "Confirm granting Admin privileges"
                  : "Confirm permission change"
              }
              message={`${displayName} will change from ${getRoleLabel(currentRole)} to ${getRoleLabel(nextRole)}.`}
            />

            <label
              htmlFor={confirmCheckboxId}
              className="flex items-start gap-2.5 rounded-lg border border-line px-3.5 py-3 text-sm text-ink-secondary cursor-pointer select-none hover:bg-surface-hover transition-colors"
            >
              <input
                id={confirmCheckboxId}
                type="checkbox"
                checked={confirmed}
                disabled={submitting}
                onChange={(event) => setConfirmed(event.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-line-control text-brand accent-brand shrink-0"
              />
              <span className="leading-snug">
                I confirm updating {displayName} to{" "}
                <span className="font-semibold text-ink">{getRoleLabel(nextRole)}</span>.
              </span>
            </label>
          </div>
        )}

        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-2">
          <Button
            type="button"
            variant="secondary"
            disabled={submitting}
            onClick={() => onClose?.()}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            disabled={!hasRoleChanged || !confirmed || assignableRoles.length === 0}
            loading={submitting}
            loadingLabel="Updating role..."
          >
            Confirm role change
          </Button>
        </div>
      </form>
    </OrganizationDialogFrame>
  );
}
