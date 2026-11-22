import { useRef, useState } from "react";
import { FiArrowRight, FiPlusSquare } from "react-icons/fi";
import { formatOrganizationDateTime } from "../../utils/organizationDomain.js";
import {
  ORG_NAME_MAX_LENGTH,
  validateCreateOrganizationForm,
} from "../../utils/platformAdminDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";

export default function CreateOrganizationCard({
  submitting = false,
  serverError = "",
  createdOrganization = null,
  onRequestCreate,
  onInspectCreatedOrganization,
}) {
  const [name, setName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const nameInputRef = useRef(null);

  function handleSubmit(event) {
    event.preventDefault();
    if (submitting) return;

    const validation = validateCreateOrganizationForm({ name, ownerEmail });
    if (!validation.valid) {
      setFieldErrors(validation.errors);
      if (validation.errors.name) {
        nameInputRef.current?.focus();
      }
      return;
    }

    setFieldErrors({});
    onRequestCreate?.(validation.payload);
  }

  return (
    <section className="surface-card p-5 sm:p-6 space-y-5" aria-labelledby="create-org-heading">
      <div className="flex items-start gap-3">
        <span
          className="h-10 w-10 rounded-lg bg-brand-soft border border-brand-border text-brand flex items-center justify-center shrink-0"
          aria-hidden="true"
        >
          <FiPlusSquare className="h-5 w-5" />
        </span>
        <div className="min-w-0">
          <h2 id="create-org-heading" className="text-base font-bold text-ink">
            Create organization
          </h2>
          <p className="text-sm text-ink-muted mt-0.5 leading-relaxed">
            Provision a new organization directly. Optionally specify an existing
            active user&apos;s email as initial Owner; if left blank, your own
            account becomes initial Owner.
          </p>
        </div>
      </div>

      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to create organization"
          message={serverError}
        />
      )}

      {createdOrganization && (
        <GlobalNoticeBanner
          variant="success"
          title={`Created "${createdOrganization.name}" (Organization #${createdOrganization.id})`}
          message={`Initial owner role: ${createdOrganization.role}. Created ${formatOrganizationDateTime(createdOrganization.created_at)}.`}
          action={
            onInspectCreatedOrganization ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onInspectCreatedOrganization(createdOrganization.id)}
              >
                <span>Inspect organization #{createdOrganization.id}</span>
                <FiArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Button>
            ) : null
          }
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Field
            id="create-org-name"
            label="Organization name"
            required
            helpText={`Required, up to ${ORG_NAME_MAX_LENGTH} characters.`}
            error={fieldErrors.name}
          >
            <Input
              ref={nameInputRef}
              id="create-org-name"
              name="name"
              type="text"
              placeholder="Acme Recruiting Team"
              invalid={Boolean(fieldErrors.name)}
              disabled={submitting}
              value={name}
              aria-describedby={fieldErrors.name ? "create-org-name-error" : "create-org-name-help"}
              onChange={(event) => {
                setName(event.target.value);
                if (fieldErrors.name) {
                  setFieldErrors((prev) => ({ ...prev, name: "" }));
                }
              }}
            />
          </Field>

          <Field
            id="create-org-owner-email"
            label="Initial owner email"
            optional
            helpText="Must belong to an existing active user. Leave blank to assign yourself."
            error={fieldErrors.ownerEmail}
          >
            <Input
              id="create-org-owner-email"
              name="owner_email"
              type="email"
              autoComplete="email"
              placeholder="owner@company.com"
              invalid={Boolean(fieldErrors.ownerEmail)}
              disabled={submitting}
              value={ownerEmail}
              aria-describedby={
                fieldErrors.ownerEmail
                  ? "create-org-owner-email-error"
                  : "create-org-owner-email-help"
              }
              onChange={(event) => {
                setOwnerEmail(event.target.value);
                if (fieldErrors.ownerEmail) {
                  setFieldErrors((prev) => ({ ...prev, ownerEmail: "" }));
                }
              }}
            />
          </Field>
        </div>

        <div className="flex justify-end">
          <Button
            type="submit"
            variant="primary"
            loading={submitting}
            loadingLabel="Creating organization..."
          >
            Review &amp; create organization
          </Button>
        </div>
      </form>
    </section>
  );
}
