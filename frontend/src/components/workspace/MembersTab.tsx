import { useState, type FormEvent } from "react";
import { inviteMember, updateMember } from "../../api/client";
import { useI18n } from "../../i18n/I18nContext";
import type { InvitationStatus, ProjectMember, ProjectRole } from "../../types/api";
import { getRoleLabel, ROLE_LABELS } from "../../utils/units";

interface MembersTabProps {
  token: string;
  projectId: string;
  currentUserId: string;
  currentUserRole: ProjectRole;
  members: ProjectMember[];
  onRefresh: () => Promise<void>;
}

export function MembersTab({
  token,
  projectId,
  currentUserId,
  currentUserRole,
  members,
  onRefresh,
}: MembersTabProps) {
  const { t } = useI18n();
  const isOwner = currentUserRole === "project_owner";

  const [email, setEmail] = useState("");
  const [role, setRole] = useState<ProjectRole>("participant");
  const [inviteStatus, setInviteStatus] = useState<InvitationStatus>("invited");
  const [isApprover, setIsApprover] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleInvite(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await inviteMember(token, projectId, {
        email,
        role,
        is_required_approver: isApprover,
        invitation_status: inviteStatus,
      });
      setEmail("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add member.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleUpdate(
    member: ProjectMember,
    patch: Partial<{
      role: ProjectRole;
      is_required_approver: boolean;
      invitation_status: InvitationStatus;
    }>,
  ) {
    setError(null);
    try {
      await updateMember(token, projectId, member.id, patch);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update member.");
    }
  }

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

      {isOwner && (
        <form
          onSubmit={(e) => void handleInvite(e)}
          className="rounded-xl border border-slate-200 bg-slate-50 p-4"
        >
          <h3 className="text-sm font-semibold text-slate-900">
            {t("workspaceModules.membersTitle")}
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            Participants do not pay for subscriptions. Only users marked as required approvers
            must vote for unanimous selection.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-5">
            <input
              type="email"
              required
              aria-label="Participant email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="registered.user@example.com"
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm sm:col-span-2"
            />
            <select
              aria-label="Member role"
              value={role}
              onChange={(e) => setRole(e.target.value as ProjectRole)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              {Object.entries(ROLE_LABELS).map(([val]) => (
                <option key={val} value={val}>
                  {getRoleLabel(val as ProjectRole, t)}
                </option>
              ))}
            </select>
            <select
              aria-label="Invitation mode"
              value={inviteStatus}
              onChange={(e) => setInviteStatus(e.target.value as InvitationStatus)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              <option value="invited">Send Pending Invite</option>
              <option value="active">Activate Immediately</option>
            </select>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {submitting ? "Inviting..." : "+ Invite / Add"}
            </button>
          </div>
          <label className="mt-2 inline-flex items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={isApprover}
              onChange={(e) => setIsApprover(e.target.checked)}
            />
            Required approver for unanimous group decision
          </label>
        </form>
      )}

      <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
        {members.map((member) => (
          <div
            key={member.id}
            className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm"
          >
            <div>
              <p className="font-semibold text-slate-900">
                {member.display_name}
                {member.user_id === currentUserId ? " (You)" : ""}
              </p>
              <p className="text-xs text-slate-500">
                {member.email ?? "Email hidden by privacy policy"} • Status:{" "}
                {member.invitation_status}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {isOwner ? (
                <>
                  <select
                    aria-label={`Role for ${member.display_name}`}
                    value={member.role}
                    onChange={(e) =>
                      void handleUpdate(member, { role: e.target.value as ProjectRole })
                    }
                    className="rounded-md border border-slate-300 px-2 py-1 text-xs"
                  >
                    {Object.entries(ROLE_LABELS).map(([val]) => (
                      <option key={val} value={val}>
                        {getRoleLabel(val as ProjectRole, t)}
                      </option>
                    ))}
                  </select>
                  <label className="flex items-center gap-1.5 text-xs text-slate-700">
                    <input
                      type="checkbox"
                      checked={member.is_required_approver}
                      onChange={(e) =>
                        void handleUpdate(member, {
                          is_required_approver: e.target.checked,
                        })
                      }
                    />
                    Required approver
                  </label>
                  {member.user_id !== currentUserId && (
                    <button
                      type="button"
                      onClick={() =>
                        void handleUpdate(member, { invitation_status: "removed" })
                      }
                      className="rounded-md border border-rose-200 px-2 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                    >
                      Remove
                    </button>
                  )}
                </>
              ) : (
                <div className="flex items-center gap-2 text-xs">
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-700">
                    {getRoleLabel(member.role, t)}
                  </span>
                  {member.is_required_approver && (
                    <span className="rounded bg-emerald-50 px-2 py-0.5 font-medium text-emerald-800">
                      Required approver
                    </span>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700">
        <h4 className="font-semibold text-slate-900">Role Permissions Summary</h4>
        <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
          <li>
            <strong>Administrator:</strong> Manage project lifecycle, invite members, assign
            roles/shares, verify records.
          </li>
          <li>
            <strong>Co-Owner (Participant):</strong> Submit/update own preferences, comment, and vote
            on layouts when approver.
          </li>
          <li>
            <strong>Surveyor / Professional Editor:</strong> Manage boundaries, GIS survey uploads,
            record checks, constraints, and layout edits.
          </li>
          <li>
            <strong>Reviewer / Read-Only Viewer:</strong> Inspect plans and fairness scorecards;
            viewers cannot modify records or cast votes.
          </li>
        </ul>
      </div>
    </div>
  );
}
