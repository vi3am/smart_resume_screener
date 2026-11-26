import {
  FiAward,
  FiBriefcase,
  FiCompass,
  FiEye,
  FiShield,
  FiSliders,
} from "react-icons/fi";
import { getRoleProfile } from "../../utils/roleExperience.js";

const ICON_MAP = {
  award: FiAward,
  shield: FiShield,
  briefcase: FiBriefcase,
  eye: FiEye,
  sliders: FiSliders,
  compass: FiCompass,
};

const SIZE_CLASSES = {
  xs: "px-2 py-0.5 text-[11px] gap-1 leading-4",
  sm: "px-2.5 py-0.5 text-xs gap-1.5 leading-5",
};

export default function RoleBadge({
  role,
  size = "sm",
  showIcon = true,
  dot = false,
  soft = false,
  labelOverride,
  className = "",
}) {
  const profile = getRoleProfile(role);
  const Icon = ICON_MAP[profile.iconName] ?? FiCompass;
  const sizeClass = SIZE_CLASSES[size] ?? SIZE_CLASSES.sm;
  const paletteClass = soft ? profile.softPillClass : profile.pillClass;

  return (
    <span
      className={[
        "inline-flex items-center rounded-full border font-semibold whitespace-nowrap",
        sizeClass,
        paletteClass,
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {showIcon ? (
        <Icon className={size === "xs" ? "h-3 w-3 shrink-0" : "h-3.5 w-3.5 shrink-0"} aria-hidden="true" />
      ) : dot ? (
        <span
          className={`h-1.5 w-1.5 rounded-full shrink-0 ${profile.dotClass}`}
          aria-hidden="true"
        />
      ) : null}
      <span>{labelOverride ?? profile.label}</span>
    </span>
  );
}
