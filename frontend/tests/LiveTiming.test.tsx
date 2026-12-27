import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OrderTiming } from "../src/components/LiveTiming";
import type { components } from "../src/types/types.gen";

afterEach(() => vi.useRealTimers());

it("anchors delivery countdown to server time, including after reopening with a skewed clock", () => {
  vi.useFakeTimers({ toFake: ["Date", "performance", "setInterval", "clearInterval"] });
  vi.setSystemTime(new Date("2040-06-01T00:00:00Z"));
  const order = {
    status: "PREPARING",
    server_now: "2026-01-01T00:00:00Z",
    estimated_delivery_at: "2026-01-01T00:00:06Z",
    next_status: "OUT_FOR_DELIVERY",
    next_status_at: "2026-01-01T00:00:04Z",
    simulation: { time_scale: 1, mode: "realistic" },
  } as components["schemas"]["OrderView"];
  const view = render(<OrderTiming order={order} />);
  expect(screen.getByText(/Arrival in 6s/)).toBeVisible();
  act(() => { vi.advanceTimersByTime(2000); });
  expect(screen.getByText(/Arrival in 4s/)).toBeVisible();
  view.unmount();
  render(<OrderTiming order={{ ...order, server_now: "2026-01-01T00:00:04Z" }} />);
  expect(screen.getByText(/Arrival in 2s/)).toBeVisible();
  act(() => { vi.advanceTimersByTime(2000); });
  expect(screen.getByText(/Checking delivery status/)).toBeVisible();
  expect(screen.queryByText("Delivered")).not.toBeInTheDocument();
});
