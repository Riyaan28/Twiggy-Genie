import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";

afterEach(() => {
  sessionStorage.clear();
  window.history.replaceState({}, "", "/");
  vi.unstubAllGlobals();
});

describe("catalogue navigation", () => {
  it("browses restaurants and opens an eligibility-labelled menu", async () => {
    sessionStorage.setItem("twiggy-token", "test-token");
    window.history.replaceState({}, "", "/restaurants");
    const restaurant = { id: "R001", name: "Chaat Hub", cuisine: "South Indian",
      rating: 4.7, travel_minutes: 10, description: "South Indian favourites" };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      const data = url.includes("/menu")
        ? { restaurant, dishes: [{ id: "D0001", name: "Dosa", price: 100,
            eta_minutes: 20, spice_level: 2, eligible: true, blocked_by: [], allergens: [] }] }
        : { restaurants: [restaurant], warnings: [] };
      return new Response(JSON.stringify(data), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "Chaat Hub" }));
    expect(await screen.findByRole("heading", { name: "Dosa" })).toBeInTheDocument();
    expect(screen.getByText("Suits your profile")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalled();
  });
});
