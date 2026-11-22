import Badge from "../components/ui/Badge.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";

export default function WorkspacePlaceholderPage({
  title,
  description,
  plannedStep = "Upcoming release",
  scope = "organization",
  plannedCapabilities = [],
}) {
  const { user, isPlatformAdmin } = useAuth();
  const { activeOrganization, activeRole, isActiveOrgSuspended } = useOrganization();

  return (
    <div className="space-y-6">
      <PageHeader
        title={title}
        description={description}
        badge={<Badge variant="neutral">{plannedStep}</Badge>}
      />

      <section className="surface-card overflow-hidden" aria-labelledby="workspace-context-heading">
        <div className="px-6 py-4 border-b border-line">
          <h2 id="workspace-context-heading" className="text-sm font-semibold text-ink">
            Active workspace context
          </h2>
        </div>
        <dl className="divide-y divide-line text-sm">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
            <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">Signed-in recruiter</dt>
            <dd className="sm:col-span-2 font-medium text-ink break-words">{user?.email}</dd>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
            <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">Workspace scope</dt>
            <dd className="sm:col-span-2 text-ink-secondary capitalize">{scope}</dd>
          </div>
          {scope === "organization" ? (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
                <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">
                  Active organization
                </dt>
                <dd className="sm:col-span-2 font-medium text-ink">
                  {activeOrganization ? activeOrganization.name : "None"}
                </dd>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
                <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">
                  Membership role
                </dt>
                <dd className="sm:col-span-2 text-ink-secondary capitalize">
                  {activeRole || "None"}
                </dd>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
                <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">
                  Organization status
                </dt>
                <dd className="sm:col-span-2">
                  <Badge variant={isActiveOrgSuspended ? "warning" : "success"}>
                    {isActiveOrgSuspended ? "Suspended" : "Active"}
                  </Badge>
                </dd>
              </div>
            </>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
              <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">
                Platform Admin access
              </dt>
              <dd className="sm:col-span-2">
                <Badge variant={isPlatformAdmin ? "brand" : "neutral"}>
                  {isPlatformAdmin ? "Verified" : "Unavailable"}
                </Badge>
              </dd>
            </div>
          )}
          {plannedCapabilities.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-1 sm:gap-4 px-6 py-3.5">
              <dt className="text-xs font-semibold text-ink-muted sm:py-0.5">
                Planned capabilities
              </dt>
              <dd className="sm:col-span-2">
                <ul className="flex flex-wrap gap-1.5">
                  {plannedCapabilities.map((item) => (
                    <li key={item}>
                      <Badge variant="neutral">{item}</Badge>
                    </li>
                  ))}
                </ul>
              </dd>
            </div>
          )}
        </dl>
      </section>
    </div>
  );
}
