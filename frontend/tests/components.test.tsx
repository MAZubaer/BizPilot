import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import ApprovalCard from "@/components/ApprovalCard";
import MessageBubble from "@/components/MessageBubble";
import SourceChips from "@/components/SourceChips";
import type { ChatMessage } from "@/lib/types";

afterEach(cleanup);

const answer = (over: Partial<ChatMessage> = {}): ChatMessage => ({
  id: "m1", role: "assistant", text: "Khulna was **82.01%** of target.", charts: [], sources: [], traces: [],
  pending: false, ...over,
});
const noop = () => {};

describe("MessageBubble", () => {
  it("renders markdown and lists unverified numbers and citations", () => {
    const done = {
      request_id: "a".repeat(32), status: "done", total_tokens: 4723, total_ms: 7861,
      unverified_numbers: ["77%"], unverified_citations: ["Procurement Policy, Section 9.9"], report: null,
    };
    render(<MessageBubble message={answer({ done })} busy={false} selected={false} onDecide={noop} onRetry={noop} onShowTrace={noop} />);
    expect(screen.getByText("82.01%").tagName).toBe("STRONG");
    expect(screen.getByText(/Could not verify/).parentElement?.textContent).toContain("77%, Procurement Policy, Section 9.9");
    expect(screen.getByText(/4,723 tokens/)).toBeTruthy();
  });

  it("shows no warning when everything was verified, and a Try again button on errors", async () => {
    const onRetry = vi.fn();
    render(
      <MessageBubble
        message={answer({ text: "", error: "Connection lost, try again.", retry: "Which region?" })}
        busy={false} selected={false} onDecide={noop} onRetry={onRetry} onShowTrace={noop}
      />,
    );
    expect(screen.queryByText(/Could not verify/)).toBeNull();
    expect(screen.getByRole("alert").textContent).toContain("Connection lost, try again.");
    await userEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(onRetry).toHaveBeenCalledWith("Which region?");
  });
});

describe("SourceChips", () => {
  it("expands a chip to show its snippet as plain text", async () => {
    render(<SourceChips sources={[{ doc_name: "Procurement Policy", section: "3.1", title: "Approval levels", snippet: "Above BDT 5,00,000: Director." }]} />);
    const chip = screen.getByRole("button", { name: /Procurement Policy · §3.1/ });
    expect(chip.getAttribute("aria-expanded")).toBe("false");
    await userEvent.click(chip);
    expect(chip.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("Above BDT 5,00,000: Director.")).toBeTruthy();
  });
});

describe("ApprovalCard", () => {
  const approval = { report_id: "rep_000000000001", title: "Q3 2026 sales review", preview_md: "## Summary\nAll good." };

  it("sends the decision with the note", async () => {
    const onDecide = vi.fn();
    render(<ApprovalCard approval={{ ...approval, state: "pending" }} disabled={false} onDecide={onDecide} />);
    await userEvent.type(screen.getByLabelText(/Note/), "Checked");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(onDecide).toHaveBeenCalledWith("rep_000000000001", "approve", "Checked");
  });

  it("disables the buttons while a request runs and shows the final status", () => {
    const { rerender } = render(<ApprovalCard approval={{ ...approval, state: "running" }} disabled onDecide={noop} />);
    expect((screen.getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Reject" }) as HTMLButtonElement).disabled).toBe(true);
    rerender(<ApprovalCard approval={{ ...approval, state: "rejected" }} disabled={false} onDecide={noop} />);
    expect(screen.getByText("Rejected")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});
