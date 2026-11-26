import { Component, Suspense, lazy, useState, useSyncExternalStore } from "react";
import {
  getRivePresetConfig,
  resolveRiveAssetUrl,
  shouldRenderRive,
} from "../../utils/riveAssets.js";

const LOCAL_RIVE_ASSETS = import.meta.glob("../../assets/rive/*.riv", {
  eager: true,
  import: "default",
});

const RiveCanvasPlayer = lazy(() => import("./RiveCanvasPlayer.jsx"));

class RiveErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidUpdate(prevProps) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false });
    }
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}

const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

function subscribeClient() {
  return () => {};
}

function getClientSnapshot() {
  return true;
}

function getServerClientSnapshot() {
  return false;
}

function subscribeReducedMotion(onStoreChange) {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return () => {};
  }
  const media = window.matchMedia(REDUCED_MOTION_QUERY);
  if (typeof media.addEventListener === "function") {
    media.addEventListener("change", onStoreChange);
    return () => media.removeEventListener("change", onStoreChange);
  }
  media.addListener(onStoreChange);
  return () => media.removeListener(onStoreChange);
}

function getReducedMotionSnapshot() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia(REDUCED_MOTION_QUERY).matches;
}

function getServerReducedMotionSnapshot() {
  return false;
}

export default function RiveIllustration({
  preset,
  src,
  stateMachine,
  artboard,
  className,
  fallback = null,
}) {
  const isClient = useSyncExternalStore(
    subscribeClient,
    getClientSnapshot,
    getServerClientSnapshot,
  );
  const reducedMotion = useSyncExternalStore(
    subscribeReducedMotion,
    getReducedMotionSnapshot,
    getServerReducedMotionSnapshot,
  );
  const [failedSrc, setFailedSrc] = useState(null);

  const presetConfig = getRivePresetConfig(preset);
  const resolvedSrc = resolveRiveAssetUrl({
    preset,
    src,
    bundledAssets: LOCAL_RIVE_ASSETS,
  });

  const hasLoadError = Boolean(resolvedSrc && failedSrc === resolvedSrc);
  const canRenderRive = shouldRenderRive({
    isClient,
    reducedMotion,
    resolvedSrc,
    hasLoadError,
  });

  if (!canRenderRive) {
    return fallback;
  }

  const effectiveStateMachine =
    stateMachine ?? presetConfig?.stateMachine ?? "State Machine 1";
  const effectiveArtboard = artboard ?? presetConfig?.artboard;
  const effectiveHoverInput =
    presetConfig && "hoverInput" in presetConfig ? presetConfig.hoverInput : "hover";
  const effectiveClickInput =
    presetConfig && "clickInput" in presetConfig ? presetConfig.clickInput : "click";
  const effectiveClassName = className ?? presetConfig?.sizeClass ?? "h-24 w-24";

  return (
    <RiveErrorBoundary resetKey={resolvedSrc} fallback={fallback}>
      <Suspense fallback={fallback}>
        <RiveCanvasPlayer
          src={resolvedSrc}
          stateMachine={effectiveStateMachine}
          artboard={effectiveArtboard}
          hoverInputName={effectiveHoverInput}
          clickInputName={effectiveClickInput}
          className={effectiveClassName}
          onLoadError={() => setFailedSrc(resolvedSrc)}
        />
      </Suspense>
    </RiveErrorBoundary>
  );
}
