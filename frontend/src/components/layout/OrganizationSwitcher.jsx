import { Link, useNavigate } from "react-router-dom";
import { FiAlertTriangle, FiBriefcase, FiChevronDown, FiCompass } from "react-icons/fi";
import { useOrganization } from "../../hooks/useOrganization.js";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

function getMonogram(name) {
  if (typeof name !== "string" || !name.trim()) return "O";
  return name.trim().charAt(0).toUpperCase();
}

export default function OrganizationSwitcher({ idPrefix = "sidebar", onNavigate }) {
  const {
    organizations,
    hasOrganizations,
    activeOrganization,
    activeOrganizationId,
    isSwitching,
    suspendedOrganizations,
    selectOrganization,
    clearOrganizationSelection,
  } = useOrganization();
  const navigate = useNavigate();

  if (!hasOrganizations) {
    return (
      <div className="rounded-lg border border-dashed border-line-strong bg-surface p-3">
        <div className="flex items-center gap-2.5 text-ink">
          <span className="h-8 w-8 rounded-md bg-surface-subtle text-ink-muted flex items-center justify-center shrink-0">
            <FiCompass className="h-4 w-4" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="text-xs font-semibold text-ink">No organization</p>
            <p className="text-xs text-ink-muted truncate">Join or request access</p>
          </div>
        </div>
        <Button
          as={Link}
          to="/onboarding"
          variant="secondary"
          size="sm"
          onClick={onNavigate}
          className="mt-2.5 w-full"
        >
          Open onboarding
        </Button>
      </div>
    );
  }

  const selectId = `${idPrefix}-org-switcher`;
  const isSuspended = Boolean(
    activeOrganizationId && suspendedOrganizations[activeOrganizationId],
  );

  function handleChange(event) {
    const nextId = event.target.value;
    if (!nextId) {
      clearOrganizationSelection();
      navigate("/select-organization");
      onNavigate?.();
      return;
    }

    const ok = selectOrganization(nextId);
    if (ok) {
      onNavigate?.();
    }
  }

  return (
    <div className="rounded-xl border border-line bg-surface p-2.5 shadow-2xs">
      <div className="flex items-center justify-between gap-2 mb-1.5 px-1">
        <label
          htmlFor={selectId}
          className="block text-[11px] font-semibold text-ink-muted"
        >
          Workspace
        </label>
        <div role="status" aria-live="polite" className="flex items-center gap-1.5 text-xs">
          {isSwitching ? (
            <span className="text-brand font-medium">Switching...</span>
          ) : activeOrganization ? (
            <>
              {isSuspended ? (
                <Badge variant="warning" dot>
                  Suspended
                </Badge>
              ) : (
                <span className="text-[11px] font-medium text-ink-muted capitalize">
                  {activeOrganization.role}
                </span>
              )}
            </>
          ) : (
            <span className="text-[11px] text-warning-text font-medium">None selected</span>
          )}
        </div>
      </div>

      <div className="relative flex items-center">
        <span
          className={`pointer-events-none absolute left-1.5 top-1/2 -translate-y-1/2 h-7 w-7 rounded-[5px] flex items-center justify-center text-xs font-bold shrink-0 ${
            activeOrganization
              ? isSuspended
                ? "bg-warning-bg text-warning-text border border-warning-border"
                : "bg-brand-soft text-brand border border-brand-border"
              : "bg-surface-subtle text-ink-muted border border-line"
          }`}
          aria-hidden="true"
        >
          {activeOrganization ? (
            isSuspended ? (
              <FiAlertTriangle className="h-3.5 w-3.5" />
            ) : (
              getMonogram(activeOrganization.name)
            )
          ) : (
            <FiBriefcase className="h-3.5 w-3.5" />
          )}
        </span>

        <select
          id={selectId}
          value={activeOrganizationId ?? ""}
          onChange={handleChange}
          disabled={isSwitching}
          className="control-input w-full min-h-10 appearance-none rounded-lg border border-line bg-surface-subtle/50 hover:bg-surface hover:border-line-strong py-1.5 pr-8 pl-10 text-sm font-semibold text-ink truncate transition-colors"
        >
          <option value="">Select an organization...</option>
          {organizations.map((org) => {
            const suspendedTag = suspendedOrganizations[String(org.id)]
              ? " (Suspended)"
              : "";
            return (
              <option key={org.id} value={String(org.id)}>
                {org.name}
                {suspendedTag}
              </option>
            );
          })}
        </select>
        <FiChevronDown
          className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-muted"
          aria-hidden="true"
        />
      </div>
    </div>
  );
}
