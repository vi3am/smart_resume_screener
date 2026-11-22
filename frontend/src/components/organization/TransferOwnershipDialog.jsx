import { useId, useRef, useState } from "react";
import { FiAlertTriangle } from "react-icons/fi";
import {
  getEligibleOwnershipTransferTargets,
  getRoleLabel,
} from "../../utils/organizationDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Select from "../ui/Select.jsx";
import OrganizationDialogFrame from "./OrganizationDialogFrame.jsx";

export default function TransferOwnershipDialog({
  open,
  organizationName = "this organization",
  members = [],
  orgContext,
  submitting = false,
  serverError = "",
  initialTargetUserId = "",
  onConfirm,
  onClose,
}) {
  const targets = getEligibleOwnershipTransferTargets(members, orgContext);
  const resolvedDefaultUserId = targets.some(
    (member) => String(member.user_id) === String(initialTargetUserId),
  )
    ? String(initialTargetUserId)
    : targets[0]
      ? String(targets[0].user_id)
      : "";

  const [selectedUserId, setSelectedUserId] = useState(resolvedDefaultUserId);
  const [acknowledged, setAcknowledged] = useState(false);
  const targetSelectRef = useRef(null);
  const confirmCheckboxId = useId();

  const selectedMember = targets.find(
    (member) => String(member.user_id) === String(selectedUserId),
  );
  const selectedLabel = selectedMember
    ? selectedMember.full_name?.trim() || selectedMember.email
    : "the selected member";

  async function handleSubmit(event) {
    event.preventDefault();
    if (!selectedMember || !acknowledged || submitting) return;
    await onConfirm?.(selectedMember);
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title="Transfer organization ownership"
      description={`Select another active member to become the sole Owner of ${organizationName}.`}
      icon={FiAlertTriangle}
      tone="danger"
      busy={submitting}
      initialFocusRef={targetSelectRef}
      onClose={onClose}
    >
      <GlobalNoticeBanner
        variant="warning"
        title="Your role will change to Admin"
        message="After ownership is transferred, you will no longer have Owner-only controls (such as transferring ownership again or managing Admin roles), and your membership will become Admin."
      />

      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to transfer ownership"
          message={serverError}
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Field
          id="transfer-ownership-target"
          label="New organization owner"
          required
          helpText="Only existing organization members can receive ownership."
        >
          <Select
            ref={targetSelectRef}
            id="transfer-ownership-target"
            name="new_owner_user_id"
            value={selectedUserId}
            disabled={submitting || targets.length === 0}
            aria-describedby="transfer-ownership-target-help"
            onChange={(event) => {
              setSelectedUserId(event.target.value);
              setAcknowledged(false);
            }}
          >
            {targets.length === 0 && (
              <option value="">No eligible members available</option>
            )}
            {targets.map((member) => {
              const name = member.full_name?.trim();
              const label = name
                ? `${name} (${member.email}) — ${getRoleLabel(member.role)}`
                : `${member.email} — ${getRoleLabel(member.role)}`;
              return (
                <option key={member.user_id} value={String(member.user_id)}>
                  {label}
                </option>
              );
            })}
          </Select>
        </Field>

        <label
          htmlFor={confirmCheckboxId}
          className="flex items-start gap-2.5 rounded-lg border border-line px-3.5 py-3 text-sm text-ink-secondary cursor-pointer select-none hover:bg-surface-hover transition-colors"
        >
          <input
            id={confirmCheckboxId}
            type="checkbox"
            checked={acknowledged}
            disabled={submitting || !selectedMember}
            onChange={(event) => setAcknowledged(event.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-line-control text-brand accent-brand shrink-0"
          />
          <span className="leading-snug">
            I understand that transferring ownership to{" "}
            <span className="font-semibold text-ink">{selectedLabel}</span> will
            immediately change my role to Admin.
          </span>
        </label>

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
            variant="danger"
            disabled={!selectedMember || !acknowledged}
            loading={submitting}
            loadingLabel="Transferring ownership..."
          >
            Transfer ownership
          </Button>
        </div>
      </form>
    </OrganizationDialogFrame>
  );
}
