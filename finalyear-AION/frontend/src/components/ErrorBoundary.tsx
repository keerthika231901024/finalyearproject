import { Component, type ErrorInfo, type ReactNode } from "react";

type State = { error: Error | null };

/** Shows what went wrong instead of a blank window, with a way to recover. */
export default class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("AION interface error", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div style={{ padding: 32, fontFamily: "sans-serif", color: "#e2e8f0", background: "#0b1118", minHeight: "100vh" }}>
        <h1 style={{ fontSize: 20, marginBottom: 8 }}>AION hit a problem showing this page</h1>
        <p style={{ color: "#94a3b8", marginBottom: 16 }}>{this.state.error.message}</p>
        <button
          onClick={() => { window.location.hash = "#/assistant"; window.location.reload(); }}
          style={{ padding: "8px 14px", borderRadius: 8, border: "1px solid #4dc9ff", background: "transparent", color: "#4dc9ff", cursor: "pointer" }}
        >
          Reload AION
        </button>
      </div>
    );
  }
}
