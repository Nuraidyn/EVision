import React from "react";
import { Link } from "react-router-dom";

import { useUI } from "../context/UIContext";

/**
 * Link back to sign-in used on the password-recovery pages. The app has no
 * /login route: sign-in lives in the auth modal, so this goes to the home page
 * and opens the modal (when the UI context is available).
 */
export default function SignInLink({ children, className = "text-xs text-muted hover:text-primary block" }) {
  const ui = useUI();
  return (
    <Link to="/" className={className} onClick={() => ui?.openAuthModal?.()}>
      {children}
    </Link>
  );
}
