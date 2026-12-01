import { Component } from "react";

/**
 * Catches a render error in the page below it and shows a message instead of a blank screen.
 * App.jsx keys it by the active page, so navigating elsewhere resets it.
 */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
    this.handleRetry = this.handleRetry.bind(this);
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("Page error caught by ErrorBoundary:", error, info?.componentStack);
  }

  handleRetry() {
    this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <section className="lookup-page error-boundary" role="alert">
        <h1>Something went wrong on this page</h1>
        <p className="lookup-lead">
          This part of the app hit an unexpected error. Your other pages still work: pick one
          from the sidebar, or try this page again.
        </p>
        <p className="error-boundary-detail">{String(this.state.error?.message || this.state.error)}</p>
        <button type="button" className="lookup-button" onClick={this.handleRetry}>
          Try again
        </button>
      </section>
    );
  }
}
