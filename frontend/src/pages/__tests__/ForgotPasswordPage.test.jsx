import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { I18nProvider } from "../../context/I18nContext";

const openAuthModal = vi.fn();
vi.mock("../../context/UIContext", () => ({
  useUI: () => ({ openAuthModal }),
}));
vi.mock("../../api/auth", () => ({
  forgotPassword: vi.fn(),
}));

import { forgotPassword } from "../../api/auth";
import ForgotPasswordPage from "../ForgotPasswordPage";

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/forgot-password"]}>
      <I18nProvider>
        <ForgotPasswordPage />
      </I18nProvider>
    </MemoryRouter>
  );
}

async function submit(email = "alice@example.com") {
  await userEvent.type(screen.getByLabelText(/email/i), email);
  await userEvent.click(screen.getByRole("button", { name: /send reset link/i }));
}

describe("ForgotPasswordPage", () => {
  beforeEach(() => {
    window.localStorage.setItem("ewp_language", "en");
    forgotPassword.mockReset();
    openAuthModal.mockReset();
  });

  it("sends the email and shows the neutral 'sent' state", async () => {
    forgotPassword.mockResolvedValue({ detail: "ok" });
    renderPage();
    await submit("alice@example.com");
    await waitFor(() => expect(forgotPassword).toHaveBeenCalledWith("alice@example.com"));
    expect(await screen.findByText(/If that email is registered/i)).toBeInTheDocument();
    expect(screen.getByText(/valid for 60 minutes/i)).toBeInTheDocument();
  });

  it("shows a rate-limit error on 429 and keeps the form", async () => {
    forgotPassword.mockRejectedValue({ response: { status: 429, data: {} } });
    renderPage();
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Too many attempts/i);
    expect(screen.getByRole("button", { name: /send reset link/i })).toBeInTheDocument();
  });

  it("shows a network error when the server is unreachable", async () => {
    forgotPassword.mockRejectedValue(new Error("Network Error"));
    renderPage();
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(/Cannot reach server/i);
  });

  it("'Send another link' returns to the form", async () => {
    forgotPassword.mockResolvedValue({});
    renderPage();
    await submit();
    await userEvent.click(await screen.findByRole("button", { name: /send another link/i }));
    expect(screen.getByRole("button", { name: /send reset link/i })).toBeInTheDocument();
  });

  it("'Back to sign in' goes home and opens the sign-in modal", async () => {
    renderPage();
    const link = screen.getByRole("link", { name: /back to sign in/i });
    expect(link).toHaveAttribute("href", "/");
    await userEvent.click(link);
    expect(openAuthModal).toHaveBeenCalledTimes(1);
  });

  it("is localized (ru, kz)", () => {
    window.localStorage.setItem("ewp_language", "ru");
    const { unmount } = renderPage();
    expect(screen.getByRole("heading", { name: "Сброс пароля" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Назад ко входу" })).toBeInTheDocument();
    unmount();
    window.localStorage.setItem("ewp_language", "kz");
    renderPage();
    expect(
      screen.getByRole("heading", { name: "Құпиясөзді қалпына келтіру" })
    ).toBeInTheDocument();
  });
});
