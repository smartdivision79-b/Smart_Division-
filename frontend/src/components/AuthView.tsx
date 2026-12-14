import { useState, type FormEvent } from "react";
import { loginUser, registerUser } from "../api/client";
import { useI18n } from "../i18n/I18nContext";
import type { TokenResponse } from "../types/api";

interface AuthViewProps {
  onAuthenticated: (auth: TokenResponse) => void;
}

export function AuthView({ onAuthenticated }: AuthViewProps) {
  const { language, t } = useI18n();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);

    if (mode === "register" && password !== confirmPassword) {
      setError(t("auth.passwordsMismatch"));
      setSubmitting(false);
      return;
    }

    try {
      const result =
        mode === "login"
          ? await loginUser({ email: email.trim(), password })
          : await registerUser({
              email: email.trim(),
              display_name: displayName.trim(),
              password,
              preferred_language: language,
            });
      onAuthenticated(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("auth.authFailedFallback"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-md px-4 py-12">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="mb-6">
          <h2 className="text-xl font-semibold text-slate-900">
            {mode === "login" ? t("auth.signInTitle") : t("auth.registerTitle")}
          </h2>
          <p className="mt-1 text-sm text-slate-600">{t("auth.subtitle")}</p>
        </div>

        <div
          role="tablist"
          aria-label={t("auth.modeAria")}
          className="mb-5 grid grid-cols-2 rounded-lg bg-slate-100 p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            onClick={() => {
              setMode("login");
              setConfirmPassword("");
              setError(null);
            }}
            className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${
              mode === "login"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {t("auth.tabSignIn")}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${
              mode === "register"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {t("auth.tabRegister")}
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800"
          >
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          {mode === "register" && (
            <div>
              <label htmlFor="auth-name" className="block text-sm font-medium text-slate-700">
                {t("auth.nameLabel")}
              </label>
              <input
                id="auth-name"
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder={t("auth.namePlaceholder")}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label htmlFor="auth-email" className="block text-sm font-medium text-slate-700">
              {t("auth.emailLabel")}
            </label>
            <input
              id="auth-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder={t("auth.emailPlaceholder")}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="auth-password" className="block text-sm font-medium text-slate-700">
              {t("auth.passwordLabel")}
            </label>
            <input
              id="auth-password"
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={
                mode === "register"
                  ? t("auth.passwordMinPlaceholder")
                  : t("auth.passwordEnterPlaceholder")
              }
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
            />
          </div>

          {mode === "register" && (
            <div>
              <label
                htmlFor="auth-confirm-password"
                className="block text-sm font-medium text-slate-700"
              >
                {t("auth.confirmPasswordLabel")}
              </label>
              <input
                id="auth-confirm-password"
                type="password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder={t("auth.confirmPasswordPlaceholder")}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {submitting
              ? t("auth.waitingBtn")
              : mode === "login"
                ? t("auth.submitSignIn")
                : t("auth.submitRegister")}
          </button>
        </form>

        <p className="mt-5 border-t border-slate-100 pt-4 text-xs text-slate-500">
          {t("auth.subscriptionNotice")}
        </p>
      </div>
    </div>
  );
}
