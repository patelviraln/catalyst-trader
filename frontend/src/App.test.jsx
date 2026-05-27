import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import App from "./App";

// ── EventSource mock — captures handlers so the test can drive lifecycle ─────

class MockEventSource {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 2;
  static instances = [];

  constructor(url) {
    this.url = url;
    this.readyState = MockEventSource.OPEN;
    this.listeners = {};
    this.onerror = null;
    this.onmessage = null;
    this.onopen = null;
    MockEventSource.instances.push(this);
  }

  addEventListener(event, handler) {
    (this.listeners[event] ||= []).push(handler);
  }

  removeEventListener(event, handler) {
    this.listeners[event] = (this.listeners[event] || []).filter(h => h !== handler);
  }

  emit(event, data) {
    const handlers = this.listeners[event] || [];
    handlers.forEach(h => h({ data: typeof data === "string" ? data : JSON.stringify(data) }));
  }

  close() {
    this.readyState = MockEventSource.CLOSED;
  }
}

// Helper: returns a fetch mock that resolves /health green and others 404.
function makeFetchMock() {
  return vi.fn(url => {
    if (typeof url === "string" && url.includes("/health")) {
      return Promise.resolve({ ok: true, json: async () => ({ status: "ok" }) });
    }
    return Promise.resolve({ ok: false, status: 404, json: async () => ({}) });
  });
}

describe("App — SSE error handling", () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.stubGlobal("EventSource", MockEventSource);
    vi.stubGlobal("fetch", makeFetchMock());
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("shows the error banner when the SSE connection drops mid-scan", async () => {
    render(<App />);

    // Wait for initial /health probe + cached/history/config fetches to settle
    // before interacting (otherwise act() warnings about late state updates).
    const refresh = await screen.findByRole("button", { name: /refresh scan/i });
    await act(async () => { await Promise.resolve(); });

    // Kick off a scan — App should open an EventSource against /scan/stream.
    fireEvent.click(refresh);

    await waitFor(() => {
      expect(MockEventSource.instances.length).toBe(1);
    });
    const es = MockEventSource.instances[0];
    expect(es.url).toBe("/scan/stream");

    // Simulate a network drop: readyState becomes CLOSED and onerror fires.
    // Before the C1 fix, dispatch(s => ...) silently no-op'd and no banner appeared.
    act(() => {
      es.readyState = MockEventSource.CLOSED;
      es.onerror?.();
    });

    expect(
      await screen.findByText(/connection lost/i)
    ).toBeInTheDocument();
  });

  it("uses the SSE 'error' event detail when the backend emits one", async () => {
    render(<App />);
    const refresh = await screen.findByRole("button", { name: /refresh scan/i });
    fireEvent.click(refresh);

    await waitFor(() => expect(MockEventSource.instances.length).toBe(1));
    const es = MockEventSource.instances[0];

    act(() => {
      es.emit("error", { detail: "yfinance unreachable" });
    });

    expect(await screen.findByText(/yfinance unreachable/i)).toBeInTheDocument();
  });

  it("does NOT show the connection-lost banner after a successful complete event", async () => {
    render(<App />);
    const refresh = await screen.findByRole("button", { name: /refresh scan/i });
    fireEvent.click(refresh);

    await waitFor(() => expect(MockEventSource.instances.length).toBe(1));
    const es = MockEventSource.instances[0];

    // Fire complete — handler closes the connection and clears loadingRef.
    act(() => {
      es.emit("complete", {
        picks: [],
        scanned_at: "2026-05-23T18:00:00Z",
        scan_duration_seconds: 1,
      });
    });

    // After close(), the browser's spec fires onerror with CLOSED.
    // Our guard (loadingRef === false) must suppress the banner.
    act(() => {
      es.onerror?.();
    });

    // No connection-lost banner should be visible.
    expect(screen.queryByText(/connection lost/i)).not.toBeInTheDocument();
  });
});
