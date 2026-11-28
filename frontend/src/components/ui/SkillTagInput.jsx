import { useState } from "react";
import { FiPlus, FiX } from "react-icons/fi";
import { addSkillsFromText } from "../../utils/jobDomain.js";
import Button from "./Button.jsx";

export default function SkillTagInput({
  id,
  value = [],
  onChange,
  disabled = false,
  invalid = false,
  placeholder = "Type a skill and press Enter or comma (e.g. Python, SQL)",
  listLabel = "Selected required skills",
  listName = "required skills list",
  describedBy,
}) {
  const [draft, setDraft] = useState("");
  const [liveMessage, setLiveMessage] = useState("");

  function commitDraft(rawText = draft) {
    const trimmed = rawText.trim();
    if (!trimmed) return;

    const next = addSkillsFromText(value, trimmed);
    const addedCount = next.length - value.length;

    if (addedCount > 0) {
      onChange(next);
      setLiveMessage(
        addedCount === 1
          ? `Added skill "${next[next.length - 1]}".`
          : `Added ${addedCount} skills.`,
      );
    } else {
      setLiveMessage(`"${trimmed}" is already in the ${listName}.`);
    }
    setDraft("");
  }

  function handleKeyDown(event) {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      commitDraft();
    }
  }

  function handleRemove(skillToRemove) {
    const next = value.filter((skill) => skill !== skillToRemove);
    onChange(next);
    setLiveMessage(`Removed skill "${skillToRemove}".`);
  }

  const borderClasses = invalid
    ? "border-danger-text"
    : "border-line-control hover:border-line-control-hover";

  return (
    <div className="space-y-2.5">
      <div className="flex flex-col sm:flex-row gap-2">
        <input
          id={id}
          type="text"
          value={draft}
          disabled={disabled}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          placeholder={placeholder}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          onBlur={() => {
            if (draft.trim()) commitDraft();
          }}
          className={[
            "control-input flex-1 min-w-0 min-h-10 sm:min-h-9.5 rounded-lg border bg-surface px-3.5 py-2 text-base sm:text-sm text-ink",
            "placeholder:text-ink-muted",
            "disabled:bg-surface-subtle disabled:text-ink-muted disabled:cursor-not-allowed disabled:shadow-none",
            borderClasses,
          ].join(" ")}
        />
        <Button
          type="button"
          variant="secondary"
          disabled={disabled || !draft.trim()}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => commitDraft()}
          className="shrink-0"
        >
          <FiPlus className="h-4 w-4" aria-hidden="true" />
          Add skill
        </Button>
      </div>

      {value.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label={listLabel}>
          {value.map((skill) => (
            <li key={skill} className="max-w-full">
              <span className="inline-flex items-center gap-1.5 max-w-full rounded-md border border-brand-border bg-brand-soft pl-2.5 pr-1 py-1 text-xs font-medium text-brand">
                <span className="break-words">{skill}</span>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => handleRemove(skill)}
                  aria-label={`Remove ${skill}`}
                  className="inline-flex h-6 w-6 items-center justify-center rounded hover:bg-brand/10 transition-colors shrink-0 disabled:opacity-50"
                >
                  <FiX className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}

      <span role="status" aria-live="polite" className="sr-only">
        {liveMessage}
      </span>
    </div>
  );
}
