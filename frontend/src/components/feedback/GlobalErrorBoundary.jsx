import { Component } from "react";
import { LuHouse, LuRefreshCw, LuTriangleAlert } from "react-icons/lu";
import BrandMark from "../ui/BrandMark.jsx";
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

  componentDidCatch(error, errorInfo) {
    console.error("[GlobalErrorBoundary] Rendering failure:", error, errorInfo);
  }

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    const isDev = Boolean(import.meta.env?.DEV);

    return (
      <div className="min-h-dvh bg-[#f7f7f5] kd-dot-surface flex flex-col items-center justify-center p-6">
        <div
          className="w-full max-w-lg rounded-[24px] bg-white/95 backdrop-blur-md border border-[#e6e6e1] shadow-[0_24px_64px_-24px_rgba(17,17,17,0.12)] p-7 sm:p-9 text-center"
          role="alert"
        >
          <div className="inline-flex items-center gap-2 mb-5">
            <BrandMark size="sm" />
            <span className="font-display text-sm font-semibold text-[#111111] tracking-[-0.01em]">
              Screener
            </span>
          </div>

          <div className="mx-auto h-12 w-12 rounded-2xl bg-[#fef2f2] border border-[#fecaca] text-[#dc2626] flex items-center justify-center mb-4">
            <LuTriangleAlert className="h-5 w-5" aria-hidden="true" />
          </div>

          <h1 className="text-2xl sm:text-[26px] font-medium font-display text-[#111111] tracking-[-0.03em] leading-[1.15]">
            <span className="block text-[#6b6b6b] font-normal text-base mb-1">
              Unexpected error
            </span>
            Something went wrong.
          </h1>

          <p className="text-[13.5px] text-[#595959] mt-2.5 max-w-sm mx-auto leading-relaxed">
            This view ran into a rendering problem. Reload the page to restore your workspace session.
          </p>

          {isDev && this.state.message && (
            <p className="mt-4 rounded-[12px] bg-[#f7f7f5] border border-[#e6e6e1] px-3.5 py-2.5 font-mono text-xs text-[#595959] wrap-anywhere">
              {this.state.message}
            </p>
          )}

          <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
            <div className="kd-glow-wrap">
              <Button
                type="button"
                onClick={this.handleReload}
                className="min-h-10 rounded-full! bg-[#111111]! hover:bg-black! hover:-translate-y-px border-transparent! text-white! font-medium px-5 shadow-none!"
              >
                <LuRefreshCw className="h-4 w-4" aria-hidden="true" />
                Reload page
              </Button>
            </div>

            <a
              href="/"
              className="inline-flex items-center justify-center gap-2 min-h-10 rounded-full border border-[#e2e2dc] bg-white hover:bg-[#f7f7f5] px-5 text-xs font-medium text-[#111111] transition-colors"
            >
              <LuHouse className="h-3.5 w-3.5 text-[#595959]" aria-hidden="true" />
              Return home
            </a>
          </div>
        </div>
      </div>
    );
  }
}
