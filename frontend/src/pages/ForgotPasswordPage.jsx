import React, { useState } from "react";

import { forgotPassword } from "../api/auth";
import SignInLink from "../components/SignInLink";
import { useI18n } from "../context/I18nContext";

export default function ForgotPasswordPage() {
  const { t } = useI18n();
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState("idle"); // idle | submitting | sent
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setStatus("submitting");
    try {
      await forgotPassword(email.trim());
      // The server answers 200 whether or not the email exists (no enumeration).
      setStatus("sent");
    } catch (err) {
      const httpStatus = err?.response?.status;
      if (httpStatus === 429) {
        setError(t("auth.rateLimited"));
      } else if (!err?.response) {
        setError(t("auth.networkError"));
      } else if (httpStatus >= 500) {
        setError(t("auth.serverError"));
      } else {
        // Any other answer still must not reveal whether the account exists.
        setStatus("sent");
        return;
      }
      setStatus("idle");
    }
  };

  return (
    <div className="panel max-w-md mx-auto mt-16 space-y-4">
      <h2 className="panel-title">{t("forgot.title")}</h2>

      {status === "sent" ? (
        <div className="space-y-3" role="status">
          <div className="text-emerald-400 text-2xl" aria-hidden="true">✓</div>
          <p className="text-sm">{t("forgot.sent")}</p>
          <p className="text-xs text-muted">{t("forgot.sentHint")}</p>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setStatus("idle");
              setError("");
            }}
          >
            {t("forgot.tryAgain")}
          </button>
          <SignInLink>{t("resetPwd.backToLogin")}</SignInLink>
        </div>
      ) : (
        <>
          <p className="text-xs text-muted">{t("forgot.subtitle")}</p>
          <form onSubmit={handleSubmit} className="space-y-3">
            <label className="label" htmlFor="forgot-email">{t("forgot.emailLabel")}</label>
            <input
              id="forgot-email"
              className="input w-full"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoComplete="email"
            />
            {error && (
              <p className="text-xs text-rose-300" role="alert">{error}</p>
            )}
            <button className="btn-primary" type="submit" disabled={status === "submitting"}>
              {status === "submitting" ? t("auth.processing") : t("forgot.submit")}
            </button>
          </form>
          <SignInLink>{t("resetPwd.backToLogin")}</SignInLink>
        </>
      )}
    </div>
  );
}
