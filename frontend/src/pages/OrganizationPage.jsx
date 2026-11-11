import { useEffect, useState } from "react";
import AppShell from "../components/AppShell";
import client from "../api/client";
import { getErrorMessage } from "../api/errorMessage";
import { useOrganization } from "../context/OrganizationContext";

const roleOptions = ["admin", "recruiter", "viewer"];
const canManageMembers = (role) => role === "owner" || role === "admin";

export default function OrganizationPage() {
  const {
    organizations,
    activeOrganization,
    activeOrganizationId,
    refreshOrganizations,
    selectOrganization,
  } = useOrganization();
  const [members, setMembers] = useState([]);
  const [invitations, setInvitations] = useState([]);
  const [organizationName, setOrganizationName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("recruiter");
  const [inviteToken, setInviteToken] = useState("");
  const [acceptToken, setAcceptToken] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const canManage = canManageMembers(activeOrganization?.role);

  const refreshMembers = async (organizationId = activeOrganizationId) => {
    if (!organizationId) return;
    const [{ data: memberData }, invitationResponse] = await Promise.all([
      client.get(`/organizations/${organizationId}/members`),
      canManageMembers(activeOrganization?.role)
        ? client.get(`/organizations/${organizationId}/invitations`)
        : Promise.resolve({ data: [] }),
    ]);
    setMembers(memberData);
    setInvitations(invitationResponse.data);
  };

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (!active) return undefined;
      setMembers([]);
      setInvitations([]);
      setError("");
      if (!activeOrganizationId) return undefined;
      return Promise.all([
        client.get(`/organizations/${activeOrganizationId}/members`),
        canManage ? client.get(`/organizations/${activeOrganizationId}/invitations`) : Promise.resolve({ data: [] }),
      ]).then(([memberResponse, inviteResponse]) => {
        if (!active) return;
        setMembers(memberResponse.data);
        setInvitations(inviteResponse.data);
      });
    }).catch((requestError) => {
      if (active) setError(getErrorMessage(requestError, "Could not load organization members."));
    });
    return () => { active = false; };
  }, [activeOrganizationId, canManage]);

  const createOrganization = async (event) => {
    event.preventDefault();
    setError("");
    try {
      const { data } = await client.post("/organizations/", { name: organizationName.trim() });
      setOrganizationName("");
      await refreshOrganizations();
      selectOrganization(data.id);
      window.location.assign("/");
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not create the organization."));
    }
  };

  const inviteMember = async (event) => {
    event.preventDefault();
    setError("");
    setInviteToken("");
    try {
      const { data } = await client.post(
        `/organizations/${activeOrganizationId}/invitations`,
        { email: inviteEmail.trim(), role: inviteRole },
      );
      setInviteToken(data.token);
      setInviteEmail("");
      setMessage(`Invitation created for ${data.email}. Share this token with them; it expires in seven days.`);
      await refreshMembers();
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not create the invitation."));
    }
  };

  const acceptInvitation = async (event) => {
    event.preventDefault();
    setError("");
    try {
      const { data } = await client.post("/organizations/invitations/accept", { token: acceptToken.trim() });
      setAcceptToken("");
      await refreshOrganizations();
      selectOrganization(data.organization_id);
      window.location.assign("/");
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not accept this invitation."));
    }
  };

  const updateMember = async (memberId, role) => {
    setError("");
    try {
      await client.patch(
        `/organizations/${activeOrganizationId}/members/${memberId}`,
        null,
        { params: { role } },
      );
      await refreshMembers();
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not update this member."));
    }
  };

  const removeMember = async (memberId) => {
    if (!window.confirm("Remove this member from the organization?")) return;
    setError("");
    try {
      await client.delete(`/organizations/${activeOrganizationId}/members/${memberId}`);
      await refreshMembers();
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not remove this member."));
    }
  };

  const revokeInvitation = async (inviteId) => {
    setError("");
    try {
      await client.delete(`/organizations/${activeOrganizationId}/invitations/${inviteId}`);
      await refreshMembers();
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not revoke this invitation."));
    }
  };

  return (
    <AppShell>
      <section className="welcome-row">
        <div><p className="eyebrow">TEAM ACCESS</p><h1>Organization</h1><p className="page-lede">Share job pipelines with the right people and permissions.</p></div>
      </section>
      {message && <div className="alert alert-success" role="status">{message}</div>}
      {error && <div className="alert alert-error" role="alert">{error}</div>}

      <section className="panel organization-panel">
        <div className="panel-heading"><div><p className="eyebrow">WORKSPACE</p><h2>{activeOrganization?.name || "Your organizations"}</h2><p className="panel-lede">Your role: <strong>{activeOrganization?.role || "member"}</strong></p></div></div>
        {organizations.length > 1 && <label className="field-label">Active organization<select value={activeOrganizationId} onChange={(event) => { selectOrganization(event.target.value); window.location.reload(); }}>{organizations.map((organization) => <option key={organization.id} value={organization.id}>{organization.name} · {organization.role}</option>)}</select></label>}
        <form className="organization-inline-form" onSubmit={createOrganization}>
          <label className="field-label">Create another organization<input value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} placeholder="e.g. Acme Hiring" required maxLength={160} /></label>
          <button className="button button-secondary" type="submit">Create organization</button>
        </form>
      </section>

      <section className="panel organization-panel">
        <div className="panel-heading"><div><p className="eyebrow">MEMBERS</p><h2>People with access</h2><p className="panel-lede">Owners and admins manage access. Recruiters can work with jobs and candidates; viewers have read-only access.</p></div></div>
        <div className="organization-member-list">
          {members.map((member) => (
            <div className="organization-member" key={member.id}>
              <div><strong>{member.full_name || member.email}</strong><span>{member.full_name ? member.email : ""}</span></div>
              {canManage
                && member.role !== "owner"
                && !member.is_self
                && (activeOrganization?.role === "owner" || member.role !== "admin")
                ? <div className="organization-member-actions">
                    <select aria-label={`Role for ${member.email}`} value={member.role} onChange={(event) => updateMember(member.id, event.target.value)}>
                      {roleOptions.filter((role) => activeOrganization?.role === "owner" || role !== "admin").map((role) => <option key={role} value={role}>{role}</option>)}
                    </select>
                    <button className="button button-quiet" onClick={() => removeMember(member.id)}>Remove</button>
                  </div>
                : <span className="role-badge">{member.role}</span>}
            </div>
          ))}
          {members.length === 0 && <p className="panel-lede">No members found for this organization.</p>}
        </div>
      </section>

      {canManage && <section className="panel organization-panel">
        <div className="panel-heading"><div><p className="eyebrow">INVITATIONS</p><h2>Invite a teammate</h2><p className="panel-lede">The MVP does not send email. Share the one-time token securely; invitees must sign in with the invited email address.</p></div></div>
        <form className="organization-inline-form" onSubmit={inviteMember}>
          <label className="field-label">Email<input type="email" value={inviteEmail} onChange={(event) => setInviteEmail(event.target.value)} required /></label>
          <label className="field-label">Role<select value={inviteRole} onChange={(event) => setInviteRole(event.target.value)}>{roleOptions.filter((role) => activeOrganization?.role === "owner" || role !== "admin").map((role) => <option key={role} value={role}>{role}</option>)}</select></label>
          <button className="button button-primary" type="submit">Create invitation</button>
        </form>
        {inviteToken && <label className="field-label invite-token-field">Invitation token<textarea readOnly rows={2} value={inviteToken} onFocus={(event) => event.target.select()} /></label>}
        {invitations.map((invite) => <div className="organization-member" key={invite.id}><div><strong>{invite.email}</strong><span>Invited as {invite.role} · expires {new Date(invite.expires_at).toLocaleDateString()}</span></div><button className="button button-quiet" onClick={() => revokeInvitation(invite.id)}>Revoke</button></div>)}
      </section>}

      <section className="panel organization-panel">
        <div className="panel-heading"><div><p className="eyebrow">JOIN AN ORGANIZATION</p><h2>Accept an invitation</h2><p className="panel-lede">Sign in with the email address the owner invited, then paste the invitation token.</p></div></div>
        <form className="organization-inline-form" onSubmit={acceptInvitation}>
          <label className="field-label">Invitation token<input value={acceptToken} onChange={(event) => setAcceptToken(event.target.value)} required minLength={32} /></label>
          <button className="button button-secondary" type="submit">Accept invitation</button>
        </form>
      </section>
    </AppShell>
  );
}
