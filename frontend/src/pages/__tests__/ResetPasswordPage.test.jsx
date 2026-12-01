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
  resetPassword: vi.fn(),
  resendVerification: vi.fn(),
}));

import { resetPassword } from "../../api/auth";
import ResetPasswordPage from "../ResetPasswordPage";

const TOKEN = "3f2b8c1e-1111-4222-8333-944455556666";

function renderPage(url = `/reset-password?token=${TOKEN}`) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <I18nProvider>
        <ResetPasswordPage />
      </I18nProvider>
    </MemoryRouter>
  );
}

async function fill(password, confirm = password) {
  await userEvent.type(document.getElementById("reset-password"), password);
  await userEvent.type(document.getElementById("reset-confirm"), confirm);
  await userEvent.click(screen.getByRole("button", { name: /^reset password$/i }));
}

describe("ResetPasswordPage", () => {
  beforeEach(() => {
    window.localStorage.setItem("ewp_language", "en");
    resetPassword.mockReset();
    openAuthModal.mockReset();
  });

  it("without a token explains the problem and offers a new link", () => {
    renderPage("/reset-password");
    expect(screen.getByRole("alert")).toHaveTextContent(/link from the password reset email/i);
    expect(screen.getByRole("link", { name: /request new reset link/i })).toHaveAttribute(
      "href",
      "/forgot-password"
    );
  });

  it("applies the registration rules: too short", async () => {
    renderPage();
    await fill("Short1!");
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 8 characters/i);
    expect(resetPassword).not.toHaveBeenCalled();
  });

  it("applies the registration rules: mismatch", async () => {
    renderPage();
    await fill("LongPass1!", "LongPass2!");
    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);
    expect(resetPassword).not.toHaveBeenCalled();
  });

  it("shows the same strength meter as registration", async () => {
    renderPage();
    await userEvent.type(document.getElementById("reset-password"), "Password1!");
    expect(screen.getByText(/^Strong$/i)).toBeInTheDocument();
  });

  it("has a show/hide toggle for the new password", async () => {
    renderPage();
    const input = document.getElementById("reset-password");
    expect(input.type).toBe("password");
    await userEvent.click(screen.getAllByRole("button", { name: /show password/i })[0]);
    expect(input.type).toBe("text");
  });

  it("success: sends token + password and offers sign-in", async () => {
    resetPassword.mockResolvedValue({ detail: "ok" });
    renderPage();
    await fill("BrandNew#2026");
    await waitFor(() => expect(resetPassword).toHaveBeenCalledWith(TOKEN, "BrandNew#2026"));
    expect(await screen.findByText(/Password reset successfully/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: /^sign in$/i }));
    expect(openAuthModal).toHaveBeenCalledTimes(1);
  });

  it("weak password from the server keeps the form and lists the reasons", async () => {
    resetPassword.mockRejectedValue({
      response: {
        status: 400,
        data: { code: "weak_password", messages: ["This password is too common."] },
      },
    });
    renderPage();
    await fill("password123");
    expect(await screen.findByRole("alert")).toHaveTextContent(/too weak/i);
    expect(screen.getByText("This password is too common.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^reset password$/i })).toBeInTheDocument();
  });

  it.each([
    ["expired", /has expired/i],
    ["already_used", /already been used/i],
    ["invalid", /Invalid reset link/i],
  ])("link error %s offers a new link", async (code, text) => {
    resetPassword.mockRejectedValue({ response: { status: 400, data: { code } } });
    renderPage();
    await fill("BrandNew#2026");
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.getByRole("link", { name: /request new reset link/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /back to sign in/i })).toBeInTheDocument();
  });

  it("is localized (ru, kz)", () => {
    window.localStorage.setItem("ewp_language", "ru");
    const { unmount } = renderPage();
    expect(screen.getByRole("heading", { name: "Установить новый пароль" })).toBeInTheDocument();
    unmount();
    window.localStorage.setItem("ewp_language", "kz");
    renderPage();
    expect(screen.getByRole("heading", { name: "Жаңа құпиясөз орнату" })).toBeInTheDocument();
  });
});
