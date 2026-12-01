import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  LuBuilding2,
  LuChevronDown,
  LuCompass,
  LuTriangleAlert,
} from "react-icons/lu";
import { useOrganization } from "../../hooks/useOrganization.js";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";

function getMonogram(name) {
  if (typeof name !== "string" || !name.trim()) return "O";
  return name.trim().charAt(0).toUpperCase();
}

export default function OrganizationSwitcher({
  idPrefix = "sidebar",
  onNavigate,
}) {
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
  const location = useLocation();
  const navigate = useNavigate();

  if (!hasOrganizations) {
    return (
      <div className="rounded-[14px] border border-dashed border-line-strong bg-[#fafaf8] p-3 space-y-2">
        <div className="flex items-center gap-2 text-ink">
          <span className="h-7 w-7 rounded-full bg-[#f2f2ee] text-[#595959] flex items-center justify-center shrink-0">
            <LuCompass className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <p className="text-xs font-semibold text-ink truncate">No workspace</p>
        </div>
        <Button
          as={Link}
          to="/onboarding"
          variant="secondary"
          size="sm"
          onClick={onNavigate}
          className="w-full"
        >
          Onboarding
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
      if (
        location.pathname !== "/jobs/new"
        && /^\/jobs\/[^/]+(?:\/edit)?\/?$/.test(location.pathname)
      ) {
        navigate("/jobs");
      }
      onNavigate?.();
    }
  }

  return (
    <div className="rounded-[12px] border border-[#e6e6e1] bg-[#fafaf8] p-2">
      <div className="flex items-center justify-between gap-2 mb-1.5 px-1">
        <label
          htmlFor={selectId}
          className="block text-[11px] font-semibold text-ink-muted"
        >
          Workspace
        </label>
        <div role="status" aria-live="polite" className="flex items-center gap-1.5 text-xs">
          {isSwitching ? (
            <span className="text-[#111111] font-medium">Switching...</span>
          ) : activeOrganization ? (
            isSuspended ? (
              <Badge variant="warning" dot>
                Suspended
              </Badge>
            ) : null
          ) : (
            <span className="text-[11px] text-warning-text font-medium">None selected</span>
          )}
        </div>
      </div>

      <div className="relative flex items-center">
        <span
          className={`pointer-events-none absolute left-1.5 top-1/2 -translate-y-1/2 h-7 w-7 rounded-[10px] flex items-center justify-center text-xs font-bold shrink-0 ${
            activeOrganization
              ? isSuspended
                ? "bg-warning-bg text-warning-text border border-warning-border"
                : "bg-[#111111] text-white"
              : "bg-[#f2f2ee] text-[#595959] border border-[#e6e6e1]"
          }`}
          aria-hidden="true"
        >
          {activeOrganization ? (
            isSuspended ? (
              <LuTriangleAlert className="h-3.5 w-3.5" />
            ) : (
              getMonogram(activeOrganization.name)
            )
          ) : (
            <LuBuilding2 className="h-3.5 w-3.5" />
          )}
        </span>

        <select
          id={selectId}
          value={activeOrganizationId ?? ""}
          onChange={handleChange}
          disabled={isSwitching}
          className="control-input w-full min-h-10 appearance-none rounded-[10px] border border-[#e6e6e1] bg-white hover:border-[#d0d0c9] py-1.5 pr-8 pl-10 text-sm font-semibold text-ink truncate transition-colors"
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
        <LuChevronDown
          className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-muted"
          aria-hidden="true"
        />
      </div>
    </div>
  );
}
