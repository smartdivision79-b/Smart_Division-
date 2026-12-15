import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { fetchCurrentUser, updateUserProfile } from "./api/client";
import { AuthView } from "./components/AuthView";
import { LanguageSelector } from "./components/LanguageSelector";
import { UserProfileModal } from "./components/UserProfileModal";
import { I18nProvider, useI18n } from "./i18n/I18nContext";
import {
  DEFAULT_LANGUAGE_CODE,
  normalizeLanguageCode,
  type AppLanguage,
} from "./i18n/languages";
import type { TokenResponse, UnitSystem, User } from "./types/api";

const TOKEN_STORAGE_KEY = "smart_division_token";
const DashboardView = lazy(() =>
  import("./components/DashboardView").then((module) => ({ default: module.DashboardView })),
);
const ProjectWorkspaceView = lazy(() =>
  import("./components/ProjectWorkspaceView").then((module) => ({
    default: module.ProjectWorkspaceView,
  })),
);

export function App() {
  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem(TOKEN_STORAGE_KEY),
  );
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState<boolean>(Boolean(token));
  const [unitSystem, setUnitSystem] = useState<UnitSystem>("metric");
  const [language, setLanguage] = useState<AppLanguage>("en");
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [profileOpen, setProfileOpen] = useState(false);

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
          if (profile.preferred_language) {
            setLanguage(normalizeLanguageCode(profile.preferred_language));
          }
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
    setLanguage(normalizeLanguageCode(auth.user.preferred_language ?? DEFAULT_LANGUAGE_CODE));
  }

  function handleSignOut() {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setUser(null);
    setSelectedProjectId(null);
    setProfileOpen(false);
    setLanguage(DEFAULT_LANGUAGE_CODE);
  }

  const handleLanguageChange = useCallback(
    (nextCode: string) => {
      const normalized = normalizeLanguageCode(nextCode);
      setLanguage(normalized);
      if (token && user) {
        setUser((prev) => (prev ? { ...prev, preferred_language: normalized } : prev));
        void updateUserProfile(token, { preferred_language: normalized })
          .then((updated) => {
            setUser(updated);
          })
          .catch(() => {
            // Keep instant client-side selection even if offline/mocked
          });
      }
    },
    [token, user],
  );

  return (
    <I18nProvider language={language} onChangeLanguage={handleLanguageChange}>
      <AppShell
        token={token}
        user={user}
        checkingAuth={checkingAuth}
        unitSystem={unitSystem}
        setUnitSystem={setUnitSystem}
        selectedProjectId={selectedProjectId}
        setSelectedProjectId={setSelectedProjectId}
        profileOpen={profileOpen}
        setProfileOpen={setProfileOpen}
        onAuthenticated={handleAuthenticated}
        onSignOut={handleSignOut}
        onUserUpdated={(updated) => {
          setUser(updated);
          if (updated.preferred_language) {
            setLanguage(normalizeLanguageCode(updated.preferred_language));
          }
        }}
      />
    </I18nProvider>
  );
}

interface AppShellProps {
  token: string | null;
  user: User | null;
  checkingAuth: boolean;
  unitSystem: UnitSystem;
  setUnitSystem: (u: UnitSystem) => void;
  selectedProjectId: string | null;
  setSelectedProjectId: (id: string | null) => void;
  profileOpen: boolean;
  setProfileOpen: (open: boolean) => void;
  onAuthenticated: (auth: TokenResponse) => void;
  onSignOut: () => void;
  onUserUpdated: (updated: User) => void;
}

function AppShell({
  token,
  user,
  checkingAuth,
  unitSystem,
  setUnitSystem,
  selectedProjectId,
  setSelectedProjectId,
  profileOpen,
  setProfileOpen,
  onAuthenticated,
  onSignOut,
  onUserUpdated,
}: AppShellProps) {
  const { language, t } = useI18n();

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-3.5">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-900">
              {t("nav.brand")}
            </h1>
            <p className="text-xs text-slate-500">{t("nav.tagline")}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:gap-3">
            <LanguageSelector />

            <div className="flex items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setUnitSystem("metric")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  unitSystem === "metric" ? "bg-white text-slate-900 shadow-xs" : "text-slate-600"
                }`}
              >
                {t("nav.metricUnits")}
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
                {t("nav.imperialUnits")}
              </button>
            </div>

            {user && (
              <div className="flex items-center gap-2">
                <span className="hidden text-xs font-medium text-slate-700 sm:inline">
                  {user.display_name}
                </span>
                <button
                  type="button"
                  data-testid="open-profile-settings-btn"
                  onClick={() => setProfileOpen(true)}
                  className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  {t("nav.profileSettings")}
                </button>
                <button
                  type="button"
                  onClick={onSignOut}
                  className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  {t("nav.signOut")}
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        {checkingAuth ? (
          <div className="py-16 text-center text-sm text-slate-600">
            {t("nav.restoringSession")}
          </div>
        ) : !token || !user ? (
          <AuthView onAuthenticated={onAuthenticated} />
        ) : (
          <Suspense
            fallback={
              <div className="py-16 text-center text-sm text-slate-600" role="status">
                {t("nav.loadingWorkspace")}
              </div>
            }
          >
            {selectedProjectId ? (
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
          </Suspense>
        )}
      </main>

      {token && user && (
        <UserProfileModal
          open={profileOpen}
          token={token}
          user={user}
          onClose={() => setProfileOpen(false)}
          onUserUpdated={onUserUpdated}
        />
      )}

      <footer className="border-t border-slate-200 bg-white px-6 py-3 text-center text-xs text-slate-500">
        {t("footer.disclaimer")}
      </footer>
    </div>
  );
}

export default App;
