import { useRef, useState } from "react";
import { FiSend } from "react-icons/fi";
import { submitOrganizationRequest } from "../../api/organizationRequestsApi.js";
import {
  classifyOrganizationRequestError,
  ORG_JUSTIFICATION_MAX_LENGTH,
  ORG_NAME_MAX_LENGTH,
  validateOrganizationRequestFields,
} from "../../context/onboardingLogic.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";
import Textarea from "../ui/Textarea.jsx";

export default function OrganizationRequestFormCard({
  hasPendingRequest,
  onSubmitted,
  onDuplicatePending,
}) {
  const [organizationName, setOrganizationName] = useState("");
  const [justification, setJustification] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [errorMessage, setErrorMessage] = useState("");
  const [successMessage, setSuccessMessage] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const nameRef = useRef(null);
  const justificationRef = useRef(null);
  const errorSummaryRef = useRef(null);
  const submitLockRef = useRef(false);

  function focusFirstInvalid(errors) {
    if (errors.organization_name) {
      nameRef.current?.focus();
    } else if (errors.justification) {
      justificationRef.current?.focus();
    } else {
      window.requestAnimationFrame(() => {
        errorSummaryRef.current?.focus();
      });
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitLockRef.current || submitting || hasPendingRequest) return;

    setErrorMessage("");
    setSuccessMessage("");
    setFieldErrors({});

    const validation = validateOrganizationRequestFields({
      organizationName,
      justification,
    });
    if (!validation.valid) {
      setFieldErrors(validation.fieldErrors);
      setErrorMessage(validation.summaryMessage);
      focusFirstInvalid(validation.fieldErrors);
      return;
    }

    submitLockRef.current = true;
    setSubmitting(true);
    try {
      const created = await submitOrganizationRequest(validation.payload);
      setOrganizationName("");
      setJustification("");
      setSuccessMessage(
        `Request for "${created.organization_name}" submitted for administrator review. Workspace access will unlock once it is approved.`,
      );
      onSubmitted?.(created);
    } catch (error) {
      const classified = classifyOrganizationRequestError(error);
      setErrorMessage(classified.message);
      setFieldErrors(classified.fieldErrors);
      if (classified.isDuplicatePending) {
        onDuplicatePending?.();
      }
      focusFirstInvalid(classified.fieldErrors);
    } finally {
      submitLockRef.current = false;
      setSubmitting(false);
    }
  }

  const justificationDescribedBy = fieldErrors.justification
    ? "org-request-justification-help org-request-justification-error"
    : "org-request-justification-help";

  return (
    <section
      className="surface-card p-6 min-w-0 flex flex-col justify-between"
      aria-labelledby="request-org-heading"
    >
      <div className="min-w-0">
        <div className="h-9 w-9 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center">
          <FiSend className="h-4 w-4" aria-hidden="true" />
        </div>
        <h2 id="request-org-heading" className="text-base font-semibold text-ink mt-4">
          Request a new organization
        </h2>
        <p className="text-sm text-ink-secondary mt-1.5 leading-relaxed">
          Need a dedicated workspace for your hiring team? Submit a request for
          administrator review. Once approved, your account becomes the organization{" "}
          <span className="font-medium text-ink">owner</span>.
        </p>

        <div className="mt-4 space-y-3 empty:mt-0">
          {successMessage && (
            <GlobalNoticeBanner
              variant="success"
              message={successMessage}
              onDismiss={() => setSuccessMessage("")}
            />
          )}
          {errorMessage && (
            <GlobalNoticeBanner
              ref={errorSummaryRef}
              id="org-request-error-summary"
              tabIndex={-1}
              variant="error"
              message={errorMessage}
            />
          )}
          {hasPendingRequest && !successMessage && (
            <GlobalNoticeBanner
              variant="info"
              message="You already have a pending organization request below. Wait for review or cancel it before submitting a new request."
            />
          )}
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4" noValidate>
          <Field
            id="org-request-name"
            label="Organization name"
            required
            error={fieldErrors.organization_name}
          >
            <Input
              ref={nameRef}
              id="org-request-name"
              name="organization_name"
              type="text"
              maxLength={ORG_NAME_MAX_LENGTH}
              required
              disabled={hasPendingRequest || submitting}
              invalid={Boolean(fieldErrors.organization_name)}
              aria-describedby={
                fieldErrors.organization_name ? "org-request-name-error" : undefined
              }
              value={organizationName}
              onChange={(e) => {
                setOrganizationName(e.target.value);
                if (fieldErrors.organization_name) {
                  setFieldErrors((prev) => ({ ...prev, organization_name: undefined }));
                }
              }}
              placeholder="Acme Talent Group"
            />
          </Field>

          <Field
            id="org-request-justification"
            label="Team context or justification"
            optional
            helpText={`Optional details for the reviewer (${justification.length}/${ORG_JUSTIFICATION_MAX_LENGTH} characters).`}
            error={fieldErrors.justification}
          >
            <Textarea
              ref={justificationRef}
              id="org-request-justification"
              name="justification"
              rows={3}
              maxLength={ORG_JUSTIFICATION_MAX_LENGTH}
              disabled={hasPendingRequest || submitting}
              invalid={Boolean(fieldErrors.justification)}
              aria-describedby={justificationDescribedBy}
              value={justification}
              onChange={(e) => {
                setJustification(e.target.value);
                if (fieldErrors.justification) {
                  setFieldErrors((prev) => ({ ...prev, justification: undefined }));
                }
              }}
              placeholder="Briefly describe your recruiting team and intended hiring roles"
            />
          </Field>

          <Button
            type="submit"
            disabled={hasPendingRequest}
            loading={submitting}
            loadingLabel="Submitting request..."
            className="w-full sm:w-auto"
          >
            Submit organization request
          </Button>
        </form>
      </div>
    </section>
  );
}
