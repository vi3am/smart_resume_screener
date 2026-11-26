/**
 * Pure preset registry and resolution helpers for Rive empty-state animations.
 *
 * Kept free of Vite-specific `import.meta.glob` syntax so native `node --test`
 * runs directly against this module without a bundler.
 */

export const RIVE_EMPTY_STATE_PRESETS = {
  "empty-jobs": {
    filename: "empty-jobs.riv",
    stateMachine: "State Machine 1",
    hoverInput: "hover",
    clickInput: "click",
    sizeClass: "h-24 w-24",
  },
  "empty-search": {
    filename: "empty-search.riv",
    stateMachine: "State Machine 1",
    hoverInput: "hover",
    clickInput: "click",
    sizeClass: "h-24 w-24",
  },
  "empty-resumes": {
    filename: "empty-resumes.riv",
    stateMachine: "State Machine 1",
    hoverInput: "hover",
    clickInput: "click",
    sizeClass: "h-24 w-24",
  },
  "empty-batches": {
    filename: "empty-batches.riv",
    stateMachine: "State Machine 1",
    hoverInput: "hover",
    clickInput: "click",
    sizeClass: "h-20 w-20",
  },
  "empty-screening": {
    filename: "empty-screening.riv",
    stateMachine: "State Machine 1",
    hoverInput: "hover",
    clickInput: "click",
    sizeClass: "h-24 w-24",
  },
};

export function getRivePresetConfig(preset) {
  if (typeof preset !== "string") return null;
  const key = preset.trim().toLowerCase();
  return RIVE_EMPTY_STATE_PRESETS[key] ?? null;
}

export function resolveRiveAssetUrl({ preset, src, bundledAssets = {} } = {}) {
  if (typeof src === "string" && src.trim()) {
    return src.trim();
  }

  const config = getRivePresetConfig(preset);
  if (!config || !bundledAssets || typeof bundledAssets !== "object") {
    return null;
  }

  const suffix = `/${config.filename}`;
  for (const [assetPath, assetUrl] of Object.entries(bundledAssets)) {
    if (
      (assetPath === config.filename || assetPath.endsWith(suffix))
      && typeof assetUrl === "string"
      && assetUrl.trim()
    ) {
      return assetUrl.trim();
    }
  }

  return null;
}

export function shouldRenderRive({
  isClient = false,
  reducedMotion = false,
  resolvedSrc = null,
  hasLoadError = false,
} = {}) {
  return Boolean(
    isClient === true
    && reducedMotion !== true
    && typeof resolvedSrc === "string"
    && resolvedSrc.trim().length > 0
    && hasLoadError !== true,
  );
}
