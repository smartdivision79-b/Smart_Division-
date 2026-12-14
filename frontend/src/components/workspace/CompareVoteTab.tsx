import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  castVote,
  createChangeRequest,
  createComment,
  finalizeApproval,
  getLayoutComparison,
  getLayoutDetail,
  getProjectVotes,
  listApprovals,
  listChangeRequests,
  listComments,
  listRevisions,
  respondToChangeRequest,
} from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import type {
  ApprovalRecord,
  ChangeRequestItem,
  ChangeRequestStatus,
  CommentItem,
  LayoutComparison,
  LayoutDetail,
  LayoutSummary,
  ProjectMember,
  ProjectRole,
  RevisionItem,
  UnitSystem,
  VoteTally,
} from "../../types/api";
import { formatAreaFromSqm, formatLengthFromMeters } from "../../utils/units";
import { LayoutMap2D } from "../LayoutMap2D";

interface CompareVoteTabProps {
  token: string;
  projectId: string;
  currentUserId: string;
  currentUserRole: ProjectRole;
  unitSystem: UnitSystem;
  layouts: LayoutSummary[];
  members: ProjectMember[];
  onRefresh: () => Promise<void>;
}

const CONSENSUS_BADGE: Record<string, { label: string; cls: string }> = {
  no_approvers_configured: {
    label: "No required approvers set",
    cls: "border-slate-300 bg-slate-100 text-slate-700",
  },
  waiting_for_votes: {
    label: "Waiting for votes",
    cls: "border-amber-200 bg-amber-50 text-amber-800",
  },
  disagreement: {
    label: "Disagreement",
    cls: "border-orange-200 bg-orange-50 text-orange-800",
  },
  unanimous_ready: {
    label: "Unanimous — Ready to lock",
    cls: "border-sky-200 bg-sky-50 text-sky-800",
  },
  owners_agreed: {
    label: "Owners agreed",
    cls: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
};

export function CompareVoteTab({
  token,
  projectId,
  currentUserId,
  currentUserRole,
  unitSystem,
  layouts,
  members,
  onRefresh,
}: CompareVoteTabProps) {
  const { t } = useI18n();
  const [weights, setWeights] = useState({
    w_area: 0.25,
    w_access: 0.25,
    w_shape: 0.2,
    w_pref: 0.2,
    w_burden: 0.1,
  });

  const [comparison, setComparison] = useState<LayoutComparison | null>(null);
  const [sideDetails, setSideDetails] = useState<LayoutDetail[]>([]);
  const [tally, setTally] = useState<VoteTally | null>(null);
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([]);
  const [revisions, setRevisions] = useState<RevisionItem[]>([]);
  const [changeRequests, setChangeRequests] = useState<ChangeRequestItem[]>([]);

  const [crTitle, setCrTitle] = useState("");
  const [crCategory, setCrCategory] = useState("boundary_adjustment");
  const [crLayoutId, setCrLayoutId] = useState(layouts[0]?.id ?? "");
  const [crDescription, setCrDescription] = useState("");
  const [responseNotes, setResponseNotes] = useState<Record<string, string>>({});

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [highlightedOwnerId, setHighlightedOwnerId] = useState<string | null>(null);

  // Step 10 optional provisional valuation reference (only applied when reliable rate & source provided)
  const [ratePerSqmInput, setRatePerSqmInput] = useState("");
  const [valuationSourceInput, setValuationSourceInput] = useState("");
  const [valuationDateInput, setValuationDateInput] = useState("");
  const [appliedValuation, setAppliedValuation] = useState<
    { rate_per_sqm: number; valuation_source: string; valuation_date?: string } | undefined
  >(undefined);

  // Vote / comment / approval inputs
  const [voteLayoutId, setVoteLayoutId] = useState(layouts[0]?.id ?? "");
  const [voteRationale, setVoteRationale] = useState("");
  const [ackNotice, setAckNotice] = useState(true);
  const [commentBody, setCommentBody] = useState("");
  const [commentLayoutId, setCommentLayoutId] = useState(layouts[0]?.id ?? "");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [voteRes, commRes, appRes, revRes, crRes] = await Promise.all([
        getProjectVotes(token, projectId),
        listComments(token, projectId),
        listApprovals(token, projectId),
        listRevisions(token, projectId),
        listChangeRequests(token, projectId).catch(() => [] as ChangeRequestItem[]),
      ]);
      setTally(voteRes);
      setComments(commRes);
      setApprovals(appRes);
      setRevisions(revRes);
      setChangeRequests(Array.isArray(crRes) ? crRes : []);

      if (layouts.length > 0) {
        const anchorId = layouts[0].id;
        const compRes = await getLayoutComparison(token, anchorId, weights, appliedValuation);
        setComparison(compRes);
        const topTwo = layouts.slice(0, 2);
        const details = await Promise.all(
          topTwo.map((l) => getLayoutDetail(token, l.id)),
        );
        setSideDetails(details);
      } else {
        setComparison(null);
        setSideDetails([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load comparison & voting data.");
    } finally {
      setLoading(false);
    }
  }, [token, projectId, layouts, weights, appliedValuation]);

  useEffect(() => {
    if (!voteLayoutId && layouts.length > 0) setVoteLayoutId(layouts[0].id);
    if (!commentLayoutId && layouts.length > 0) setCommentLayoutId(layouts[0].id);
    if (!crLayoutId && layouts.length > 0) setCrLayoutId(layouts[0].id);
  }, [layouts, voteLayoutId, commentLayoutId, crLayoutId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const currentMember = members.find((m) => m.user_id === currentUserId);
  const isApprover = Boolean(currentMember?.is_required_approver);
  const canComment = currentUserRole !== "read_only_viewer";
  const canRespondChanges =
    currentUserRole === "project_owner" ||
    currentUserRole === "surveyor" ||
    currentUserRole === "professional_editor";

  async function handleSubmitChangeRequest(event: FormEvent) {
    event.preventDefault();
    if (!crTitle.trim() || !crDescription.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await createChangeRequest(token, projectId, {
        layout_id: crLayoutId || null,
        category: crCategory,
        title: crTitle.trim(),
        description: crDescription.trim(),
      });
      setCrTitle("");
      setCrDescription("");
      setNotice("Change request submitted with timestamp.");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit change request.");
    }
  }

  async function handleRespondChangeRequest(requestId: string, nextStatus: ChangeRequestStatus) {
    const note = (responseNotes[requestId] ?? "").trim();
    if (!note) {
      setError("Enter a response explanation before accepting, declining, or resolving a request.");
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await respondToChangeRequest(token, requestId, {
        status: nextStatus,
        response_note: note,
      });
      setResponseNotes((prev) => ({ ...prev, [requestId]: "" }));
      setNotice(`Change request marked ${nextStatus} with recorded decision and timestamp.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record response.");
    }
  }

  async function handleVote(event: FormEvent) {
    event.preventDefault();
    if (!voteLayoutId) return;
    setError(null);
    setNotice(null);
    const chosen = layouts.find((l) => l.id === voteLayoutId);
    try {
      const updated = await castVote(token, projectId, {
        layout_id: voteLayoutId,
        layout_version: chosen?.version,
        rationale: voteRationale,
      });
      setTally(updated);
      setVoteRationale("");
      setNotice("Vote recorded for the exact layout version.");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cast vote.");
    }
  }

  async function handleFinalize() {
    if (!tally?.unanimous_layout_id || !tally.unanimous_layout_version) return;
    setError(null);
    setNotice(null);
    try {
      await finalizeApproval(token, projectId, {
        layout_id: tally.unanimous_layout_id,
        layout_version: tally.unanimous_layout_version,
        acknowledge_notice: ackNotice,
      });
      setNotice("Owners agreed to this proposal in Smart Division. Exact layout version locked.");
      await onRefresh();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to lock unanimous approval.");
    }
  }

  async function handlePostComment(event: FormEvent) {
    event.preventDefault();
    if (!commentBody.trim()) return;
    setError(null);
    try {
      await createComment(token, projectId, {
        layout_id: commentLayoutId || null,
        body: commentBody,
      });
      setCommentBody("");
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to post comment.");
    }
  }

  if (layouts.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-600">
        Generate candidate subdivision layouts first before comparing fairness or voting.
      </div>
    );
  }

  const badge =
    CONSENSUS_BADGE[tally?.consensus_status ?? "waiting_for_votes"] ??
    CONSENSUS_BADGE.waiting_for_votes;

  return (
    <div className="space-y-6">
      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
        >
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      {/* Configurable Weights */}
      <section className="rounded-xl border border-slate-200 bg-slate-50 p-4">
        <h3 className="text-sm font-semibold text-slate-900">
          {t("workspaceModules.compareTitle")}
        </h3>
        <p className="mt-0.5 text-xs text-slate-600">
          Adjust criterion weights explicitly. Hard-constraint failures are always shown
          separately and are never hidden by soft preference averages.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-5 text-xs">
          {(
            [
              ["w_area", "Area deviation"],
              ["w_access", "Access / frontage"],
              ["w_shape", "Shape usability"],
              ["w_pref", "Soft preferences"],
              ["w_burden", "Shared burden"],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="block">
              <span className="font-medium text-slate-700">{label}</span>
              <input
                type="number"
                min={0}
                max={10}
                step={0.05}
                value={weights[key]}
                onChange={(e) =>
                  setWeights((prev) => ({ ...prev, [key]: Number(e.target.value) || 0 }))
                }
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1"
              />
            </label>
          ))}
        </div>

        {/* Step 10 Optional Reference Valuation Comparison (never fabricated) */}
        <div className="mt-4 rounded-lg border border-slate-200 bg-white p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h4 className="font-semibold text-slate-900">
                Optional Provisional Valuation Rate (Only When Reliable Data Exists)
              </h4>
              <p className="text-[11px] text-slate-500">
                Leave blank when reliable circle/market rates are unavailable—Smart Division never
                fabricates land prices.
              </p>
            </div>
            {appliedValuation && (
              <button
                type="button"
                onClick={() => {
                  setRatePerSqmInput("");
                  setValuationSourceInput("");
                  setValuationDateInput("");
                  setAppliedValuation(undefined);
                }}
                className="rounded border border-slate-300 px-2.5 py-1 text-[11px] text-slate-700 hover:bg-slate-50"
              >
                Clear Valuation Rate
              </button>
            )}
          </div>
          <div className="mt-2 grid gap-2 sm:grid-cols-4">
            <input
              type="number"
              min="0"
              step="any"
              aria-label="Reference rate per m2"
              value={ratePerSqmInput}
              onChange={(e) => setRatePerSqmInput(e.target.value)}
              placeholder="Rate / m² (e.g. 2500)"
              className="rounded border border-slate-300 px-2.5 py-1"
            />
            <input
              type="text"
              aria-label="Valuation rate source"
              value={valuationSourceInput}
              onChange={(e) => setValuationSourceInput(e.target.value)}
              placeholder="Source (e.g. Sub-Registrar Circle Rate)"
              className="rounded border border-slate-300 px-2.5 py-1 sm:col-span-2"
            />
            <div className="flex gap-2">
              <input
                type="date"
                aria-label="Valuation rate date"
                value={valuationDateInput}
                onChange={(e) => setValuationDateInput(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1"
              />
              <button
                type="button"
                onClick={() => {
                  const parsed = Number(ratePerSqmInput);
                  if (!Number.isFinite(parsed) || parsed <= 0 || !valuationSourceInput.trim()) {
                    setError(
                      "Enter both a positive rate per m² and its valuation source to compute provisional plot values.",
                    );
                    return;
                  }
                  setError(null);
                  setAppliedValuation({
                    rate_per_sqm: parsed,
                    valuation_source: valuationSourceInput.trim(),
                    valuation_date: valuationDateInput || undefined,
                  });
                }}
                className="shrink-0 rounded bg-slate-900 px-3 py-1 font-medium text-white hover:bg-slate-800"
              >
                Apply Rate
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Side-by-Side Map & Trade-off Comparison */}
      {loading && !comparison ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
          Computing fairness scorecards and consensus state...
        </div>
      ) : (
        comparison && (
          <section className="space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <h3 className="text-sm font-semibold text-slate-900">
                Side-by-Side Comparison & Trade-Offs
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-700">
                {comparison.comparison_explanations.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>

              <div className="mt-4 grid gap-4 md:grid-cols-2">
                {sideDetails.map((lay) => {
                  const sc = comparison.scorecards.find((s) => s.layout_id === lay.id);
                  return (
                    <div
                      key={lay.id}
                      className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3"
                    >
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-slate-900">
                          {lay.name} (v{lay.version})
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                            sc?.hard_constraint_status === "pass"
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-rose-100 text-rose-800"
                          }`}
                        >
                          Hard rules: {sc?.hard_constraint_status ?? lay.status}
                        </span>
                      </div>
                      <LayoutMap2D
                        layout={lay}
                        unitSystem={unitSystem}
                        highlightedOwnerId={highlightedOwnerId}
                        onHighlightOwner={setHighlightedOwnerId}
                      />
                      {sc && (
                        <div className="grid grid-cols-2 gap-2 rounded-lg bg-white p-2 text-[11px] sm:grid-cols-4">
                          <div>
                            <span className="text-slate-500">Soft mean</span>
                            <p className="font-semibold text-slate-900">
                              {String(sc.project_summary.weighted_soft_score_mean)} / 100
                            </p>
                          </div>
                          <div>
                            <span className="text-slate-500">Pref fulfillment</span>
                            <p className="font-semibold text-indigo-700">
                              {String(
                                sc.project_summary.overall_preference_match_mean ??
                                  sc.project_summary.weighted_soft_score_mean,
                              )}
                              %
                            </p>
                          </div>
                          <div>
                            <span className="text-slate-500">Avg frontage</span>
                            <p className="font-semibold text-slate-900">
                              {formatLengthFromMeters(
                                Number(sc.project_summary.mean_frontage_m),
                                unitSystem,
                              )}
                            </p>
                          </div>
                          <div>
                            <span className="text-slate-500">Valuation</span>
                            <p className="font-semibold text-slate-900">
                              {sc.project_summary.valuation_status === "provisional_rate_applied"
                                ? `${String(sc.project_summary.valuation_currency ?? "")} ${Number(
                                    sc.project_summary.min_estimated_value ?? 0,
                                  ).toLocaleString()}–${Number(
                                    sc.project_summary.max_estimated_value ?? 0,
                                  ).toLocaleString()} (Prov.)`
                                : "Not estimated"}
                            </p>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Per-owner criteria breakdown for anchor layout */}
            {comparison.scorecards[0] && (
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <h3 className="text-sm font-semibold text-slate-900">
                  Owner-by-Owner Scorecard ({comparison.scorecards[0].layout_name})
                </h3>
                <div className="mt-3 space-y-3">
                  {comparison.scorecards[0].owners.map((ownerCard) => (
                    <div
                      key={ownerCard.plot_id}
                      className="rounded-lg border border-slate-200 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">
                          {ownerCard.owner_name} — {ownerCard.plot_label} (
                          {formatAreaFromSqm(ownerCard.actual_area_sqm, unitSystem)})
                          {ownerCard.estimated_value !== null &&
                            ownerCard.estimated_value !== undefined && (
                              <span className="ml-2 rounded bg-sky-100 px-1.5 py-0.5 text-[11px] font-medium text-sky-900">
                                Est. Value: {ownerCard.valuation_currency ?? ""}{" "}
                                {ownerCard.estimated_value.toLocaleString()} (
                                {ownerCard.value_share_pct ?? 0}% share • Provisional)
                              </span>
                            )}
                        </span>
                        <span className="text-slate-700">
                          Pref match:{" "}
                          <strong>
                            {ownerCard.overall_preference_match_pct ?? ownerCard.weighted_soft_score}%
                          </strong>{" "}
                          | Soft score: <strong>{ownerCard.weighted_soft_score}</strong> | Hard:{" "}
                          <strong>{ownerCard.constraint_status}</strong>
                        </span>
                      </div>
                      {ownerCard.preference_details && ownerCard.preference_details.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {ownerCard.preference_details.map((pd, pIdx) => (
                            <span
                              key={`${pd.preference_type}-${pIdx}`}
                              title={pd.detail}
                              className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                                pd.status === "satisfied"
                                  ? "bg-emerald-100 text-emerald-900"
                                  : pd.status === "partial"
                                    ? "bg-amber-100 text-amber-900"
                                    : pd.status === "missed"
                                      ? "bg-rose-100 text-rose-900"
                                      : "bg-slate-100 text-slate-700"
                              }`}
                            >
                              #{pd.priority_rank} {pd.preference_type}: {pd.fit_score}% ({pd.status})
                            </span>
                          ))}
                        </div>
                      )}
                      <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
                        {ownerCard.criteria.map((crit) => (
                          <li
                            key={crit.criterion}
                            className="rounded bg-slate-50 p-2 text-[11px] text-slate-700"
                          >
                            <div className="flex justify-between font-medium text-slate-900">
                              <span>
                                {crit.criterion} (w={crit.weight})
                              </span>
                              <span>
                                {crit.measured_value} {crit.unit} (score {crit.score})
                              </span>
                            </div>
                            <p className="mt-0.5 text-slate-600">{crit.explanation}</p>
                            <p className="mt-0.5 text-[10px] text-slate-400">
                              Source: {crit.data_source} • Uncertainty: {crit.uncertainty}
                            </p>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Step 10 Scoring Method Explanation & Legal Fairness Safeguard */}
            {comparison.scorecards[0] && (
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700 space-y-2">
                <h4 className="font-semibold text-slate-900">
                  How Fairness Is Scored (Methodology & Legal Safeguard)
                </h4>
                <p className="text-[11px] text-slate-600">
                  Estimated Valuation Status:{" "}
                  <strong>
                    {String(
                      comparison.scorecards[0].project_summary.estimated_value_status ??
                        "Not estimated — no reliable market dataset supplied",
                    )}
                  </strong>
                </p>
                {comparison.scorecards[0].scoring_methodology &&
                  comparison.scorecards[0].scoring_methodology.length > 0 && (
                    <ul className="list-disc space-y-0.5 pl-4 text-[11px]">
                      {comparison.scorecards[0].scoring_methodology.map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  )}
                <p className="rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] font-medium text-amber-950">
                  {comparison.scorecards[0].legal_fairness_disclaimer ||
                    "A mathematical fairness score is a quantitative comparison aid—not proof of legal fairness, equitable partition under property law, or a certified land appraisal."}
                </p>
              </div>
            )}
          </section>
        )
      )}

      {/* Unanimous Voting & Consensus Section */}
      {tally && (
        <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Unanimous Owner Decision & Voting
              </h3>
              <p className="text-xs text-slate-500">
                Required approvers ({tally.active_valid_vote_count}/{tally.required_approver_count}{" "}
                voted) must all select the exact same layout version.
              </p>
            </div>
            <span className={`rounded-full border px-3 py-1 text-xs font-medium ${badge.cls}`}>
              {badge.label}
            </span>
          </div>

          {/* Approver list */}
          {tally.approvers.length === 0 ? (
            <p className="rounded bg-amber-50 p-3 text-xs text-amber-900">
              No members are marked as Required Approvers yet. Ask the project owner to mark
              required approvers in the Participants tab.
            </p>
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2 text-xs">
              {tally.approvers.map((app) => (
                <li
                  key={app.user_id}
                  className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
                >
                  <span className="font-medium text-slate-900">{app.display_name}</span>
                  <span className="text-slate-600">
                    {app.has_valid_active_vote
                      ? `${app.current_layout_name} (v${app.current_layout_version})`
                      : "Waiting for vote"}
                  </span>
                </li>
              ))}
            </ul>
          )}

          {/* Cast or change vote */}
          {isApprover && tally.consensus_status !== "owners_agreed" && (
            <form
              onSubmit={(e) => void handleVote(e)}
              className="grid gap-3 rounded-lg bg-slate-50 p-3 sm:grid-cols-3 text-xs"
            >
              <select
                aria-label="Select layout to vote for"
                value={voteLayoutId}
                onChange={(e) => setVoteLayoutId(e.target.value)}
                className="rounded border border-slate-300 bg-white px-2.5 py-1.5"
              >
                {layouts
                  .filter((l) => l.status !== "invalid")
                  .map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name} (v{l.version})
                    </option>
                  ))}
              </select>
              <input
                type="text"
                aria-label="Vote rationale"
                value={voteRationale}
                onChange={(e) => setVoteRationale(e.target.value)}
                placeholder="Optional reason for your choice..."
                className="rounded border border-slate-300 bg-white px-2.5 py-1.5"
              />
              <button
                type="submit"
                className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800"
              >
                Cast / Update Vote
              </button>
            </form>
          )}

          {/* Finalize unanimous lock */}
          {tally.consensus_status === "unanimous_ready" && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs space-y-2">
              <p className="font-semibold text-emerald-900">
                All {tally.required_approver_count} required approvers selected the same layout
                version (v{tally.unanimous_layout_version}).
              </p>
              <label className="flex items-start gap-2 text-emerald-900">
                <input
                  type="checkbox"
                  checked={ackNotice}
                  onChange={(e) => setAckNotice(e.target.checked)}
                />
                <span>
                  I understand that clicking finalize records that &ldquo;owners agreed to this
                  proposal in Smart Division&rdquo; as a planning decision record, not legal
                  subdivision approval or title transfer.
                </span>
              </label>
              <button
                type="button"
                disabled={!ackNotice}
                onClick={() => void handleFinalize()}
                className="rounded-lg bg-emerald-700 px-4 py-1.5 font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                Lock Unanimous Proposal (Owners Agreed)
              </button>
            </div>
          )}

          {approvals.length > 0 && (
            <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-3 text-xs text-emerald-950">
              <p className="font-semibold">Locked Agreement Record ({approvals[0].notice_version})</p>
              <p className="mt-1">{approvals[0].notice_text}</p>
              <p className="mt-1 text-[11px] text-emerald-800">
                Finalized by {approvals[0].approver_display_name} for layout version v
                {approvals[0].layout_version} on{" "}
                {new Date(approvals[0].timestamp).toLocaleString()}
              </p>
            </div>
          )}

          {tally.history.length > 0 && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
              <p className="font-semibold text-slate-900">
                Recorded Review Decisions (User &amp; Timestamp)
              </p>
              <ul className="mt-1.5 space-y-1 text-[11px] text-slate-700">
                {tally.history.map((h) => (
                  <li key={h.id} className="flex flex-wrap justify-between gap-2">
                    <span>
                      <strong>{h.voter_display_name}</strong> — {h.layout_name} (v{h.layout_version}){" "}
                      <span className="rounded bg-white px-1.5 py-0.5 font-medium text-slate-700">
                        {h.vote_status}
                      </span>
                      {h.rationale ? `: "${h.rationale}"` : ""}
                    </span>
                    <span className="text-slate-500">
                      {new Date(h.updated_at).toLocaleString()}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {/* Step 12 Structured Requests for Changes & Recorded Responses */}
      <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Requests for Changes &amp; Recorded Responses ({changeRequests.length})
            </h3>
            <p className="text-xs text-slate-500">
              Submit formal revision requests and record timestamped engineering/owner responses.
            </p>
          </div>
          <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] text-slate-700">
            Open: {changeRequests.filter((cr) => cr.status === "open").length}
          </span>
        </div>

        {canComment && tally?.consensus_status !== "owners_agreed" && (
          <form
            onSubmit={(e) => void handleSubmitChangeRequest(e)}
            className="grid gap-2 rounded-lg bg-slate-50 p-3 sm:grid-cols-4 text-xs"
          >
            <input
              type="text"
              required
              aria-label="Change request title"
              value={crTitle}
              onChange={(e) => setCrTitle(e.target.value)}
              placeholder="Request title (e.g. Shift east fence 2 m)"
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 sm:col-span-2"
            />
            <select
              aria-label="Change request category"
              value={crCategory}
              onChange={(e) => setCrCategory(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1.5"
            >
              <option value="boundary_adjustment">Boundary adjustment</option>
              <option value="road_access">Road access / width</option>
              <option value="area_share">Area / share balance</option>
              <option value="preference_conflict">Preference conflict</option>
              <option value="other">Other</option>
            </select>
            <select
              aria-label="Change request layout"
              value={crLayoutId}
              onChange={(e) => setCrLayoutId(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1.5"
            >
              {layouts.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name} (v{l.version})
                </option>
              ))}
            </select>
            <textarea
              required
              rows={2}
              aria-label="Change request details"
              value={crDescription}
              onChange={(e) => setCrDescription(e.target.value)}
              placeholder="Explain why the change is requested and which owner/feature it affects..."
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5 sm:col-span-3"
            />
            <button
              type="submit"
              className="rounded bg-indigo-700 px-3 py-1.5 font-medium text-white hover:bg-indigo-800"
            >
              Submit Change Request
            </button>
          </form>
        )}

        {changeRequests.length === 0 ? (
          <p className="text-xs text-slate-500">No formal change requests submitted yet.</p>
        ) : (
          <ul className="space-y-2 text-xs">
            {changeRequests.map((cr) => (
              <li
                key={cr.id}
                className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    {cr.title}{" "}
                    <span className="font-normal text-slate-500">
                      ({cr.category}
                      {cr.layout_name ? ` • ${cr.layout_name} v${cr.layout_version ?? "?"}` : ""})
                    </span>
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      cr.status === "accepted" || cr.status === "resolved"
                        ? "bg-emerald-100 text-emerald-900"
                        : cr.status === "declined"
                          ? "bg-rose-100 text-rose-900"
                          : "bg-amber-100 text-amber-900"
                    }`}
                  >
                    {cr.status}
                  </span>
                </div>
                <p className="text-slate-700">{cr.description}</p>
                <p className="text-[11px] text-slate-500">
                  Requested by {cr.requester_display_name} on{" "}
                  {new Date(cr.created_at).toLocaleString()}
                </p>

                {cr.response_note && (
                  <div className="rounded border border-slate-200 bg-white p-2 text-[11px] text-slate-800">
                    <strong>Response ({cr.status}):</strong> {cr.response_note}
                    {cr.responded_by_display_name && (
                      <span className="ml-2 text-slate-500">
                        — {cr.responded_by_display_name}{" "}
                        {cr.responded_at ? `(${new Date(cr.responded_at).toLocaleString()})` : ""}
                      </span>
                    )}
                  </div>
                )}

                {canRespondChanges && tally?.consensus_status !== "owners_agreed" && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <input
                      type="text"
                      aria-label={`Response for ${cr.title}`}
                      value={responseNotes[cr.id] ?? ""}
                      onChange={(e) =>
                        setResponseNotes((prev) => ({ ...prev, [cr.id]: e.target.value }))
                      }
                      placeholder="Record official response note..."
                      className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-[11px]"
                    />
                    <button
                      type="button"
                      onClick={() => void handleRespondChangeRequest(cr.id, "accepted")}
                      className="rounded bg-emerald-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-800"
                    >
                      Accept
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleRespondChangeRequest(cr.id, "declined")}
                      className="rounded bg-rose-700 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-rose-800"
                    >
                      Decline
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleRespondChangeRequest(cr.id, "resolved")}
                      className="rounded bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-slate-900"
                    >
                      Mark Resolved
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Comments & Revision History */}
      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">
            Discussion & Map Comments ({comments.length})
          </h3>
          {canComment && (
            <form onSubmit={(e) => void handlePostComment(e)} className="space-y-2 text-xs">
              <select
                aria-label="Comment layout"
                value={commentLayoutId}
                onChange={(e) => setCommentLayoutId(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1"
              >
                {layouts.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </select>
              <div className="flex gap-2">
                <input
                  type="text"
                  required
                  aria-label="Add a comment"
                  value={commentBody}
                  onChange={(e) => setCommentBody(e.target.value)}
                  placeholder="Share feedback on frontage, road, or plot..."
                  className="flex-1 rounded border border-slate-300 px-2.5 py-1.5"
                />
                <button
                  type="submit"
                  className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white"
                >
                  Post
                </button>
              </div>
            </form>
          )}
          <ul className="max-h-48 space-y-2 overflow-y-auto text-xs">
            {comments.map((c) => (
              <li key={c.id} className="rounded bg-slate-50 p-2">
                <p className="font-semibold text-slate-900">{c.author_display_name}</p>
                <p className="text-slate-700">{c.body}</p>
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Design Revisions ({revisions.length})
          </h3>
          <ul className="max-h-56 space-y-2 overflow-y-auto text-xs">
            {revisions.map((r) => (
              <li key={r.id} className="rounded border border-slate-100 bg-slate-50 p-2">
                <p className="font-semibold text-slate-900">
                  Rev #{r.revision_number} — {r.summary}
                </p>
                <p className="text-[11px] text-slate-500">
                  {r.created_by_name} • {new Date(r.created_at).toLocaleString()}
                </p>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}
