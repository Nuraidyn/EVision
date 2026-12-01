import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../../api/assistantApi", async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, askAssistant: vi.fn() };
});

import { askAssistant } from "../../api/assistantApi";
import AssistantWidget from "../assistant/AssistantWidget";
import AskAssistantPanel from "../assistant/AskAssistantPanel";
import AssistantRedirect from "../assistant/AssistantRedirect";
import { AssistantProvider, useAssistantPageContext } from "../../context/AssistantContext";
import { I18nProvider } from "../../context/I18nContext";

function ResearchPage() {
  useAssistantPageContext({ title: "Inflation research", state: { tab: "methods" } });
  return <ResearchTab />;
}
function ResearchTab() {
  useAssistantPageContext({ level: 1, title: "Methods compared", summary: "KZ, h=3", state: { country: "KZ", horizon_months: 3 } });
  const navigate = useNavigate();
  return (
    <>
      <button onClick={() => navigate("/other")}>go-other</button>
      <AskAssistantPanel hasData questions={["Explain this chart"]} />
    </>
  );
}
function OtherPage() {
  return <p>other page</p>;
}

function renderApp(path = "/inflation-research") {
  return render(
    <I18nProvider>
      <AssistantProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/" element={<p>home page</p>} />
            <Route path="/inflation-research" element={<ResearchPage />} />
            <Route path="/other" element={<OtherPage />} />
            <Route path="/ai-mentor" element={<AssistantRedirect />} />
          </Routes>
          <AssistantWidget />
        </MemoryRouter>
      </AssistantProvider>
    </I18nProvider>
  );
}

const answer = (text, extra = {}) => ({
  answer: text,
  model: "fake",
  seconds: 0.1,
  tier: "anonymous",
  quota: { limit: 10, remaining: 9, window_seconds: 3600 },
  ...extra,
});

describe("AssistantWidget", () => {
  beforeEach(() => {
    window.localStorage.setItem("ewp_language", "en");
    askAssistant.mockReset();
  });

  it("opens and closes from the launcher and with Escape", async () => {
    const user = userEvent.setup();
    renderApp();
    expect(screen.queryByTestId("assistant-panel")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Open the AI assistant" }));
    const panel = screen.getByRole("dialog", { name: "EVision assistant" });
    expect(panel).toBeInTheDocument();
    expect(screen.getByLabelText("Your question")).toHaveFocus();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByTestId("assistant-panel")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Open the AI assistant" })).toHaveFocus();

    await user.click(screen.getByTestId("assistant-launcher"));
    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByTestId("assistant-panel")).not.toBeInTheDocument());
  });

  it("shows the page context and sends route, language and page state with the question", async () => {
    const user = userEvent.setup();
    askAssistant.mockResolvedValue(answer("This page compares **three** methods.\n- split\n- ACI"));
    renderApp();
    await user.click(screen.getByTestId("assistant-launcher"));

    expect(screen.getByTestId("assistant-context")).toHaveTextContent(
      "Context: Inflation research › Methods compared › KZ, h=3"
    );
    await user.click(screen.getByRole("button", { name: "Show the data sent" }));
    expect(screen.getByTestId("assistant-data")).toHaveTextContent('"country": "KZ"');

    await user.type(screen.getByLabelText("Your question"), "What does this page show?{Enter}");

    await waitFor(() => expect(screen.getByTestId("assistant-answer")).toBeInTheDocument());
    const [body] = askAssistant.mock.calls[0];
    expect(body.messages).toEqual([{ role: "user", content: "What does this page show?" }]);
    expect(body.page).toEqual({
      route: "/inflation-research",
      title: "Inflation research › Methods compared › KZ, h=3",
      language: "en",
      state: { tab: "methods", country: "KZ", horizon_months: 3 },
    });
    const ans = screen.getByTestId("assistant-answer");
    expect(within(ans).getByText("three").tagName).toBe("STRONG");
    expect(within(ans).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByTestId("assistant-sent-context")).toHaveTextContent("KZ, h=3");
    expect(screen.getByTestId("assistant-quota")).toHaveTextContent("9 questions left this hour");
  });

  it("keeps the conversation while navigating and sends the new route", async () => {
    const user = userEvent.setup();
    askAssistant.mockResolvedValueOnce(answer("First answer")).mockResolvedValueOnce(answer("Second answer"));
    renderApp();
    await user.click(screen.getByTestId("assistant-launcher"));
    await user.type(screen.getByLabelText("Your question"), "First?{Enter}");
    await screen.findByText("First answer");

    await user.click(screen.getByText("go-other"));
    expect(screen.getByText("other page")).toBeInTheDocument();
    expect(screen.getByText("First answer")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Your question"), "Second?{Enter}");
    await screen.findByText("Second answer");
    const [body] = askAssistant.mock.calls[1];
    expect(body.page.route).toBe("/other");
    expect(body.page.state).toBeUndefined();
    expect(body.messages.map((m) => m.content)).toEqual(["First?", "First answer", "Second?"]);
  });

  it("shows a localized error for 503 and 429 and can retry", async () => {
    const user = userEvent.setup();
    askAssistant
      .mockRejectedValueOnce({ response: { status: 503 } })
      .mockRejectedValueOnce({ response: { status: 429 } })
      .mockResolvedValueOnce(answer("Recovered"));
    renderApp();
    await user.click(screen.getByTestId("assistant-launcher"));
    await user.type(screen.getByLabelText("Your question"), "Hello?{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("The assistant is unavailable right now");

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Question limit reached");
    expect(screen.getAllByText("Hello?")).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByText("Recovered");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    const [body] = askAssistant.mock.calls[2];
    expect(body.messages).toEqual([{ role: "user", content: "Hello?" }]);
  });

  it("suggestion chips and the page panel ask right away", async () => {
    const user = userEvent.setup();
    askAssistant.mockResolvedValue(answer("ok"));
    renderApp();
    await user.click(screen.getByRole("button", { name: "Explain this chart" }));
    expect(screen.getByTestId("assistant-panel")).toBeInTheDocument();
    await waitFor(() => expect(askAssistant).toHaveBeenCalledTimes(1));
    expect(askAssistant.mock.calls[0][0].messages[0].content).toBe("Explain this chart");

    await user.click(screen.getByTestId("assistant-new"));
    await user.click(screen.getByRole("button", { name: "What does this page show?" }));
    await waitFor(() => expect(askAssistant).toHaveBeenCalledTimes(2));
  });

  it("minimises to the header and restores", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByTestId("assistant-launcher"));
    await user.click(screen.getByRole("button", { name: "Minimise" }));
    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expand" }));
    expect(screen.getByLabelText("Your question")).toBeInTheDocument();
  });

  it("redirects the old /ai-mentor URL home and opens the assistant", async () => {
    renderApp("/ai-mentor");
    expect(await screen.findByText("home page")).toBeInTheDocument();
    expect(screen.getByTestId("assistant-panel")).toBeInTheDocument();
  });

  it("traps focus inside the open panel", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByTestId("assistant-launcher"));
    const panel = screen.getByTestId("assistant-panel");
    const focusables = panel.querySelectorAll("button:not([disabled]), textarea");
    focusables[focusables.length - 1].focus();
    await user.tab();
    expect(panel.contains(document.activeElement)).toBe(true);
  });
});
