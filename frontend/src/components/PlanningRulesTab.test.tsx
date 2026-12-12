import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PlanningRulesTab } from "./workspace/PlanningRulesTab";

describe("PlanningRulesTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("extracts cited rules, separates verbatim text vs interpretation, and promotes constraints", async () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined);
    const extractedRule = {
      id: "rule-1",
      project_id: "proj-1",
      rule_source_id: "src-1",
      source_title: "Municipal Bylaw 2025",
      jurisdiction: "District A",
      effective_date: "2025-04-01",
      section_citation: "Section 4.2",
      rule_category: "min_plot_area_sqm",
      extracted_value_json: { min_area_sqm: 450 },
      extracted_text: "Section 4.2: Minimum plot area 450 m2.",
      interpretation_note: "Parser summary: Minimum plot area = 450. Confirm against official bylaw.",
      provenance_status: "verified_rule_text",
      conflict_details: null,
      applied_constraint_id: null,
      created_at: "2026-12-11T00:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation((url, init) => {
      const s = String(url);
      const method = init?.method ?? "GET";
      if (s.endsWith("/rules") && method === "GET") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              project_id: "proj-1",
              sources: [],
              rules: [],
              missing_categories: ["min_plot_area_sqm"],
              conflicts_detected: 0,
              statutory_disclaimer: "Smart Division does NOT grant statutory approval.",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/rule-sources") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              project_id: "proj-1",
              sources: [],
              rules: [extractedRule],
              missing_categories: [],
              conflicts_detected: 0,
              statutory_disclaimer: "Smart Division does NOT grant statutory approval.",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (s.includes("/promote-constraint") && method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "con-1",
              project_id: "proj-1",
              type: "min_plot_area_sqm",
              parameters_json: { min_area_sqm: 450 },
              source: "rule_document",
              severity: "hard",
              enabled: true,
              created_by: "u1",
              created_at: "2026-12-11T00:00:00Z",
              updated_at: "2026-12-11T00:00:00Z",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });

    render(
      <PlanningRulesTab
        token="tok"
        projectId="proj-1"
        currentUserRole="project_owner"
        onRefresh={onRefresh}
      />,
    );

    expect(
      await screen.findByText(/Smart Division does NOT grant statutory approval/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save Source & Extract Provisions" }));
    expect(
      await screen.findByText(/Municipal Bylaw 2025 • Section 4.2 \(min_plot_area_sqm\)/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Apply to Hard Constraints" }));
    await waitFor(() => {
      expect(onRefresh).toHaveBeenCalledTimes(1);
    });
  });
});
