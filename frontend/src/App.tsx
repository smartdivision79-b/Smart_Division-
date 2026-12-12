import { useEffect, useState } from "react";
import { fetchCurrentUser } from "./api/client";
import { AuthView } from "./components/AuthView";
import { DashboardView } from "./components/DashboardView";
import { ProjectWorkspaceView } from "./components/ProjectWorkspaceView";
import type { TokenResponse, UnitSystem, User } from "./types/api";
import type { AppLanguage } from "./utils/i18n";

const TOKEN_STORAGE_KEY = "smart_division_token";

export function App() {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY),
  );
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState<boolean>(Boolean(token));
  const [unitSystem, setUnitSystem] = useState<UnitSystem>("metric");
  const [language, setLanguage] = useState<AppLanguage>("en");
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setUser(null);
      setCheckingAuth(false);
      return;
    }

    if (user) {
      setCheckingAuth(false);
      return;
    }

    let cancelled = false;
    setCheckingAuth(true);

    fetchCurrentUser(token)
      .then((profile) => {
        if (!cancelled) {
          setUser(profile);
        }
      })
      .catch(() => {
        if (!cancelled) {
          localStorage.removeItem(TOKEN_STORAGE_KEY);
          setToken(null);
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setCheckingAuth(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token, user]);

  function handleAuthenticated(auth: TokenResponse) {
    localStorage.setItem(TOKEN_STORAGE_KEY, auth.access_token);
    setToken(auth.access_token);
    setUser(auth.user);
  }

  function handleSignOut() {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setUser(null);
    setSelectedProjectId(null);
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-900">
              Smart Division
            </h1>
            <p className="text-xs text-slate-500">
              Geometry-first land-sharing and subdivision workspace
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:gap-3">
            <div
              role="group"
              aria-label="Language selector"
              className="flex items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs"
            >
              <button
                type="button"
                onClick={() => setLanguage("en")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  language === "en" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                English
              </button>
              <button
                type="button"
                onClick={() => setLanguage("te")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  language === "te" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                తెలుగు
              </button>
            </div>

            <div className="flex items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setUnitSystem("metric")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  unitSystem === "metric" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                Metric (m²)
              </button>
              <button
                type="button"
                onClick={() => setUnitSystem("imperial")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  unitSystem === "imperial"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600"
                }`}
              >
                Imperial (sq ft / ac)
              </button>
            </div>

            {user && (
              <div className="flex items-center gap-3">
                <span className="text-xs font-medium text-slate-700">{user.display_name}</span>
                <button
                  type="button"
                  onClick={handleSignOut}
                  className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Sign out
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        {checkingAuth ? (
          <div className="py-16 text-center text-sm text-slate-600">Restoring session...</div>
        ) : !token || !user ? (
          <AuthView onAuthenticated={handleAuthenticated} />
        ) : selectedProjectId ? (
          <ProjectWorkspaceView
            token={token}
            projectId={selectedProjectId}
            currentUserId={user.id}
            unitSystem={unitSystem}
            language={language}
            onBack={() => setSelectedProjectId(null)}
          />
        ) : (
          <DashboardView
            token={token}
            unitSystem={unitSystem}
            onOpenProject={(id) => setSelectedProjectId(id)}
          />
        )}
      </main>

      <footer className="border-t border-slate-200 bg-white px-6 py-3 text-center text-xs text-slate-500">
        Smart Division assists with preliminary planning and group agreement records. It does not
        replace licensed surveyors, engineers, architects, lawyers, or statutory authorities.
      </footer>
    </div>
  );
}

export default App;
