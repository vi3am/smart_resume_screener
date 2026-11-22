import { useRef, useState } from "react";
import {
  FiPauseCircle,
  FiPlayCircle,
  FiRefreshCw,
  FiSearch,
  FiShield,
} from "react-icons/fi";
import { formatOrganizationDateTime } from "../../utils/organizationDomain.js";
import {
  canReactivateOrganization,
  canSuspendOrganization,
  getOrganizationStatusMeta,
  getOwnershipRecoveryEligibility,
  parseOrganizationIdInput,
} from "../../utils/platformAdminDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";
import Skeleton from "../ui/Skeleton.jsx";

function StatusMetadataRow({ label, children }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-4 py-3 bg-surface">
      <dt className="text-xs font-semibold text-ink-muted">{label}</dt>
      <dd className="sm:col-span-2 text-ink min-w-0 break-words">{children}</dd>
    </div>
  );
}

export default function OrganizationStatusCard({
  initialOrganizationId = "",
  orgStatus = null,
  loading = false,
  lookupError = "",
  actionLoading = false,
  recoveryResult = null,
  onInspectById,
  onRequestSuspend,
  onRequestReactivate,
  onRequestRecoverOwnership,
}) {
  const [idInput, setIdInput] = useState(
    initialOrganizationId ? String(initialOrganizationId) : "",
  );
  const [validationError, setValidationError] = useState("");
  const inputRef = useRef(null);

  const statusMeta = getOrganizationStatusMeta(orgStatus?.status);
  const allowSuspend = canSuspendOrganization(orgStatus);
  const allowReactivate = canReactivateOrganization(orgStatus);
  const recoveryCheck = getOwnershipRecoveryEligibility(orgStatus);

  function handleLookupSubmit(event) {
    event.preventDefault();
    const check = parseOrganizationIdInput(idInput);
    if (!check.valid) {
      setValidationError(check.error);
      inputRef.current?.focus();
      return;
    }
    setValidationError("");
    onInspectById?.(check.organizationId);
  }

  return (
    <section
      className="surface-card p-5 sm:p-6 space-y-5"
      aria-labelledby="org-governance-lookup-heading"
    >
      <div className="space-y-1">
        <h2 id="org-governance-lookup-heading" className="text-base font-bold text-ink">
          Organization status &amp; lifecycle governance
        </h2>
        <p className="text-sm text-ink-muted leading-relaxed">
          Inspect an existing organization by its numeric Organization ID. The
          backend does not expose a global organizations listing endpoint, so
          governance operations require specifying the target ID.
        </p>
      </div>

      <form
        onSubmit={handleLookupSubmit}
        className="flex flex-col sm:flex-row sm:items-end gap-3"
        noValidate
      >
        <Field
          id="inspect-org-id"
          label="Organization ID"
          required
          error={validationError}
          className="flex-1 max-w-sm"
        >
          <Input
            ref={inputRef}
            id="inspect-org-id"
            name="organization_id"
            type="text"
            inputMode="numeric"
            placeholder="e.g. 1"
            invalid={Boolean(validationError)}
            disabled={loading}
            value={idInput}
            aria-describedby={validationError ? "inspect-org-id-error" : undefined}
            onChange={(event) => {
              setIdInput(event.target.value);
              if (validationError) setValidationError("");
            }}
          />
        </Field>

        <Button
          type="submit"
          variant="primary"
          loading={loading}
          loadingLabel="Inspecting..."
          className="sm:mb-0.5 shrink-0"
        >
          {!loading && <FiSearch className="h-4 w-4" aria-hidden="true" />}
          Inspect status
        </Button>
      </form>

      {loading && (
        <div className="space-y-3" role="status" aria-live="polite">
          <Skeleton className="h-5 w-44" label="Loading organization status" />
          <Skeleton className="h-32 w-full" />
        </div>
      )}

      {!loading && lookupError && (
        <GlobalNoticeBanner
          variant="error"
          title="Organization inspection failed"
          message={lookupError}
        />
      )}

      {!loading && !lookupError && !orgStatus && (
        <div className="rounded-lg border border-line bg-surface-subtle p-4 text-sm text-ink-secondary">
          Enter an organization ID above (or inspect one from an approved request
          or newly created workspace) to view its current status, owner account
          state, and governance controls.
        </div>
      )}

      {!loading && orgStatus && (
        <div className="space-y-4">
          {recoveryResult && (
            <GlobalNoticeBanner
              variant="success"
              title="Ownership recovery completed"
              message={`Transferred ownership of Organization #${recoveryResult.organization_id} from User #${recoveryResult.previous_owner_user_id} (now ${recoveryResult.previous_owner_role}) to User #${recoveryResult.new_owner_user_id} (${recoveryResult.new_owner_role}).${recoveryResult.reason ? ` Reason: ${recoveryResult.reason}` : ""}`}
            />
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <h3 className="text-base font-bold text-ink break-words">
                {orgStatus.name}
              </h3>
              <span className="font-mono text-xs text-ink-muted">#{orgStatus.id}</span>
              <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
            </div>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={loading || actionLoading}
              onClick={() => onInspectById?.(orgStatus.id)}
            >
              <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh status
            </Button>
          </div>

          <dl className="divide-y divide-line border border-line rounded-lg text-sm overflow-hidden">
            <StatusMetadataRow label="Organization ID">
              <span className="font-mono text-xs">#{orgStatus.id}</span>
            </StatusMetadataRow>
            <StatusMetadataRow label="Name">{orgStatus.name}</StatusMetadataRow>
            <StatusMetadataRow label="Lifecycle status">
              <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
            </StatusMetadataRow>
            <StatusMetadataRow label="Created">
              {formatOrganizationDateTime(orgStatus.created_at)}
            </StatusMetadataRow>
            <StatusMetadataRow label="Current owner">
              {orgStatus.current_owner_user_id != null ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span>User #{orgStatus.current_owner_user_id}</span>
                  <Badge variant={orgStatus.current_owner_is_active ? "success" : "danger"}>
                    {orgStatus.current_owner_is_active ? "Active account" : "Inactive account"}
                  </Badge>
                </div>
              ) : (
                <span className="text-ink-muted">No current owner assigned</span>
              )}
            </StatusMetadataRow>
            {orgStatus.suspended_at && (
              <StatusMetadataRow label="Suspended">
                {formatOrganizationDateTime(orgStatus.suspended_at)}
                {orgStatus.suspended_by != null ? ` by Admin User #${orgStatus.suspended_by}` : ""}
              </StatusMetadataRow>
            )}
            {orgStatus.reactivated_at && (
              <StatusMetadataRow label="Last reactivated">
                {formatOrganizationDateTime(orgStatus.reactivated_at)}
                {orgStatus.reactivated_by != null ? ` by Admin User #${orgStatus.reactivated_by}` : ""}
              </StatusMetadataRow>
            )}
          </dl>

          <div className="pt-2 border-t border-line flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              {allowSuspend && (
                <Button
                  type="button"
                  variant="danger"
                  disabled={actionLoading}
                  onClick={() => onRequestSuspend?.(orgStatus)}
                >
                  <FiPauseCircle className="h-4 w-4" aria-hidden="true" />
                  Suspend organization
                </Button>
              )}

              {allowReactivate && (
                <Button
                  type="button"
                  variant="primary"
                  disabled={actionLoading}
                  onClick={() => onRequestReactivate?.(orgStatus)}
                >
                  <FiPlayCircle className="h-4 w-4" aria-hidden="true" />
                  Reactivate organization
                </Button>
              )}

              <Button
                type="button"
                variant="secondary"
                disabled={actionLoading || !recoveryCheck.eligible}
                onClick={() => onRequestRecoverOwnership?.(orgStatus)}
              >
                <FiShield className="h-4 w-4" aria-hidden="true" />
                Recover ownership
              </Button>
            </div>

            {!recoveryCheck.eligible && (
              <p className="text-xs text-ink-muted leading-snug">
                Ownership recovery unavailable: {recoveryCheck.reason}
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
