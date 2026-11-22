import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { subscribeOrganizationSuspended } from "../api/client.js";
import {
  clearVerifiedOrganizationId,
  setVerifiedOrganizationId,
} from "../api/orgContextStore.js";
import { useAuth } from "../hooks/useAuth.js";
import { OrganizationContext } from "./organizationContext.js";
import {
  clearSavedOrganizationId,
  normalizeOrgId,
  readSavedOrganizationId,
  resolveSelectedOrganization,
  writeSavedOrganizationId,
} from "./organizationUtils.js";

const EMPTY_ORGANIZATIONS = [];

export function OrganizationProvider({ children }) {
  const { user, isAuthenticated, isBootstrapping, sessionRevision, refreshUser } = useAuth();
  const [selectionState, setSelectionState] = useState(() => ({
    userId: null,
    orgId: readSavedOrganizationId(),
  }));
  const [isSwitching, setIsSwitching] = useState(false);
  const [suspendedBySession, setSuspendedBySession] = useState({});
  const switchTimerRef = useRef(null);

  const currentUserId = isAuthenticated && user?.id != null ? String(user.id) : null;
  const sessionScopeKey = currentUserId ? `${sessionRevision}:${currentUserId}` : null;

  const organizations = useMemo(
    () => (isAuthenticated && Array.isArray(user?.organizations) ? user.organizations : EMPTY_ORGANIZATIONS),
    [isAuthenticated, user],
  );

  // Only honor saved preference for initial bootstrap (userId === null) or the current user.
  const candidateSelectionId = useMemo(() => {
    if (!currentUserId) return null;
    if (selectionState.userId === null || selectionState.userId === currentUserId) {
      return selectionState.orgId;
    }
    return readSavedOrganizationId();
  }, [currentUserId, selectionState]);

  // Strictly validate saved selection against /auth/me memberships; never auto-select organizations[0].
  const activeOrganization = useMemo(
    () => (isAuthenticated ? resolveSelectedOrganization(organizations, candidateSelectionId) : null),
    [isAuthenticated, organizations, candidateSelectionId],
  );

  const activeOrganizationId = activeOrganization ? String(activeOrganization.id) : null;

  // Synchronize the verified in-memory API header store and prune invalid persisted UI preferences.
  useEffect(() => {
    if (isBootstrapping) return;

    if (!isAuthenticated) {
      clearVerifiedOrganizationId();
      return;
    }

    if (activeOrganizationId) {
      setVerifiedOrganizationId(activeOrganizationId);
      writeSavedOrganizationId(activeOrganizationId);
    } else {
      clearVerifiedOrganizationId();
      if (candidateSelectionId) {
        clearSavedOrganizationId();
      }
    }
  }, [isBootstrapping, isAuthenticated, activeOrganizationId, candidateSelectionId]);

  // Track HTTP 409 suspended-organization errors emitted by the API client,
  // scoped to the current authenticated session so logout always clears state.
  useEffect(() => {
    return subscribeOrganizationSuspended(({ organizationId, detail }) => {
      if (!sessionScopeKey) return;
      const normalized = normalizeOrgId(organizationId);
      if (!normalized) return;
      setSuspendedBySession((prev) => ({
        [sessionScopeKey]: {
          ...(prev[sessionScopeKey] ?? {}),
          [normalized]: detail || "Organization is suspended",
        },
      }));
    });
  }, [sessionScopeKey]);

  useEffect(() => {
    return () => {
      if (switchTimerRef.current) {
        window.clearTimeout(switchTimerRef.current);
      }
    };
  }, []);

  const selectOrganization = useCallback(
    (organizationId) => {
      if (!currentUserId) return false;
      const verified = resolveSelectedOrganization(organizations, organizationId);
      if (!verified) {
        return false;
      }

      const nextId = String(verified.id);
      setIsSwitching(true);
      setVerifiedOrganizationId(nextId);
      writeSavedOrganizationId(nextId);
      setSelectionState({ userId: currentUserId, orgId: nextId });

      if (switchTimerRef.current) {
        window.clearTimeout(switchTimerRef.current);
      }
      switchTimerRef.current = window.setTimeout(() => {
        setIsSwitching(false);
      }, 120);

      return true;
    },
    [currentUserId, organizations],
  );

  const clearOrganizationSelection = useCallback(() => {
    clearVerifiedOrganizationId();
    clearSavedOrganizationId();
    setSelectionState({ userId: currentUserId, orgId: null });
    setIsSwitching(false);
  }, [currentUserId]);

  const markOrganizationSuspended = useCallback(
    (organizationId, detail = "Organization is suspended") => {
      if (!sessionScopeKey) return;
      const normalized = normalizeOrgId(organizationId);
      if (!normalized) return;
      setSuspendedBySession((prev) => ({
        [sessionScopeKey]: {
          ...(prev[sessionScopeKey] ?? {}),
          [normalized]: detail,
        },
      }));
    },
    [sessionScopeKey],
  );

  const clearOrganizationSuspension = useCallback(
    (organizationId) => {
      if (!sessionScopeKey) return;
      const normalized = normalizeOrgId(organizationId);
      if (!normalized) return;
      setSuspendedBySession((prev) => {
        const sessionMap = prev[sessionScopeKey];
        if (!sessionMap || !(normalized in sessionMap)) return prev;
        const nextSessionMap = { ...sessionMap };
        delete nextSessionMap[normalized];
        return { [sessionScopeKey]: nextSessionMap };
      });
    },
    [sessionScopeKey],
  );

  const suspendedOrganizations = useMemo(
    () => (sessionScopeKey ? suspendedBySession[sessionScopeKey] ?? {} : {}),
    [sessionScopeKey, suspendedBySession],
  );

  const activeSuspensionReason =
    isAuthenticated && activeOrganizationId
      ? suspendedOrganizations[activeOrganizationId] || null
      : null;

  const value = useMemo(
    () => ({
      organizations,
      hasOrganizations: organizations.length > 0,
      activeOrganization,
      activeOrganizationId,
      activeRole: activeOrganization?.role ?? null,
      isSwitching,
      suspendedOrganizations,
      isActiveOrgSuspended: Boolean(activeSuspensionReason),
      activeSuspensionReason,
      selectOrganization,
      clearOrganizationSelection,
      markOrganizationSuspended,
      clearOrganizationSuspension,
      refreshOrganizations: refreshUser,
    }),
    [
      organizations,
      activeOrganization,
      activeOrganizationId,
      isSwitching,
      suspendedOrganizations,
      activeSuspensionReason,
      selectOrganization,
      clearOrganizationSelection,
      markOrganizationSuspended,
      clearOrganizationSuspension,
      refreshUser,
    ],
  );

  return (
    <OrganizationContext.Provider value={value}>
      {children}
    </OrganizationContext.Provider>
  );
}
