import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OwnersTab } from "./workspace/OwnersTab";
import type { Owner, ProjectMember } from "../types/api";

const SAMPLE_OWNERS: Owner[] = [
  {
    id: "o1",
    project_id: "p1",
    user_id: "u1",
    display_name: "Owner A",
    contact_reference: "+91-9000000001",
    ownership_share: 25,
    preferred_plot_area_sqm: 1350,
    ownership_verification_status: "unverified",
    supporting_record_reference: null,
    status: "active",
    created_at: "2026-12-11T00:00:00Z",
    updated_at: "2026-12-11T00:00:00Z",
    current_preferences: [],
  },
];

const SAMPLE_MEMBERS: ProjectMember[] = [
  {
    id: "m1",
    project_id: "p1",
    user_id: "u1",
    display_name: "Owner A",
    email: "a@example.com",
    role: "project_owner",
    is_required_approver: true,
    invitation_status: "active",
    created_at: "2026-12-11T00:00:00Z",
  },
];

describe("OwnersTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("prevents marking free-text special_notes as hard constraint and saves preference revision", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          owner_id: "o1",
          current_version: 1,
          current_preferences: [],
          history: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText(/25\.0% entered \(75\.0% unallocated\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Unverified ownership/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Edit preferences/i }));

    const typeSelect = screen.getByLabelText(/Preference type/i);
    const hardCheckbox = screen.getByRole("checkbox");

    fireEvent.change(typeSelect, { target: { value: "special_notes" } });
    expect(hardCheckbox).toBeDisabled();

    fireEvent.change(typeSelect, { target: { value: "road_access" } });
    expect(hardCheckbox).not.toBeDisabled();
    fireEvent.click(hardCheckbox);
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));
    fireEvent.click(screen.getByRole("button", { name: /Save Revision v1/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
  });

  it("submits multiple owners together", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify([]), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Add multiple owners" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Owner 1 name" }), {
      target: { value: "Owner B" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Owner 2 name" }), {
      target: { value: "Owner C" },
    });
    fireEvent.change(screen.getAllByLabelText("Ownership share", { selector: "input" })[0], {
      target: { value: "60" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add 2 owners" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
    const [, options] = fetchMock.mock.calls[0];
    expect(fetchMock.mock.calls[0][0]).toContain("/projects/p1/owners/bulk");
    expect(JSON.parse(String(options?.body))).toMatchObject({
      owners: [
        { display_name: "Owner B", ownership_share: 60 },
        { display_name: "Owner C", ownership_share: null },
      ],
    });
  });

  it("blocks bulk share submissions exceeding 100% combined project total", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Add multiple owners" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Owner 1 name" }), {
      target: { value: "Owner B" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Owner 2 name" }), {
      target: { value: "Owner C" },
    });
    const shareInputs = screen.getAllByLabelText("Ownership share", { selector: "input" });
    fireEvent.change(shareInputs[0], { target: { value: "50" } });
    fireEvent.change(shareInputs[1], { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "Add 2 owners" }));

    expect(
      await screen.findByText(/Combined ownership shares would total 115\.00%, exceeding 100%/i),
    ).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("collects preferred location, water access, agricultural use, and road distance requirements", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          owner_id: "o1",
          current_version: 1,
          current_preferences: [],
          history: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Edit preferences/i }));
    const typeSelect = screen.getByLabelText(/Preference type/i);
    const valueInput = screen.getByLabelText(/Preference value/i);

    fireEvent.change(typeSelect, { target: { value: "preferred_location" } });
    fireEvent.change(valueInput, { target: { value: "north" } });
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));

    fireEvent.change(typeSelect, { target: { value: "water_access" } });
    fireEvent.change(valueInput, { target: { value: "canal" } });
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));

    fireEvent.change(typeSelect, { target: { value: "agricultural_use" } });
    fireEvent.change(valueInput, { target: { value: "orchard" } });
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));

    fireEvent.change(typeSelect, { target: { value: "distance_from_road_m" } });
    fireEvent.change(valueInput, { target: { value: "10-35" } });
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));

    fireEvent.click(screen.getByRole("button", { name: /Save Revision v1/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });
    const [, init] = fetchMock.mock.calls[0];
    const submitted = JSON.parse(String(init?.body)) as {
      preferences: Array<{ preference_type: string; value_json: Record<string, unknown> }>;
    };
    expect(submitted.preferences.map((p) => [p.preference_type, p.value_json])).toEqual([
      ["preferred_location", { zone: "north" }],
      ["water_access", { preferred: true, source: "canal" }],
      ["agricultural_use", { intended_use: "orchard" }],
      ["distance_from_road_m", { min_m: 10, max_m: 35 }],
    ]);
  });

  it("ranks preferences with Move up, separates essential vs flexible, and saves constraint explanation", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          owner_id: "o1",
          current_version: 1,
          current_preferences: [],
          history: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    const ownerWithSavedPrefs = {
      ...SAMPLE_OWNERS[0],
      current_preferences: [
        {
          id: "pref-1",
          owner_id: "o1",
          version: 1,
          is_current: true,
          preference_type: "road_access" as const,
          value_json: { access: "direct_road" },
          priority: "must_have" as const,
          priority_rank: 1,
          weight: 5,
          is_hard_constraint: true,
          rationale: "Tractor entry required",
          source: "owner_submitted" as const,
          created_by: "u1",
          created_at: "2026-12-13T00:00:00Z",
        },
      ],
    };

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={[ownerWithSavedPrefs]}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText(/Essential Requirements \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Reason:\s*Tractor entry required/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Edit preferences/i }));

    const typeSelect = screen.getByLabelText(/Preference type/i);
    const valueInput = screen.getByLabelText(/Preference value/i);
    const rationaleInput = screen.getByLabelText(/Constraint explanation/i);

    fireEvent.change(typeSelect, { target: { value: "corner_plot" } });
    fireEvent.change(valueInput, { target: { value: "true" } });
    fireEvent.change(rationaleInput, { target: { value: "Nice open light if available" } });
    fireEvent.click(screen.getByRole("button", { name: /\+ Add item/i }));

    // Reorder #2 corner_plot up to rank #1
    fireEvent.click(screen.getByRole("button", { name: "Move rank #2 up" }));
    fireEvent.click(screen.getByRole("button", { name: /Save Revision v2/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });
    const [, init] = fetchMock.mock.calls[0];
    const submitted = JSON.parse(String(init?.body)) as {
      preferences: Array<{
        preference_type: string;
        priority_rank: number;
        rationale: string;
      }>;
    };
    expect(submitted.preferences).toMatchObject([
      {
        preference_type: "corner_plot",
        priority_rank: 1,
        rationale: "Nice open light if available",
      },
      {
        preference_type: "road_access",
        priority_rank: 2,
        rationale: "Tractor entry required",
      },
    ]);
  });

  it("runs and displays Requirement Analysis showing conflicts, compatibility, missing items, and priority summary", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          project_id: "p1",
          readiness_status: "conflicts_detected",
          readiness_message: "Detected 1 potential conflict across 2 owners.",
          active_owner_count: 2,
          owners_with_preferences_count: 1,
          available_area_sqm: 4000,
          available_area_source: "parcel_geometry",
          reserved_area_sqm: 400,
          compatible_items: [
            {
              title: "Aligned internal road-access needs",
              owner_names: ["Owner A", "Owner B"],
              explanation: "Both owners prioritize direct internal road access.",
            },
          ],
          conflicts: [
            {
              severity: "hard_conflict",
              conflict_type: "competing_location_zone",
              owner_names: ["Owner A", "Owner B"],
              description: "2 owners all requested the 'north' parcel zone.",
              suggested_resolution: "Split north road edge or adjust rank trade-offs.",
            },
          ],
          missing_or_unclear: [
            {
              scope: "owner",
              owner_name: "Owner B",
              issue: "Ownership share percentage is unknown / missing.",
              severity: "warning",
              recommended_action: "Enter ownership % in Owners tab.",
            },
          ],
          owner_summaries: [
            {
              owner_id: "o1",
              display_name: "Owner A",
              ownership_share: 25,
              ownership_verification_status: "unverified",
              essential_count: 1,
              flexible_count: 0,
              priorities: [
                {
                  rank: 1,
                  preference_type: "preferred_location",
                  summary: "Preferred zone: north",
                  priority: "must_have",
                  weight: 4,
                  is_hard_constraint: true,
                  rationale: "Roadside store access",
                },
              ],
              missing_notes: [],
            },
          ],
          disclaimer: "Provisional requirement comparison only.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Analyze Requirements" }));

    expect(await screen.findByText(/Conflicts Detected/i)).toBeInTheDocument();
    expect(
      screen.getByText(/2 owners all requested the 'north' parcel zone\./i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Aligned internal road-access needs/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Owner B: Ownership share percentage is unknown \/ missing\./i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Transparent Owner Priority Summary/i)).toBeInTheDocument();
    expect(screen.getByText(/Preferred zone: north/i)).toBeInTheDocument();
  });

  it("allows inline target area editing directly on owner cards", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ ...SAMPLE_OWNERS[0], preferred_plot_area_sqm: 1850 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const onRefresh = vi.fn().mockResolvedValue(undefined);

    render(
      <OwnersTab
        token="tok"
        projectId="p1"
        currentUserId="u1"
        currentUserRole="project_owner"
        unitSystem="metric"
        owners={SAMPLE_OWNERS}
        members={SAMPLE_MEMBERS}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText(/Targets set: 1\/1/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit target area" }));

    const targetInput = screen.getByLabelText(/Target area \(m²\) for Owner A/i);
    fireEvent.change(targetInput, { target: { value: "1850" } });
    fireEvent.click(screen.getByRole("button", { name: "Save target" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe("PATCH");
  });
});
