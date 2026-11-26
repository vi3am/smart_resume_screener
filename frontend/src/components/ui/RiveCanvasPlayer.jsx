import { Alignment, Fit, Layout, RuntimeLoader, useRive } from "@rive-app/react-canvas";
import riveWasmUrl from "@rive-app/canvas/rive.wasm?url";

RuntimeLoader.setWasmUrl(riveWasmUrl);

const DEFAULT_RIVE_LAYOUT = new Layout({
  fit: Fit.Contain,
  alignment: Alignment.Center,
});

function findStateMachineInput(riveInstance, stateMachineName, inputName) {
  if (
    !riveInstance
    || typeof riveInstance.stateMachineInputs !== "function"
    || !stateMachineName
    || !inputName
  ) {
    return null;
  }
  const inputs = riveInstance.stateMachineInputs(stateMachineName);
  if (!Array.isArray(inputs)) return null;
  return inputs.find((item) => item?.name === inputName) ?? null;
}

function setBooleanInput(riveInstance, stateMachineName, inputName, nextValue) {
  const input = findStateMachineInput(riveInstance, stateMachineName, inputName);
  if (input && "value" in input) {
    input.value = nextValue;
  }
}

function fireTriggerInput(riveInstance, stateMachineName, inputName) {
  const input = findStateMachineInput(riveInstance, stateMachineName, inputName);
  if (input && typeof input.fire === "function") {
    input.fire();
  }
}

export default function RiveCanvasPlayer({
  src,
  stateMachine = "State Machine 1",
  artboard,
  hoverInputName = "hover",
  clickInputName = "click",
  onLoadError,
  className = "h-24 w-24",
}) {
  const { rive, RiveComponent } = useRive({
    src,
    stateMachines: stateMachine,
    artboard: artboard || undefined,
    autoplay: true,
    layout: DEFAULT_RIVE_LAYOUT,
    onLoadError,
  });

  const hasHoverInput = typeof hoverInputName === "string" && hoverInputName.length > 0;
  const hasClickInput = typeof clickInputName === "string" && clickInputName.length > 0;

  return (
    <div
      className={className}
      aria-hidden="true"
      onMouseEnter={
        hasHoverInput ? () => setBooleanInput(rive, stateMachine, hoverInputName, true) : undefined
      }
      onMouseLeave={
        hasHoverInput ? () => setBooleanInput(rive, stateMachine, hoverInputName, false) : undefined
      }
      onClick={hasClickInput ? () => fireTriggerInput(rive, stateMachine, clickInputName) : undefined}
    >
      <RiveComponent className="h-full w-full" />
    </div>
  );
}
