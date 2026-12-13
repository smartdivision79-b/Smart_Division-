import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AssistantPanel } from "./AssistantPanel";
import type { LayoutSummary } from "../types/api";

const SAMPLE_LAYOUTS: LayoutSummary[] = [
  {
    id: "lay-1",
    project_id: "proj-1",
    parcel_id: "par-1",
    parcel_version_id: "pgv-1",
    name: "Option A — South Access Road",
    mode: "equal_area",
    shared_area_policy: "deduct_shared_first",
    status: "valid",
    version: 1,
    algorithm_version: "subdivision-engine-v1.0",
    parameters_json: {},
    seed: 42,
    is_locked: false,
    plot_count: 2,
    total_plots_area_sqm: 5400,
    total_roads_area_sqm: 600,
    created_at: "2026-12-11T00:00:00Z",
    updated_at: "2026-12-11T00:00:00Z",
  },
];

describe("AssistantPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("submits prompts, renders pending confirmation action, and confirms execution", async () => {
    const onActionExecuted = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();

    vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
      const s = String(url);
      const method = init?.method ?? "GET";
      if (s.includes("/assistant/messages") && method === "GET") {
        return Promise.resolve(
          new Response(JSON.stringify({ conversation_id: null, messages: [], actions: [] }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (s.includes("/assistant/messages") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              conversation_id: "conv-1",
              user_message: {
                id: "m1",
                conversation_id: "conv-1",
                role: "user",
                intent: "edit_request",
                content: "Move the access road to the north side",
                tool_trace: {},
                created_at: "2026-12-11T00:00:00Z",
              },
              assistant_message: {
                id: "m2",
                conversation_id: "conv-1",
                role: "assistant",
                intent: "edit_request",
                content: "Prepared north road proposal awaiting confirmation.",
                tool_trace: {
                  ai_provider: "openai",
                  ai_model: "gpt-4o-mini",
                  grounding_sources: ["parcel_version:pgv-1"],
                },
                created_at: "2026-12-11T00:00:00Z",
              },
              pending_action: {
                id: "act-1",
                project_id: "proj-1",
                conversation_id: "conv-1",
                requester_id: "u1",
                action_type: "request_layout_regeneration",
                payload_json: {
                  requested_change: { move_road_side: "north", road_width_m: 6 },
                },
                status: "pending_confirmation",
                confirmation: null,
                result_ref: null,
                created_at: "2026-12-11T00:00:00Z",
                updated_at: "2026-12-11T00:00:00Z",
              },
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/ai-actions/act-1/confirm") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              action: {
                id: "act-1",
                project_id: "proj-1",
                conversation_id: "conv-1",
                requester_id: "u1",
                action_type: "request_layout_regeneration",
                payload_json: {
                  requested_change: { move_road_side: "north", road_width_m: 6 },
                },
                status: "confirmed_executed",
                confirmation: { decision: "confirm" },
                result_ref: { primary_layout_id: "lay-2" },
                created_at: "2026-12-11T00:00:00Z",
                updated_at: "2026-12-11T00:00:00Z",
              },
              message: "Confirmed and generated 3 validated layout option(s).",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });

    render(
      <AssistantPanel
        token="tok"
        projectId="proj-1"
        layouts={SAMPLE_LAYOUTS}
        onActionExecuted={onActionExecuted}
        onClose={onClose}
      />,
    );

    const input = await screen.findByLabelText("Assistant prompt");
    fireEvent.change(input, { target: { value: "Move the access road to the north side" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(
      await screen.findByText("Prepared north road proposal awaiting confirmation."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Engine:\s*openai \(gpt-4o-mini\)/i)).toBeInTheDocument();
    expect(screen.getByText("Awaiting Confirmation")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Confirm & Execute" }));

    await waitFor(() => {
      expect(
        screen.getByText("Confirmed and generated 3 validated layout option(s)."),
      ).toBeInTheDocument();
    });
    expect(onActionExecuted).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Confirmed & Executed")).toBeInTheDocument();
  });
});
