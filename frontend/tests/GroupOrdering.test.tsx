import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { GroupLanding, SharedGroup } from "../src/components/GroupOrdering";

const groupId = "20000000-0000-4000-8000-000000000001";
const participantId = "30000000-0000-4000-8000-000000000001";
const invitePath = "/group/" + "a".repeat(40);
const membership = {
  group_id: groupId,
  restaurant: { id: "R001", name: "Chaat Hub" },
  participant_id: participantId,
  is_leader: true,
  status: "OPEN",
};

afterEach(() => {
  sessionStorage.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("group ordering", () => {
  it("restores the host invite link after navigating away and back", async () => {
    const cart = {
      group_id: groupId,
      restaurant: { id: "R001", name: "Chaat Hub" },
      status: "CANCELLED",
      version: 1,
      expires_at: "2026-12-28T00:00:00Z",
      participants: [{
        participant_id: participantId,
        display_name: "Host",
        is_host: true,
        items: [],
        subtotal: 0,
        checked: false,
      }],
      total: 0,
      budget_cap_total: null,
      per_person_cap: null,
      viewer_participant_id: participantId,
    };
    const payload = new TextEncoder().encode(`id: 1\nevent: shared_cart\ndata: ${JSON.stringify(cart)}\n\n`);
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new ReadableStream({
      start(controller) { controller.enqueue(payload); },
    }), { headers: { "Content-Type": "text/event-stream" } })));

    render(<MemoryRouter initialEntries={[{ pathname: `/groups/${groupId}`, state: { invitePath } }]}>
      <nav><Link to="/other">Other tab</Link></nav>
      <Routes>
        <Route path="/groups/:groupId" element={<SharedGroup token="test-token" />} />
        <Route path="/other" element={<Link to={`/groups/${groupId}`}>Group order</Link>} />
      </Routes>
    </MemoryRouter>);

    const inviteInput = await screen.findByLabelText("Share this group link");
    expect(inviteInput).toHaveValue(window.location.origin + invitePath);
    await waitFor(() => expect(sessionStorage.getItem("group-invite:" + groupId)).toBe(invitePath));
    fireEvent.click(screen.getByRole("link", { name: "Other tab" }));
    fireEvent.click(screen.getByRole("link", { name: "Group order" }));

    expect(await screen.findByLabelText("Share this group link")).toHaveValue(window.location.origin + invitePath);
  });

  it("cancels an active group for everyone and removes it from the list", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") return new Response(null, { status: 204 });
      return new Response(JSON.stringify([membership]), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(<MemoryRouter><GroupLanding token="test-token" /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "Remove Chaat Hub group" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      `/api/groups/${groupId}/cancel`,
      expect.objectContaining({ method: "POST" }),
    ));
    expect(await screen.findByText("Groups you create or join with this account appear here.")).toBeInTheDocument();
  });
});
