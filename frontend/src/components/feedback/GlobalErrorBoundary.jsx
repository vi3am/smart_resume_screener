import { Component } from "react";
import { FiAlertTriangle, FiRefreshCw } from "react-icons/fi";
import Button from "../ui/Button.jsx";

export default class GlobalErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error?.message || "An unexpected interface error occurred.",
    };
  }

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <div className="min-h-dvh bg-canvas flex items-center justify-center p-6">
        <div className="surface-card max-w-lg w-full p-7" role="alert">
          <div className="flex items-start gap-3.5">
            <div className="h-10 w-10 rounded-lg bg-danger-bg border border-danger-border text-danger-text flex items-center justify-center shrink-0">
              <FiAlertTriangle className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0 flex-1">
              <h1 className="text-lg font-semibold text-ink">
                Something interrupted this view
              </h1>
              <p className="text-sm text-ink-secondary mt-1.5 leading-relaxed">
                {this.state.message}
              </p>
              <div className="mt-5 flex flex-wrap gap-3">
                <Button type="button" onClick={this.handleReload}>
                  <FiRefreshCw className="h-4 w-4" aria-hidden="true" />
                  Reload application
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }
}
