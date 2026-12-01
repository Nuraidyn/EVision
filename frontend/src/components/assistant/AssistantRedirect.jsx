import React, { useEffect } from "react";
import { Navigate } from "react-router-dom";

import { useAssistant } from "../../context/AssistantContext";

/* Old AI Mentor URL (/ai-mentor): go home and open the assistant widget instead. */
export default function AssistantRedirect() {
  const assistant = useAssistant();
  const openAssistant = assistant?.openAssistant;
  useEffect(() => {
    openAssistant?.();
  }, [openAssistant]);
  return <Navigate to="/" replace />;
}
