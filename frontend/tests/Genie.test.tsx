import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";

afterEach(() => { sessionStorage.clear(); window.history.replaceState({}, "", "/"); vi.unstubAllGlobals(); });

describe("Genie streaming UI", () => {
  it("creates a conversation, renders SSE text, and exposes approval controls", async () => {
    sessionStorage.setItem("twiggy-token", "test-token");
    window.history.replaceState({}, "", "/genie");
    const body = new ReadableStream({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(
          'event: message\ndata: {"text":"I found a preview."}\n\nevent: interrupt\ndata: {"kind":"approval","preview":{"total":343}}\n\nevent: done\ndata: {}\n\n',
        ));
        controller.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === "/api/conversations") return new Response(JSON.stringify({id: "conv-1"}), {status: 201});
      return new Response(body, {status: 200, headers: {"Content-Type": "text/event-stream"}});
    }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Message"), {target: {value: "dosa"}});
    fireEvent.click(screen.getByRole("button", {name: "Send"}));
    expect(await screen.findByText(/I found a preview/)).toBeInTheDocument();
    expect(screen.getByText(/Total ₹343/)).toBeInTheDocument();
    expect(screen.getByRole("button", {name: "Approve"})).toBeInTheDocument();
  });
});
