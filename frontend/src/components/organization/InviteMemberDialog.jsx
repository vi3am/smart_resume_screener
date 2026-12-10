import { useRef, useState } from "react";
import { FiUserPlus } from "react-icons/fi";
import {
  getInvitableRoles,
  getRoleDescription,
  getRoleLabel,
  validateInviteForm,
} from "../../utils/organizationDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";
import Select from "../ui/Select.jsx";
import OrganizationDialogFrame from "./OrganizationDialogFrame.jsx";

export default function InviteMemberDialog({
  open,
  orgContext,
  submitting = false,
  serverError = "",
  initialEmail = "",
  initialRole = "",
  onSubmit,
  onClose,
}) {
  const allowedRoles = getInvitableRoles(orgContext);
  const resolvedDefaultRole = allowedRoles.includes(initialRole)
    ? initialRole
    : allowedRoles.includes("recruiter")
      ? "recruiter"
      : (allowedRoles[0] ?? "");

  const [email, setEmail] = useState(initialEmail);
  const [role, setRole] = useState(resolvedDefaultRole);
  const [fieldErrors, setFieldErrors] = useState({});
  const emailInputRef = useRef(null);

  const selectedRoleHelp = role
    ? getRoleDescription(role)
    : "Select a role allowed by your organization permissions.";

  async function handleSubmit(event) {
    event.preventDefault();
    const validation = validateInviteForm({ email, role }, orgContext);
    if (!validation.valid) {
      setFieldErrors(validation.errors);
      if (validation.errors.email) {
        emailInputRef.current?.focus();
      }
      return;
    }

    setFieldErrors({});
    await onSubmit?.(validation.payload);
  }

  return (
    <OrganizationDialogFrame
      open={open}
      title="Invite organization member"
      description="Create a single-use invitation valid for 7 days. An email invite is sent when mail delivery is configured, and a one-time link is returned to share manually."
      icon={FiUserPlus}
      tone="brand"
      busy={submitting}
      initialFocusRef={emailInputRef}
      onClose={onClose}
    >
      {serverError && (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to create invitation"
          message={serverError}
        />
      )}

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <Field
          id="invite-member-email"
          label="Email address"
          required
          error={fieldErrors.email}
        >
          <Input
            ref={emailInputRef}
            id="invite-member-email"
            name="email"
            type="email"
            autoComplete="email"
            placeholder="teammate@company.com"
            invalid={Boolean(fieldErrors.email)}
            aria-describedby={fieldErrors.email ? "invite-member-email-error" : undefined}
            value={email}
            disabled={submitting}
            onChange={(event) => {
              setEmail(event.target.value);
              if (fieldErrors.email) {
                setFieldErrors((prev) => ({ ...prev, email: "" }));
              }
            }}
          />
        </Field>

        <Field
          id="invite-member-role"
          label="Organization role"
          required
          helpText={selectedRoleHelp}
          error={fieldErrors.role}
        >
          <Select
            id="invite-member-role"
            name="role"
            invalid={Boolean(fieldErrors.role)}
            aria-describedby={
              fieldErrors.role ? "invite-member-role-error" : "invite-member-role-help"
            }
            value={role}
            disabled={submitting || allowedRoles.length === 0}
            onChange={(event) => {
              setRole(event.target.value);
              if (fieldErrors.role) {
                setFieldErrors((prev) => ({ ...prev, role: "" }));
              }
            }}
          >
            {allowedRoles.length === 0 && (
              <option value="">No invitable roles available</option>
            )}
            {allowedRoles.map((optionRole) => (
              <option key={optionRole} value={optionRole}>
                {getRoleLabel(optionRole)}
              </option>
            ))}
          </Select>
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
            variant="primary"
            disabled={allowedRoles.length === 0}
            loading={submitting}
            loadingLabel="Creating invitation..."
          >
            Create invitation
          </Button>
        </div>
      </form>
    </OrganizationDialogFrame>
  );
}
