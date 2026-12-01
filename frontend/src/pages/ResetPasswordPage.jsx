import React, { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { resetPassword } from "../api/auth";
import { PasswordInput, PasswordStrengthMeter } from "../components/AuthPanel";
import SignInLink from "../components/SignInLink";
import { useI18n } from "../context/I18nContext";
import { validateNewPassword } from "../utils/passwordStrength";

// Link problems end the flow (the user needs a new link).
const LINK_ERROR_KEYS = {
  expired: "resetPwd.expired",
  already_used: "resetPwd.used",
  invalid: "resetPwd.invalid",
};

export default function ResetPasswordPage() {
  const { t } = useI18n();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";

  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [status, setStatus] = useState("idle"); // idle | submitting | success | linkError
  const [linkErrorCode, setLinkErrorCode] = useState(null);
  const [formError, setFormError] = useState("");
  const [serverMessages, setServerMessages] = useState([]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setFormError("");
    setServerMessages([]);

    // Same client-side rules as registration.
    const ruleError = validateNewPassword(password, confirm);
    if (ruleError) {
      setFormError(t(ruleError));
      return;
    }

    setStatus("submitting");
    try {
      await resetPassword(token, password);
      setStatus("success");
    } catch (err) {
      const response = err?.response;
      const code = response?.data?.code;
      if (code && LINK_ERROR_KEYS[code]) {
        setLinkErrorCode(code);
        setStatus("linkError");
        return;
      }
      if (code === "weak_password") {
        setFormError(t("resetPwd.weak"));
        const messages = response?.data?.messages;
        setServerMessages(Array.isArray(messages) ? messages.map(String) : []);
      } else if (response?.status === 429) {
        setFormError(t("auth.rateLimited"));
      } else if (!response) {
        setFormError(t("auth.networkError"));
      } else if (response.status >= 500) {
        setFormError(t("auth.serverError"));
      } else {
        setFormError(t("auth.errorUnknown"));
      }
      setStatus("idle");
    }
  };

  if (!token) {
    return (
      <div className="panel max-w-md mx-auto mt-16 space-y-4">
        <h2 className="panel-title">{t("resetPwd.title")}</h2>
        <p className="text-sm text-rose-300" role="alert">{t("resetPwd.missingToken")}</p>
        <Link to="/forgot-password" className="btn-secondary inline-block">
          {t("resetPwd.requestNew")}
        </Link>
        <SignInLink>{t("resetPwd.backToLogin")}</SignInLink>
      </div>
    );
  }

  return (
    <div className="panel max-w-md mx-auto mt-16 space-y-4">
      <h2 className="panel-title">{t("resetPwd.title")}</h2>

      {status === "success" && (
        <div className="space-y-3" role="status">
          <div className="text-emerald-400 text-2xl" aria-hidden="true">✓</div>
          <p className="text-sm">{t("resetPwd.success")}</p>
          <SignInLink className="btn-primary inline-block">{t("verifyPage.signIn")}</SignInLink>
        </div>
      )}

      {status === "linkError" && (
        <div className="space-y-3">
          <p className="text-sm text-rose-300" role="alert">
            {t(LINK_ERROR_KEYS[linkErrorCode] || "resetPwd.invalid")}
          </p>
          <Link to="/forgot-password" className="btn-secondary inline-block">
            {t("resetPwd.requestNew")}
          </Link>
          <SignInLink>{t("resetPwd.backToLogin")}</SignInLink>
        </div>
      )}

      {(status === "idle" || status === "submitting") && (
        <form onSubmit={handleSubmit} className="space-y-3">
          <p className="text-xs text-muted">{t("resetPwd.subtitle")}</p>
          <label className="label" htmlFor="reset-password">{t("resetPwd.newPassword")}</label>
          <PasswordInput
            id="reset-password"
            name="newPassword"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            t={t}
            show={showPassword}
            onToggle={() => setShowPassword((v) => !v)}
          />
          <PasswordStrengthMeter password={password} t={t} />

          <label className="label" htmlFor="reset-confirm">{t("resetPwd.confirmPassword")}</label>
          <PasswordInput
            id="reset-confirm"
            name="confirmNewPassword"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            required
            t={t}
            show={showConfirm}
            onToggle={() => setShowConfirm((v) => !v)}
          />

          {formError && (
            <div className="text-xs text-rose-300" role="alert">
              <p>{formError}</p>
              {serverMessages.length > 0 && (
                <ul className="list-disc pl-4 mt-1">
                  {serverMessages.map((m) => <li key={m}>{m}</li>)}
                </ul>
              )}
            </div>
          )}

          <button className="btn-primary" type="submit" disabled={status === "submitting"}>
            {status === "submitting" ? t("auth.processing") : t("resetPwd.submit")}
          </button>
          <SignInLink>{t("resetPwd.backToLogin")}</SignInLink>
        </form>
      )}
    </div>
  );
}
