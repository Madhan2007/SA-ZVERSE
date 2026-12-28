import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { clearAuthToken, getAuthToken, setAuthToken } from "../services/evaluatorService";
import { IS_MOCK_MODE, login as repoLogin, logout as repoLogout, getCurrentEvaluator } from "../services/evaluatorRepository";
import { isSupabaseAuthProviderEnabled, signInWithSupabase } from "../services/supabaseAuthService";
import { useEntryFlow } from "./useEntryFlow";

const EvaluatorAuthContext = createContext(null);

/**
 * Authentication state is isolated here so screens only consume context values.
 * In `api` mode, authentication is delegated entirely to the future FastAPI
 * backend; no client-side credential check exists.
 */
export function EvaluatorAuthProvider({ children }) {
  const { adoptRoleSession, session: entrySession, signOut: signOutEntry } = useEntryFlow();
  const [evaluator, setEvaluator] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const refreshProfile = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // The shared entry login owns the first evaluator session. Mirror its
      // token into the evaluator service before loading the evaluator profile.
      if (entrySession?.user?.role === "evaluator" && entrySession.accessToken) {
        setAuthToken(entrySession.accessToken);
      }
      if (!getAuthToken() && !IS_MOCK_MODE) {
        setEvaluator(null);
        return null;
      }
      const profile = await getCurrentEvaluator();
      setEvaluator(profile);
      return profile;
    } catch (err) {
      setEvaluator(null);
      setError(err);
      return null;
    } finally {
      setLoading(false);
    }
  }, [entrySession?.accessToken, entrySession?.user?.role]);

  useEffect(() => {
    refreshProfile();
  }, [refreshProfile]);

  const login = useCallback(async (identifier, password) => {
    setError(null);
    if (isSupabaseAuthProviderEnabled()) {
      const sbSession = await signInWithSupabase({
        email: identifier,
        password,
        role: "evaluator",
      });
      if (sbSession?.accessToken) setAuthToken(sbSession.accessToken);
      const profile = await getCurrentEvaluator().catch(() => ({
        id: sbSession.user.id,
        name: sbSession.user.fullName || sbSession.user.username,
        email: sbSession.user.username,
        username: sbSession.user.username,
        role: "evaluator",
      }));
      setEvaluator(profile);
      adoptRoleSession(sbSession.user, sbSession.accessToken, "supabase");
      return profile;
    }

    const response = await repoLogin(identifier, password);
    if (response?.access_token) setAuthToken(response.access_token);
    const profile = response?.evaluator || (await refreshProfile());
    setEvaluator(profile);
    if (profile) {
      adoptRoleSession(
        {
          id: String(profile.id || profile.evaluatorId || profile.email || identifier),
          username: profile.email || profile.username || profile.name || identifier,
          role: "evaluator",
        },
        response?.access_token || getAuthToken(),
        IS_MOCK_MODE ? "demo" : "api"
      );
    }
    return profile;
  }, [adoptRoleSession, refreshProfile]);

  const logout = useCallback(async () => {
    try {
      await repoLogout();
    } finally {
      clearAuthToken();
      setEvaluator(null);
      setError(null);
      if (entrySession?.user?.role === "evaluator") signOutEntry();
    }
  }, [entrySession, signOutEntry]);

  const value = useMemo(
    () => ({
      evaluator,
      loading,
      error,
      login,
      logout,
      refreshProfile,
      isAuthenticated: Boolean(evaluator),
      isMockMode: IS_MOCK_MODE,
    }),
    [evaluator, loading, error, login, logout, refreshProfile]
  );

  return <EvaluatorAuthContext.Provider value={value}>{children}</EvaluatorAuthContext.Provider>;
}

export function useEvaluatorAuth() {
  const context = useContext(EvaluatorAuthContext);
  if (!context) {
    throw new Error("useEvaluatorAuth must be used within EvaluatorAuthProvider");
  }
  return context;
}
