import { useId, useRef, useState } from "react";
import { FiAlertTriangle } from "react-icons/fi";
import {
  NOTE_MAX_LENGTH,
  validateOwnershipRecoveryForm,
} from "../../utils/platformAdminDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import OrganizationDialogFrame from "../organization/OrganizationDialogFrame.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";
import Textarea from "../ui/Textarea.jsx";

export default function OwnershipRecoveryDialog({
  open,
  orgStatus,
  submitting = false,
  serverError = "",
  onConfirm,
  onClose,
}) {
  const [newOwnerUserId, setNewOwnerUserId] = useState("");
  const [reason, setReason] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const userIdInputRef = useRef(null);
  const confirmCheckboxId = useId();

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting || !orgStatus || !acknowledged) return;

    const validation = validateOwnershipRecoveryForm({ newOwnerUserId, reason }, orgStatus);
    if (!validation.valid) {
      setFieldErrors(validation.errors);
      if (validation.errors.newOwnerUserId) {
        userIdInputRef.current?.focus();
      }
      return;
    }

    setFieldErrors({});
    await onConfirm?.(validation.payload);
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title="Recover organization ownership"
      description={
        orgStatus
          ? `Replace the inactive owner of ${orgStatus.name} (#${orgStatus.id}).`
          : "Transfer ownership from an inactive owner to another active member."
      }
      icon={FiAlertTriangle}
      tone="danger"
      busy={submitting}
      initialFocusRef={userIdInputRef}
      onClose={onClose}
    >
      <GlobalNoticeBanner
        variant="warning"
        title="Sensitive platform recovery operation"
        message={
          orgStatus?.current_owner_user_id != null
            ? `Inactive Owner User #${orgStatus.current_owner_user_id} will be demoted to Admin, and the specified active member of this organization will become Owner. This recovery is recorded in the platform ownership recovery log.`
            : "This operation reassigns organization ownership when the current owner is inactive."
        }
      />

      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to recover organization ownership"
          message={serverError}
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <Field
          id="recovery-new-owner-user-id"
          label="Replacement owner user ID"
          required
          helpText="Must be the numeric user ID of an existing, active member of this organization."
          error={fieldErrors.newOwnerUserId}
        >
          <Input
            ref={userIdInputRef}
            id="recovery-new-owner-user-id"
            name="new_owner_user_id"
            type="text"
            inputMode="numeric"
            placeholder="e.g. 12"
            invalid={Boolean(fieldErrors.newOwnerUserId)}
            disabled={submitting}
            value={newOwnerUserId}
            aria-describedby={
              fieldErrors.newOwnerUserId
                ? "recovery-new-owner-user-id-error"
                : "recovery-new-owner-user-id-help"
            }
            onChange={(event) => {
              setNewOwnerUserId(event.target.value);
              if (fieldErrors.newOwnerUserId) {
                setFieldErrors((prev) => ({ ...prev, newOwnerUserId: "" }));
              }
            }}
          />
        </Field>

        <Field
          id="recovery-reason"
          label="Recovery reason"
          optional
          helpText={`Optional audit note (${reason.trim().length}/${NOTE_MAX_LENGTH} characters).`}
          error={fieldErrors.reason}
        >
          <Textarea
            id="recovery-reason"
            name="reason"
            rows={3}
            invalid={Boolean(fieldErrors.reason)}
            disabled={submitting}
            value={reason}
            aria-describedby={
              fieldErrors.reason ? "recovery-reason-error" : "recovery-reason-help"
            }
            placeholder="Document why platform ownership recovery is required"
            onChange={(event) => {
              setReason(event.target.value);
              if (fieldErrors.reason) {
                setFieldErrors((prev) => ({ ...prev, reason: "" }));
              }
            }}
          />
        </Field>

        <label
          htmlFor={confirmCheckboxId}
          className="flex items-start gap-2.5 rounded-lg border border-line px-3.5 py-3 text-sm text-ink-secondary cursor-pointer select-none hover:bg-surface-hover transition-colors"
        >
          <input
            id={confirmCheckboxId}
            type="checkbox"
            checked={acknowledged}
            disabled={submitting}
            onChange={(event) => setAcknowledged(event.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-line-control text-brand accent-brand shrink-0"
          />
          <span className="leading-snug">
            I confirm reassigning Owner privileges for{" "}
            <span className="font-semibold text-ink">
              {orgStatus?.name || "this organization"}
            </span>{" "}
            from inactive User #{orgStatus?.current_owner_user_id ?? "—"} to the specified user.
          </span>
        </label>

        <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 pt-1">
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
            disabled={!acknowledged}
            loading={submitting}
            loadingLabel="Recovering ownership..."
          >
            Confirm ownership recovery
          </Button>
        </div>
      </form>
    </OrganizationDialogFrame>
  );
}
