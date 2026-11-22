import { useRef, useState } from "react";
import { FiCheckCircle, FiXCircle } from "react-icons/fi";
import {
  NOTE_MAX_LENGTH,
  validateReviewNoteInput,
} from "../../utils/platformAdminDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import OrganizationDialogFrame from "../organization/OrganizationDialogFrame.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Textarea from "../ui/Textarea.jsx";

export default function RequestReviewDialog({
  open,
  mode = "approve",
  request,
  submitting = false,
  serverError = "",
  onConfirm,
  onClose,
}) {
  const isApprove = mode === "approve";
  const [noteText, setNoteText] = useState("");
  const [fieldError, setFieldError] = useState("");
  const textareaRef = useRef(null);

  const noteLabel = isApprove ? "Review note" : "Rejection reason";

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitting || !request) return;

    const validation = validateReviewNoteInput(noteText, {
      label: noteLabel,
      maxLength: NOTE_MAX_LENGTH,
    });
    if (!validation.valid) {
      setFieldError(validation.error);
      textareaRef.current?.focus();
      return;
    }

    setFieldError("");
    await onConfirm?.(validation.value ?? "");
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title={isApprove ? "Approve organization request?" : "Reject organization request?"}
      description={
        request
          ? `Request #${request.id} for "${request.organization_name}" submitted by User #${request.requested_by}.`
          : "Review this organization request before confirming."
      }
      icon={isApprove ? FiCheckCircle : FiXCircle}
      tone={isApprove ? "brand" : "danger"}
      busy={submitting}
      initialFocusRef={textareaRef}
      onClose={onClose}
    >
      <GlobalNoticeBanner
        variant={isApprove ? "info" : "warning"}
        title={isApprove ? "Creates active organization" : "Marks request as rejected"}
        message={
          isApprove
            ? `Approving will create a new active organization named "${request?.organization_name || ""}" and assign User #${request?.requested_by ?? ""} as its initial Owner.`
            : "Rejecting closes this request permanently without creating an organization. The requester will remain free to submit a new request later."
        }
      />

      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title={isApprove ? "Unable to approve request" : "Unable to reject request"}
          message={serverError}
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4">
        <Field
          id="admin-request-review-note"
          label={noteLabel}
          optional
          helpText={`Optional (${noteText.trim().length}/${NOTE_MAX_LENGTH} characters).`}
          error={fieldError}
        >
          <Textarea
            ref={textareaRef}
            id="admin-request-review-note"
            name={isApprove ? "review_note" : "reason"}
            rows={3}
            invalid={Boolean(fieldError)}
            disabled={submitting}
            value={noteText}
            aria-describedby={
              fieldError ? "admin-request-review-note-error" : "admin-request-review-note-help"
            }
            placeholder={
              isApprove
                ? "Optional approval note stored with this decision"
                : "Optional reason explaining why the request was declined"
            }
            onChange={(event) => {
              setNoteText(event.target.value);
              if (fieldError) setFieldError("");
            }}
          />
        </Field>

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
            variant={isApprove ? "primary" : "danger"}
            loading={submitting}
            loadingLabel={isApprove ? "Approving..." : "Rejecting..."}
          >
            {isApprove ? "Confirm approval" : "Confirm rejection"}
          </Button>
        </div>
      </form>
    </OrganizationDialogFrame>
  );
}
