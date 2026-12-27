import { Component } from "react";

// Without this, one error while drawing a page leaves the whole window white.
export default class ErrorBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  // Opening another page clears the message. (Not a React key: that would rebuild every page on navigation.)
  componentDidUpdate(prev) {
    if (this.state.failed && prev.page !== this.props.page) this.setState({ failed: false });
  }

  componentDidCatch(error, info) {
    console.error("Page failed to render", error, info?.componentStack);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" style={{ padding: 40, textAlign: "center", fontFamily: "'Segoe UI', Arial, sans-serif", color: "#475569" }}>
        <div style={{ fontSize: 16, fontWeight: 700, marginBottom: 8 }}>Something went wrong on this page</div>
        <div style={{ fontSize: 13, marginBottom: 16 }}>Open another page, or reload.</div>
        <button onClick={() => window.location.reload()} style={{ padding: "8px 18px", fontSize: 13, fontWeight: 700, cursor: "pointer" }}>Reload</button>
      </div>
    );
  }
}
