import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
          'event: message\ndata: {"text":"I found a preview. **Review this.**"}\n\nevent: interrupt\ndata: {"kind":"approval","preview":{"total":343}}\n\nevent: done\ndata: {}\n\n',
        ));
        controller.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if(path === "/api/me/profile") return Response.json({profile:{diet:"veg",city:"Pune"}});
      if (path === "/api/cart") return Response.json({items: [], total: 0, version: 0});
      if (path === "/api/conversations") return new Response(JSON.stringify({id: "conv-1"}), {status: 201});
      return new Response(body, {status: 200, headers: {"Content-Type": "text/event-stream"}});
    }));
    render(<App />);
    fireEvent.change(screen.getByLabelText("Message"), {target: {value: "dosa"}});
    fireEvent.click(screen.getByRole("button", {name: "Send"}));
    expect(await screen.findByText(/I found a preview/)).toBeInTheDocument();
    expect(screen.getByText("Review this.", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByText(/Total ₹343/)).toBeInTheDocument();
    expect(screen.getByRole("button", {name: "Approve"})).toBeInTheDocument();
  });

  it("keeps voice input active through silence and lets the user stop it", async () => {
    sessionStorage.setItem("twiggy-token", "test-token");
    window.history.replaceState({}, "", "/genie");

    class MockSpeechRecognition {
      static instance: MockSpeechRecognition;
      lang = "";
      continuous = false;
      interimResults = false;
      onstart: (() => void) | null = null;
      onend: (() => void) | null = null;
      onerror: ((event: SpeechRecognitionErrorEvent) => void) | null = null;
      onresult: ((event: SpeechRecognitionEvent) => void) | null = null;
      start = vi.fn(() => this.onstart?.());
      stop = vi.fn(() => this.onend?.());
      abort = vi.fn();

      constructor() {
        MockSpeechRecognition.instance = this;
      }
    }

    vi.stubGlobal("SpeechRecognition", MockSpeechRecognition);
    render(<App />);
    fireEvent.click(await screen.findByRole("button", {name: "Speak your request"}));
    fireEvent.click(screen.getByRole("button", {name: "Speak your request"}));
    const recognition = MockSpeechRecognition.instance;

    expect(recognition.continuous).toBe(true);
    expect(recognition.interimResults).toBe(true);
    act(() => {
      recognition.onresult?.(Object.assign(new Event("result"), {
        resultIndex: 0,
        results: {
          0: Object.assign([{transcript: "Find dosa"}], {isFinal: true}),
          length: 1,
        },
      }));
    });
    expect(screen.getByLabelText("Message")).toHaveValue("Find dosa");

    act(() => {
      recognition.onerror?.(Object.assign(new Event("error"), {error: "no-speech"}));
      recognition.onend?.();
    });
    await waitFor(() => expect(recognition.start).toHaveBeenCalledTimes(2));

    act(() => {
      recognition.onerror?.(Object.assign(new Event("error"), {error: "network"}));
      recognition.onend?.();
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Reconnecting");
    await waitFor(() => expect(recognition.start).toHaveBeenCalledTimes(3));

    fireEvent.click(screen.getByRole("button", {name: "Stop voice input"}));
    expect(recognition.stop).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", {name: "Speak your request"})).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", {name: "Speak your request"}));
    act(() => {
      MockSpeechRecognition.instance.onerror?.(
        Object.assign(new Event("error"), {error: "not-allowed"}),
      );
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Microphone access is blocked");
  });
});
