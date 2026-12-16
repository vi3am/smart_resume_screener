import { useRef, useState } from "react";
import { FiPlusCircle } from "react-icons/fi";
import { createOrganization } from "../../api/organizationsApi.js";
import {
  ORG_NAME_MAX_LENGTH,
  classifyCreateOrganizationError,
  validateCreateOrganizationFields,
} from "../../context/onboardingLogic.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";

export default function CreateOrganizationFormCard({
  quotaSummary,
  quotaError = "",
  onCreated,
  onQuotaRefresh,
}) {
  const [name, setName] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [errorMessage, setErrorMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const nameRef = useRef(null);
  const errorSummaryRef = useRef(null);
  const submitLockRef = useRef(false);

  const canCreate = quotaSummary?.canCreate !== false;
  const isExempt = Boolean(quotaSummary?.isExempt);
  const ownedCount = quotaSummary?.ownedCount ?? 0;
  const maxOwned = quotaSummary?.maxOwned ?? 1;

  function focusFirstInvalid(errors) {
    if (errors.name) {
      nameRef.current?.focus();
    } else {
      window.requestAnimationFrame(() => {
        errorSummaryRef.current?.focus();
      });
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitLockRef.current || submitting || !canCreate) return;

    setErrorMessage("");
    setFieldErrors({});

    const validation = validateCreateOrganizationFields({ name });
    if (!validation.valid) {
      setFieldErrors(validation.fieldErrors);
      setErrorMessage(validation.summaryMessage);
      focusFirstInvalid(validation.fieldErrors);
      return;
    }

    submitLockRef.current = true;
    setSubmitting(true);
    try {
      const created = await createOrganization(validation.payload);
      setName("");
      await onCreated?.(created);
    } catch (error) {
      const classified = classifyCreateOrganizationError(error);
      setErrorMessage(classified.message);
      setFieldErrors(classified.fieldErrors);
      if (classified.isLimitReached) {
        onQuotaRefresh?.();
      }
      focusFirstInvalid(classified.fieldErrors);
    } finally {
      submitLockRef.current = false;
      setSubmitting(false);
    }
  }

  const quotaBadge = isExempt ? (
    <Badge variant="info">No limit</Badge>
  ) : canCreate ? (
    <Badge variant="neutral" className="tabular-nums">
      {ownedCount} / {maxOwned} owned
    </Badge>
  ) : (
    <Badge variant="warning" dot className="tabular-nums">
      {ownedCount} / {maxOwned} owned · Limit reached
    </Badge>
  );

  return (
    <section
      className="surface-card p-6 min-w-0 flex flex-col justify-between"
      aria-labelledby="create-org-heading"
    >
      <div className="min-w-0">
        <div className="flex items-start justify-between gap-3">
          <div className="h-9 w-9 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center shrink-0">
            <FiPlusCircle className="h-4 w-4" aria-hidden="true" />
          </div>
          {quotaBadge}
        </div>

        <h2 id="create-org-heading" className="text-base font-semibold text-ink mt-4">
          Create a new organization
        </h2>
        <p className="text-xs text-ink-muted mt-1">
          {isExempt
            ? "Create a workspace directly and become its owner immediately."
            : `Create your own workspace directly. Each regular user can own up to ${maxOwned} ${maxOwned === 1 ? "organization" : "organizations"} (active or suspended).`}
        </p>

        <div className="mt-4 space-y-3 empty:mt-0">
          {quotaError && (
            <GlobalNoticeBanner
              variant="warning"
              message={quotaError}
            />
          )}
          {errorMessage && (
            <GlobalNoticeBanner
              ref={errorSummaryRef}
              id="org-create-error-summary"
              tabIndex={-1}
              variant="error"
              message={errorMessage}
            />
          )}
          {!canCreate && (
            <GlobalNoticeBanner
              variant="info"
              message={`You already own ${ownedCount} of ${maxOwned} allowed ${maxOwned === 1 ? "organization" : "organizations"}. Delete or transfer ownership of an existing organization to create a new one, or accept an invitation to join another team.`}
            />
          )}
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          <Field
            id="org-create-name"
            label="Organization name"
            required
            error={fieldErrors.name}
            helpText={`Up to ${ORG_NAME_MAX_LENGTH} characters. You will become the owner of this workspace.`}
          >
            <Input
              ref={nameRef}
              id="org-create-name"
              name="name"
              type="text"
              maxLength={ORG_NAME_MAX_LENGTH}
              required
              disabled={!canCreate || submitting}
              invalid={Boolean(fieldErrors.name)}
              aria-describedby={
                [fieldErrors.name ? "org-create-name-error" : "", "org-create-name-help"]
                  .filter(Boolean)
                  .join(" ")
              }
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (fieldErrors.name) {
                  setFieldErrors((prev) => ({ ...prev, name: undefined }));
                }
                if (errorMessage) setErrorMessage("");
              }}
              placeholder="Acme Talent Group"
            />
          </Field>

          <Button
            type="submit"
            disabled={!canCreate}
            loading={submitting}
            loadingLabel="Creating organization..."
            className="w-full sm:w-auto"
          >
            Create organization
          </Button>
        </form>
      </div>
    </section>
  );
}
