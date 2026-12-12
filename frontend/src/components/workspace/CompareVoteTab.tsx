import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  castVote,
  createComment,
  finalizeApproval,
  getLayoutComparison,
  getLayoutDetail,
  getProjectVotes,
  listApprovals,
  listComments,
  listRevisions,
} from "../../api/client";
import type {
  ApprovalRecord,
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

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [highlightedOwnerId, setHighlightedOwnerId] = useState<string | null>(null);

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
      const [voteRes, commRes, appRes, revRes] = await Promise.all([
        getProjectVotes(token, projectId),
        listComments(token, projectId),
        listApprovals(token, projectId),
        listRevisions(token, projectId),
      ]);
      setTally(voteRes);
      setComments(commRes);
      setApprovals(appRes);
      setRevisions(revRes);

      if (layouts.length > 0) {
        const anchorId = layouts[0].id;
        const compRes = await getLayoutComparison(token, anchorId, weights);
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
  }, [token, projectId, layouts, weights]);

  useEffect(() => {
    if (!voteLayoutId && layouts.length > 0) setVoteLayoutId(layouts[0].id);
    if (!commentLayoutId && layouts.length > 0) setCommentLayoutId(layouts[0].id);
  }, [layouts, voteLayoutId, commentLayoutId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const currentMember = members.find((m) => m.user_id === currentUserId);
  const isApprover = Boolean(currentMember?.is_required_approver);
  const canComment = currentUserRole !== "read_only_viewer";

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
          Transparent Fairness Scorecard Weights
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
                        <div className="grid grid-cols-3 gap-2 rounded-lg bg-white p-2 text-[11px]">
                          <div>
                            <span className="text-slate-500">Soft mean</span>
                            <p className="font-semibold text-slate-900">
                              {String(sc.project_summary.weighted_soft_score_mean)} / 100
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
                            <span className="text-slate-500">Avg compactness</span>
                            <p className="font-semibold text-slate-900">
                              {String(sc.project_summary.mean_compactness)}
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
                        </span>
                        <span className="text-slate-700">
                          Weighted soft score: <strong>{ownerCard.weighted_soft_score}</strong> |
                          Hard status: <strong>{ownerCard.constraint_status}</strong>
                        </span>
                      </div>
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
        </section>
      )}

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
