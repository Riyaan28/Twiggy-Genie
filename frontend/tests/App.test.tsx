import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "../src/App";

describe("App shell", () => {
  it("provides a main landmark and skips the header controls", () => {
    render(<App />);
    expect(screen.getByRole("link", { name: "Twiggy home" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Sign in");
    screen.getByRole("link", { name: "Skip to main content" }).click();
    expect(screen.getByRole("main")).toHaveFocus();
  });
});
