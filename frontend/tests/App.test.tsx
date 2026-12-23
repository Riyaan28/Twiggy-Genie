import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../src/App";

describe("App shell", () => {
  it("renders Twiggy Genie heading", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Twiggy Genie" })).toBeInTheDocument();
  });
});
