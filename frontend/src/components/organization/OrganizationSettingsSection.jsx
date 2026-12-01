import { useEffect, useRef, useState } from "react";
import { LuCheck, LuPencilLine, LuX } from "react-icons/lu";
import {
  canUpdateOrganization,
  validateOrganizationName,
} from "../../utils/organizationDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Input from "../ui/Input.jsx";

function getWorkspaceInitials(name) {
  const source = typeof name === "string" ? name.trim() : "";
  if (!source) return "OR";
  const parts = source.split(/[\s-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export default function OrganizationSettingsSection({
  organizationName = "",
  orgContext,
  submitting = false,
  serverError = "",
  defaultEditing = false,
  onSubmit,
}) {
  const [editing, setEditing] = useState(Boolean(defaultEditing));
  const [nameInput, setNameInput] = useState(organizationName);
  const [localError, setLocalError] = useState("");
  const inputRef = useRef(null);

  const allowUpdate = canUpdateOrganization(orgContext);
  const isEditing = editing || Boolean(serverError);
  const trimmedCurrent = organizationName.trim();
  const trimmedDraft = nameInput.trim();
  const unchanged = Boolean(trimmedCurrent) && trimmedDraft === trimmedCurrent;
  const hasUnsavedChanges = Boolean(trimmedDraft) && !unchanged;
  const activeError = localError || serverError;
  const previewName = trimmedDraft || trimmedCurrent || "Organization";

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
    }
  }, [editing]);

  function handleStartEdit() {
    if (!allowUpdate || submitting) return;
    setNameInput(organizationName);
    setLocalError("");
    setEditing(true);
  }

  function handleCancel() {
    if (submitting) return;
    setNameInput(organizationName);
    setLocalError("");
    setEditing(false);
  }

  function handleKeyDown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      handleCancel();
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!allowUpdate || submitting) return;

    const validation = validateOrganizationName(nameInput, organizationName);
    if (!validation.valid) {
      setLocalError(validation.error);
      return;
    }

    setLocalError("");
    await onSubmit?.(validation.value);
  }

  if (!isEditing) {
    return (
      <section
        className="surface-card rounded-[16px] px-5 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3.5"
        aria-labelledby="org-settings-heading"
      >
        <div className="flex items-center gap-3.5 min-w-0">
          <span
            className="h-10 w-10 rounded-[12px] bg-[#111111] text-white font-display font-semibold text-xs flex items-center justify-center shrink-0"
            aria-hidden="true"
          >
            {getWorkspaceInitials(trimmedCurrent || "Organization")}
          </span>
          <div className="min-w-0">
            <h2
              id="org-settings-heading"
              className="text-[11px] font-medium uppercase tracking-wider text-[#6b6b6b]"
            >
              Organization details
            </h2>
            <p className="text-[15px] font-semibold text-[#111111] tracking-[-0.01em] truncate mt-0.5">
              {trimmedCurrent || "Organization"}
            </p>
            <p className="text-xs text-[#6b6b6b] mt-0.5">
              Shown in the workspace switcher and across all member sessions.
            </p>
          </div>
        </div>

        <div className="shrink-0">
          <button
            type="button"
            disabled={!allowUpdate}
            onClick={handleStartEdit}
            className="inline-flex items-center gap-2 rounded-[12px] border border-[#e6e6e1] bg-[#f7f7f5] hover:bg-[#efefe9] hover:border-[#d8d8d2] px-3.5 py-2 text-[13px] font-medium text-[#111111] transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <LuPencilLine className="h-4 w-4 text-[#111111] shrink-0" aria-hidden="true" />
            <span>Rename</span>
          </button>
        </div>
      </section>
    );
  }

  return (
    <section
      className="surface-card rounded-[16px] overflow-hidden"
      aria-labelledby="org-settings-heading"
    >
      <form onSubmit={handleSubmit}>
        <div className="p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2
              id="org-settings-heading"
              className="text-[14px] font-semibold text-[#111111] tracking-[-0.01em]"
            >
              Organization details
            </h2>

            <div className="inline-flex items-center gap-2 rounded-full border border-[#e6e6e1] bg-[#fafaf8] pl-1 pr-2.5 py-0.5 max-w-full">
              <span
                className="h-5 w-5 rounded-full bg-[#111111] text-white font-display font-semibold text-[9px] flex items-center justify-center shrink-0"
                aria-hidden="true"
              >
                {getWorkspaceInitials(previewName)}
              </span>
              <span className="text-[11px] font-medium text-[#111111] truncate max-w-[200px]">
                {previewName}
              </span>
            </div>
          </div>

          {serverError && !localError && (
            <GlobalNoticeBanner
              variant="error"
              title="Unable to update organization"
              message={serverError}
            />
          )}

          <div className="max-w-xl">
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <label
                htmlFor="org-rename-input"
                className="block text-xs font-semibold text-[#3d3d3a]"
              >
                Organization name
                <span className="text-danger-text ml-0.5" aria-hidden="true">
                  *
                </span>
                <span className="sr-only"> (required)</span>
              </label>
              <span className="text-[11px] text-[#6b6b6b] tabular-nums">
                {nameInput.length} / 160
              </span>
            </div>

            <Field
              id="org-rename-input"
              error={localError}
              helpText="Shown in the workspace switcher and across all member sessions."
            >
              <Input
                ref={inputRef}
                id="org-rename-input"
                name="organization_name"
                type="text"
                value={nameInput}
                maxLength={160}
                disabled={!allowUpdate || submitting}
                invalid={Boolean(activeError)}
                onKeyDown={handleKeyDown}
                onChange={(event) => {
                  setNameInput(event.target.value);
                  if (localError) setLocalError("");
                }}
              />
            </Field>
          </div>
        </div>

        <div className="px-5 py-3 bg-[#fafaf8] border-t border-[#e6e6e1] flex flex-wrap items-center justify-between gap-3">
          <div>
            {hasUnsavedChanges ? (
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#111111]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#111111]" aria-hidden="true" />
                Unsaved changes
              </span>
            ) : (
              <span className="text-xs text-[#6b6b6b]">Press Esc to cancel</span>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={submitting}
              className="rounded-full! min-h-[34px] px-3.5 text-xs! border-[#e2e2dc]! bg-white! text-[#111111]! hover:bg-[#f2f2ee]! shadow-none!"
              onClick={handleCancel}
            >
              <LuX className="h-3.5 w-3.5" aria-hidden="true" />
              Cancel
            </Button>

            <Button
              type="submit"
              variant="primary"
              size="sm"
              className="rounded-full! min-h-[34px] px-4 text-xs! bg-[#111111]! hover:bg-black! text-white! shadow-none!"
              disabled={!allowUpdate || !trimmedDraft || unchanged}
              loading={submitting}
              loadingLabel="Saving..."
            >
              <LuCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Save name
            </Button>
          </div>
        </div>
      </form>
    </section>
  );
}
