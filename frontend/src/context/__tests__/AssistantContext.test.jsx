import React, { useState } from "react";
import { act, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  AssistantProvider,
  mergePageContext,
  useAssistant,
  useAssistantPageContext,
} from "../AssistantContext";
import { boundHistory, compactState } from "../../api/assistantApi";

function Probe() {
  const a = useAssistant();
  return <pre data-testid="ctx">{JSON.stringify(a.pageContext)}</pre>;
}

function Page({ country }) {
  useAssistantPageContext({ title: "Research", state: { tab: "methods" } });
  return <Tab country={country} />;
}

function Tab({ country }) {
  useAssistantPageContext({
    level: 1,
    title: "Methods",
    summary: `${country}, h=3`,
    state: { country, horizon: 3 },
    suggestions: ["Why?"],
  });
  return null;
}

function Harness() {
  const [country, setCountry] = useState("KZ");
  const [show, setShow] = useState(true);
  return (
    <AssistantProvider>
      {show && <Page country={country} />}
      <button onClick={() => setCountry("BR")}>br</button>
      <button onClick={() => setShow(false)}>hide</button>
      <Probe />
    </AssistantProvider>
  );
}

const read = () => JSON.parse(screen.getByTestId("ctx").textContent);

describe("useAssistantPageContext", () => {
  it("merges page and tab entries by level, updates and clears on unmount", () => {
    render(<Harness />);
    expect(read()).toEqual({
      title: "Research › Methods",
      summary: "KZ, h=3",
      state: { tab: "methods", country: "KZ", horizon: 3 },
      suggestions: ["Why?"],
    });

    act(() => screen.getByText("br").click());
    expect(read().state.country).toBe("BR");
    expect(read().summary).toBe("BR, h=3");

    act(() => screen.getByText("hide").click());
    expect(read()).toBeNull();
  });

  it("is a no-op without a provider", () => {
    function Lonely() {
      useAssistantPageContext({ title: "x" });
      return <span>ok</span>;
    }
    render(<Lonely />);
    expect(screen.getByText("ok")).toBeInTheDocument();
  });

  it("mergePageContext orders by level, not by registration order", () => {
    const merged = mergePageContext({
      a: { seq: 1, level: 1, title: "Tab" },
      b: { seq: 2, level: 0, title: "Page", state: { x: 1 } },
    });
    expect(merged.title).toBe("Page › Tab");
    expect(merged.state).toEqual({ x: 1 });
  });
});

describe("assistant payload helpers", () => {
  it("bounds history to the limits and starts with a user turn", () => {
    const msgs = [{ role: "assistant", content: "hi" }];
    for (let i = 0; i < 10; i++) msgs.push({ role: "user", content: `q${i}` }, { role: "assistant", content: `a${i}` });
    msgs.push({ role: "assistant", content: "boom", error: true }, { role: "user", content: "last" });
    const out = boundHistory(msgs);
    expect(out.length).toBeLessThanOrEqual(12);
    expect(out[0].role).toBe("user");
    expect(out[out.length - 1]).toEqual({ role: "user", content: "last" });
    expect(out.some((m) => m.content === "boom")).toBe(false);
  });

  it("compacts an oversized page state", () => {
    const big = { a: 1, blob: "x".repeat(5000) };
    expect(compactState(big)).toEqual({ a: 1, truncated: true });
    expect(compactState({ a: 1 })).toEqual({ a: 1 });
    expect(compactState(null)).toBeUndefined();
  });
});
