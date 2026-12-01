import { Toaster as Sonner } from "sonner";
import {
  LuCircleAlert,
  LuCircleCheck,
  LuInfo,
  LuLoaderCircle,
  LuTriangleAlert,
} from "react-icons/lu";

export function Toaster(props) {
  return (
    <Sonner
      theme="light"
      className="toaster group"
      toastOptions={{
        style: {
          background: "var(--srs-surface)",
          color: "var(--srs-ink)",
          borderColor: "var(--srs-border)",
          borderRadius: "14px",
          boxShadow: "var(--shadow-dropdown)",
          fontFamily: "var(--raw-font-sans)",
          fontSize: "var(--text-sm)",
        },
        classNames: {
          description: "text-[#595959]",
          actionButton: "rounded-full bg-[#111111] text-white font-medium",
          cancelButton: "rounded-full bg-[#f2f2ee] text-[#595959]",
        },
      }}
      icons={{
        success: <LuCircleCheck className="h-4 w-4 text-[#059669]" aria-hidden="true" />,
        info: <LuInfo className="h-4 w-4 text-[#111111]" aria-hidden="true" />,
        warning: <LuTriangleAlert className="h-4 w-4 text-[#b45309]" aria-hidden="true" />,
        error: <LuCircleAlert className="h-4 w-4 text-[#dc2626]" aria-hidden="true" />,
        loading: <LuLoaderCircle className="h-4 w-4 animate-spin text-[#6b6b6b]" aria-hidden="true" />,
      }}
      style={{
        zIndex: "var(--z-toast)",
      }}
      {...props}
    />
  );
}

export default Toaster;
