import { Toaster as Sonner } from "sonner";
import {
  FiAlertCircle,
  FiAlertTriangle,
  FiCheckCircle,
  FiInfo,
  FiLoader,
} from "react-icons/fi";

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
          borderRadius: "var(--radius-md)",
          boxShadow: "var(--shadow-dropdown)",
          fontFamily: "var(--raw-font-sans)",
          fontSize: "var(--text-sm)",
        },
        classNames: {
          description: "text-ink-muted",
          actionButton: "bg-brand text-white font-medium",
          cancelButton: "bg-surface text-ink-muted",
        },
      }}
      icons={{
        success: <FiCheckCircle className="h-4 w-4 text-success-text" aria-hidden="true" />,
        info: <FiInfo className="h-4 w-4 text-info-text" aria-hidden="true" />,
        warning: <FiAlertTriangle className="h-4 w-4 text-warning-text" aria-hidden="true" />,
        error: <FiAlertCircle className="h-4 w-4 text-danger-text" aria-hidden="true" />,
        loading: <FiLoader className="h-4 w-4 animate-spin text-ink-muted" aria-hidden="true" />,
      }}
      style={{
        zIndex: "var(--z-toast)",
      }}
      {...props}
    />
  );
}

export default Toaster;
