import assert from "node:assert/strict";
import test from "node:test";
import {
  RIVE_EMPTY_STATE_PRESETS,
  getRivePresetConfig,
  resolveRiveAssetUrl,
  shouldRenderRive,
} from "./riveAssets.js";

test("getRivePresetConfig returns supported presets and null for unknown presets", () => {
  for (const presetKey of [
    "empty-jobs",
    "empty-search",
    "empty-resumes",
    "empty-batches",
    "empty-screening",
  ]) {
    const config = getRivePresetConfig(` ${presetKey.toUpperCase()} `);
    assert.equal(config, RIVE_EMPTY_STATE_PRESETS[presetKey]);
    assert.equal(config.stateMachine, "State Machine 1");
  }

  assert.equal(getRivePresetConfig("unknown-preset"), null);
  assert.equal(getRivePresetConfig(""), null);
  assert.equal(getRivePresetConfig(null), null);
});

test("resolveRiveAssetUrl prioritizes explicit src, resolves bundled files by suffix, and returns null when missing", () => {
  const bundledAssets = {
    "../../assets/rive/empty-jobs.riv": "/assets/empty-jobs-123.riv",
    "../../assets/rive/empty-resumes.riv": "/assets/empty-resumes-456.riv",
  };

  assert.equal(
    resolveRiveAssetUrl({
      preset: "empty-jobs",
      src: " /custom/animation.riv ",
      bundledAssets,
    }),
    "/custom/animation.riv",
  );

  assert.equal(
    resolveRiveAssetUrl({
      preset: "empty-jobs",
      bundledAssets,
    }),
    "/assets/empty-jobs-123.riv",
  );

  assert.equal(
    resolveRiveAssetUrl({
      preset: "empty-search",
      bundledAssets,
    }),
    null,
  );

  assert.equal(
    resolveRiveAssetUrl({
      preset: "unknown",
      bundledAssets,
    }),
    null,
  );
});

test("shouldRenderRive enforces client-only, reduced-motion, resolvedSrc, and error guards", () => {
  assert.equal(
    shouldRenderRive({
      isClient: true,
      reducedMotion: false,
      resolvedSrc: "/assets/empty-jobs.riv",
      hasLoadError: false,
    }),
    true,
  );

  assert.equal(
    shouldRenderRive({
      isClient: false,
      reducedMotion: false,
      resolvedSrc: "/assets/empty-jobs.riv",
      hasLoadError: false,
    }),
    false,
  );

  assert.equal(
    shouldRenderRive({
      isClient: true,
      reducedMotion: true,
      resolvedSrc: "/assets/empty-jobs.riv",
      hasLoadError: false,
    }),
    false,
  );

  assert.equal(
    shouldRenderRive({
      isClient: true,
      reducedMotion: false,
      resolvedSrc: null,
      hasLoadError: false,
    }),
    false,
  );

  assert.equal(
    shouldRenderRive({
      isClient: true,
      reducedMotion: false,
      resolvedSrc: "/assets/empty-jobs.riv",
      hasLoadError: true,
    }),
    false,
  );
});
