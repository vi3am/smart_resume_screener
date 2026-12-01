import { useRef, useState } from "react";
import { FiAlertTriangle } from "react-icons/fi";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";
import OrganizationDialogFrame from "./OrganizationDialogFrame.jsx";

export default function DeleteOrganizationDialog({
  open,
  organizationName = "",
  submitting = false,
  serverError = "",
  onConfirm,
  onClose,
}) {
  const [confirmName, setConfirmName] = useState("");
  const confirmInputRef = useRef(null);

  const trimmedTarget = organizationName.trim();
  const matchesTarget = Boolean(trimmedTarget) && confirmName.trim() === trimmedTarget;

  async function handleSubmit(event) {
    event.preventDefault();
    if (!matchesTarget || submitting) return;
    await onConfirm?.(confirmName.trim());
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title={`Delete ${organizationName || "organization"}?`}
      description="This action permanently deletes the entire workspace and cannot be undone."
      icon={FiAlertTriangle}
      tone="danger"
      busy={submitting}
      initialFocusRef={confirmInputRef}
      onClose={onClose}
    >
      <GlobalNoticeBanner
        variant="warning"
        title="All workspace data will be permanently deleted"
        message="Deleting this organization removes all job postings, uploaded resumes, match scores, scoring runs, pending invitations, and memberships. Active resume processing must finish before deleting."
      />

      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to delete organization"
          message={serverError}
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Field
          id="delete-org-confirm-name"
          label={`Type "${trimmedTarget}" to confirm`}
          required
          helpText="This confirmation protects against accidental workspace deletion."
        >
          <Input
            ref={confirmInputRef}
            id="delete-org-confirm-name"
            name="confirm_name"
            type="text"
            value={confirmName}
            maxLength={160}
            autoComplete="off"
            placeholder={trimmedTarget}
            disabled={submitting}
            onChange={(event) => setConfirmName(event.target.value)}
          />
        </Field>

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
            disabled={!matchesTarget}
            loading={submitting}
            loadingLabel="Deleting organization..."
          >
            Delete organization
          </Button>
        </div>
      </form>
    </OrganizationDialogFrame>
  );
}
