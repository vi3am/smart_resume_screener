import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { FiShield } from "react-icons/fi";
import CreateOrganizationCard from "../components/admin/CreateOrganizationCard.jsx";
import OrganizationStatusCard from "../components/admin/OrganizationStatusCard.jsx";
import OwnershipRecoveryDialog from "../components/admin/OwnershipRecoveryDialog.jsx";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import ConfirmDialog from "../components/ui/ConfirmDialog.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import { useAuth } from "../hooks/useAuth.js";
import { parseOrganizationIdInput } from "../utils/platformAdminDomain.js";
import {
  inspectOrganizationStatus,
  submitCreateOrganization,
  submitReactivateOrganization,
  submitRecoverOwnership,
  submitSuspendOrganization,
} from "../utils/platformAdminWorkflow.js";

export default function AdminOrganizationsPage() {
  const { refreshUser } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryOrgParam = searchParams.get("organizationId");
  const initialQueryIdCheck = queryOrgParam
    ? parseOrganizationIdInput(queryOrgParam)
    : { valid: false, organizationId: null };

  const [pendingCreatePayload, setPendingCreatePayload] = useState(null);
  const [createSubmitting, setCreateSubmitting] = useState(false);
  const [createServerError, setCreateServerError] = useState("");
  const [createdOrganization, setCreatedOrganization] = useState(null);

  const [inspectedOrgId, setInspectedOrgId] = useState(
    initialQueryIdCheck.valid ? initialQueryIdCheck.organizationId : null,
  );
  const [statusSeedCounter, setStatusSeedCounter] = useState(0);
  const [inspectReloadNonce, setInspectReloadNonce] = useState(0);
  const inspectKey = inspectedOrgId !== null ? `${inspectedOrgId}:${inspectReloadNonce}` : null;
  const [statusState, setStatusState] = useState({
    key: null,
    statusData: null,
    error: "",
  });

  const [lifecycleConfirmMode, setLifecycleConfirmMode] = useState(null); // "suspend" | "reactivate"
  const [lifecycleSubmitting, setLifecycleSubmitting] = useState(false);
  const [lifecycleError, setLifecycleError] = useState("");
  const [lifecycleSuccess, setLifecycleSuccess] = useState("");

  const [recoveryDialogOpen, setRecoveryDialogOpen] = useState(false);
  const [recoverySubmitting, setRecoverySubmitting] = useState(false);
  const [recoveryError, setRecoveryError] = useState("");
  const [lastRecoveryResult, setLastRecoveryResult] = useState(null);

  useEffect(() => {
    if (inspectedOrgId === null || inspectKey === null) return undefined;
    let cancelled = false;

    inspectOrganizationStatus({ rawOrganizationId: inspectedOrgId }).then((result) => {
      if (cancelled) return;
      setStatusState({
        key: inspectKey,
        statusData: result.ok ? result.statusData : null,
        error: result.ok ? "" : result.errorMessage,
      });
    });

    return () => {
      cancelled = true;
    };
  }, [inspectedOrgId, inspectKey]);

  const isStatusCurrent = inspectKey !== null && statusState.key === inspectKey;
  const loadingStatus = inspectKey !== null && !isStatusCurrent;
  const currentOrgStatus = isStatusCurrent ? statusState.statusData : null;
  const lookupError = isStatusCurrent ? statusState.error : "";

  function handleInspectOrganization(orgId, { reseedInput = false } = {}) {
    setLifecycleSuccess("");
    setLastRecoveryResult(null);
    setInspectedOrgId(orgId);
    setInspectReloadNonce((prev) => prev + 1);
    if (reseedInput) {
      setStatusSeedCounter((prev) => prev + 1);
    }
    setSearchParams({ organizationId: String(orgId) }, { replace: true });
  }

  async function handleConfirmCreateOrganization() {
    if (!pendingCreatePayload || createSubmitting) return;
    setCreateSubmitting(true);
    setCreateServerError("");

    const result = await submitCreateOrganization({
      name: pendingCreatePayload.name,
      ownerEmail: pendingCreatePayload.ownerEmail ?? "",
      refreshUser,
    });

    setCreateSubmitting(false);

    if (!result.ok) {
      setPendingCreatePayload(null);
      setCreateServerError(result.errorMessage);
      return;
    }

    setPendingCreatePayload(null);
    setCreatedOrganization(result.organization);
  }

  async function handleConfirmLifecycleAction() {
    if (!lifecycleConfirmMode || !currentOrgStatus || lifecycleSubmitting) return;
    setLifecycleSubmitting(true);
    setLifecycleError("");

    const isSuspend = lifecycleConfirmMode === "suspend";
    const result = isSuspend
      ? await submitSuspendOrganization({ orgStatus: currentOrgStatus })
      : await submitReactivateOrganization({ orgStatus: currentOrgStatus });

    setLifecycleSubmitting(false);

    if (!result.ok) {
      setLifecycleError(result.errorMessage);
      if (result.status === 409) {
        setInspectReloadNonce((prev) => prev + 1);
      }
      return;
    }

    setLifecycleConfirmMode(null);
    setStatusState({
      key: inspectKey,
      statusData: result.statusData,
      error: "",
    });
    setLifecycleSuccess(
      isSuspend
        ? `Organization "${result.statusData.name}" (#${result.statusData.id}) has been suspended.`
        : `Organization "${result.statusData.name}" (#${result.statusData.id}) has been reactivated.`,
    );
  }

  async function handleConfirmOwnershipRecovery({ newOwnerUserId, reason }) {
    if (!currentOrgStatus || recoverySubmitting) return;
    setRecoverySubmitting(true);
    setRecoveryError("");

    const result = await submitRecoverOwnership({
      orgStatus: currentOrgStatus,
      newOwnerUserId,
      reason: reason ?? "",
    });

    setRecoverySubmitting(false);

    if (!result.ok) {
      setRecoveryError(result.errorMessage);
      if (result.status === 409) {
        setInspectReloadNonce((prev) => prev + 1);
      }
      return;
    }

    setRecoveryDialogOpen(false);
    setLastRecoveryResult(result.recovery);
    setStatusState({
      key: inspectKey,
      statusData: result.statusData,
      error: result.refreshError || "",
    });
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Organization governance"
        description="Provision new organizations directly and inspect, suspend, reactivate, or recover ownership of existing workspaces by Organization ID."
        badge={
          <Badge variant="brand" icon={FiShield}>
            Platform Admin
          </Badge>
        }
      />

      {lifecycleSuccess && (
        <GlobalNoticeBanner
          variant="success"
          title="Organization status updated"
          message={lifecycleSuccess}
          onDismiss={() => setLifecycleSuccess("")}
        />
      )}

      <CreateOrganizationCard
        submitting={createSubmitting}
        serverError={createServerError}
        createdOrganization={createdOrganization}
        onRequestCreate={(payload) => {
          setCreateServerError("");
          setPendingCreatePayload(payload);
        }}
        onInspectCreatedOrganization={(newOrgId) =>
          handleInspectOrganization(newOrgId, { reseedInput: true })
        }
      />

      <OrganizationStatusCard
        key={`status-lookup-${statusSeedCounter}`}
        initialOrganizationId={inspectedOrgId ?? ""}
        orgStatus={currentOrgStatus}
        loading={loadingStatus}
        lookupError={lookupError}
        actionLoading={lifecycleSubmitting || recoverySubmitting}
        recoveryResult={lastRecoveryResult}
        onInspectById={(orgId) => handleInspectOrganization(orgId)}
        onRequestSuspend={() => {
          setLifecycleError("");
          setLifecycleConfirmMode("suspend");
        }}
        onRequestReactivate={() => {
          setLifecycleError("");
          setLifecycleConfirmMode("reactivate");
        }}
        onRequestRecoverOwnership={() => {
          setRecoveryError("");
          setRecoveryDialogOpen(true);
        }}
      />

      <ConfirmDialog
        open={Boolean(pendingCreatePayload)}
        title="Create this organization?"
        description={
          pendingCreatePayload
            ? `Create "${pendingCreatePayload.name}" and assign ${
                pendingCreatePayload.ownerEmail
                  ? pendingCreatePayload.ownerEmail
                  : "your Platform Admin account"
              } as its initial Owner?`
            : ""
        }
        confirmLabel="Create organization"
        confirmLoadingLabel="Creating..."
        variant="primary"
        loading={createSubmitting}
        error=""
        onConfirm={handleConfirmCreateOrganization}
        onCancel={() => {
          if (!createSubmitting) setPendingCreatePayload(null);
        }}
      />

      <ConfirmDialog
        open={lifecycleConfirmMode === "suspend"}
        title={`Suspend ${currentOrgStatus?.name || "organization"}?`}
        description={
          currentOrgStatus
            ? `Suspending Organization #${currentOrgStatus.id} ("${currentOrgStatus.name}") blocks member access to its jobs, resumes, and team-management routes until reactivated.`
            : ""
        }
        confirmLabel="Suspend organization"
        confirmLoadingLabel="Suspending..."
        variant="danger"
        loading={lifecycleSubmitting}
        error={lifecycleError}
        onConfirm={handleConfirmLifecycleAction}
        onCancel={() => {
          if (!lifecycleSubmitting) setLifecycleConfirmMode(null);
        }}
      />

      <ConfirmDialog
        open={lifecycleConfirmMode === "reactivate"}
        title={`Reactivate ${currentOrgStatus?.name || "organization"}?`}
        description={
          currentOrgStatus
            ? `Reactivating Organization #${currentOrgStatus.id} ("${currentOrgStatus.name}") restores normal workspace access for its existing members.`
            : ""
        }
        confirmLabel="Reactivate organization"
        confirmLoadingLabel="Reactivating..."
        variant="primary"
        loading={lifecycleSubmitting}
        error={lifecycleError}
        onConfirm={handleConfirmLifecycleAction}
        onCancel={() => {
          if (!lifecycleSubmitting) setLifecycleConfirmMode(null);
        }}
      />

      {recoveryDialogOpen && currentOrgStatus && (
        <OwnershipRecoveryDialog
          key={`recover-${currentOrgStatus.id}`}
          open
          orgStatus={currentOrgStatus}
          submitting={recoverySubmitting}
          serverError={recoveryError}
          onConfirm={handleConfirmOwnershipRecovery}
          onClose={() => {
            if (!recoverySubmitting) setRecoveryDialogOpen(false);
          }}
        />
      )}
    </div>
  );
}
