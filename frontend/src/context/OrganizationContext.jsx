import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import client from "../api/client";
import { useAuth } from "../hooks/useAuth";

const OrganizationContext = createContext(null);

export function OrganizationProvider({ children }) {
  const { isAuthenticated } = useAuth();
  const [organizations, setOrganizations] = useState([]);
  const [activeOrganizationId, setActiveOrganizationId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const refreshOrganizations = useCallback(async () => {
    const { data } = await client.get("/organizations/");
    setOrganizations(data);
    const savedId = localStorage.getItem("activeOrganizationId");
    const active = data.find((organization) => String(organization.id) === savedId)
      || data[0];
    if (active) {
      localStorage.setItem("activeOrganizationId", String(active.id));
      setActiveOrganizationId(String(active.id));
    } else {
      localStorage.removeItem("activeOrganizationId");
      setActiveOrganizationId("");
    }
    return data;
  }, []);

  useEffect(() => {
    let active = true;
    if (!isAuthenticated) {
      localStorage.removeItem("activeOrganizationId");
      Promise.resolve().then(() => {
        if (!active) return;
        setOrganizations([]);
        setActiveOrganizationId("");
        setError("");
        setLoading(false);
      });
      return () => { active = false; };
    }
    Promise.resolve()
      .then(() => {
        if (!active) return undefined;
        setLoading(true);
        return refreshOrganizations();
      })
      .then(() => { if (active) setError(""); })
      .catch((requestError) => {
        if (active) setError(requestError.response?.data?.detail || "Could not load organizations.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [isAuthenticated, refreshOrganizations]);

  const value = useMemo(() => ({
    organizations,
    activeOrganizationId,
    activeOrganization: organizations.find(
      (organization) => String(organization.id) === activeOrganizationId,
    ) || null,
    loading,
    error,
    refreshOrganizations,
    selectOrganization: (id) => {
      const selectedId = String(id);
      localStorage.setItem("activeOrganizationId", selectedId);
      setActiveOrganizationId(selectedId);
    },
  }), [organizations, activeOrganizationId, loading, error, refreshOrganizations]);

  return (
    <OrganizationContext.Provider value={value}>
      {children}
    </OrganizationContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useOrganization() {
  const context = useContext(OrganizationContext);
  if (!context) throw new Error("useOrganization must be used within OrganizationProvider");
  return context;
}
