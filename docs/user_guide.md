# BizPilot user guide

This guide is for managers using BizPilot to get answers from company data and policies. No technical knowledge is needed.

> BizPilot runs on demo data for **Nobo Industries Ltd.**, a fictional Bangladeshi manufacturer:
> - three divisions: Building Materials, Textiles and Consumer Goods;
> - four regions: Dhaka, Chattogram, Khulna and Sylhet;
> - monthly sales from January 2025 to November 2026;
> - three policies: Procurement, Travel and Expense, and Leave.
>
> "Today" is **30 November 2026**, so "last quarter" means Q3 2026 (July–September). Amounts are in BDT, shown in crore and lakh.

---

## 1. The home screen

![Home screen with KPI cards, a 3D revenue chart and the agent team](screenshots/home-dark.png)

- **KPI cards** show this year's revenue, the target that was missed last quarter, the fastest-growing division and the policy breaches found. **Click a card** to ask the agents about it.
- **Textiles revenue by region** shows revenue per region. Use the division buttons to switch division and **Table** to see the exact numbers.
- **Agent team** lists the four agents and the model each one uses.
- The **sidebar** has **New chat**, sample questions under **Try asking**, your **Recent** chats (saved in this browser only) and **About the data**.
- The **sun/moon button** (top right) switches between dark and light themes.

## 2. Asking a question

Type in the box at the bottom and press **Enter**. **Shift + Enter** starts a new line; the limit is 1,000 characters. You can also click any question under **Try asking**.

Good questions name what you want to see and the time period:

| You want | Ask |
|---|---|
| A number or ranking | *Which region sells the most Textiles?* |
| A trend | *Show the monthly Textiles sales trend for 2026 as a line chart.* |
| A comparison with target | *Which region missed its sales target last quarter, and by how much?* |
| A policy answer | *What approval is needed for a purchase above 5 lakh taka?* |
| A compliance check | *Did any purchase orders break the procurement policy?* |
| A report | *Prepare a one-page sales review for management for Q3 2026.* |

**Follow-up questions** remember the conversation, for example *"Now only for Dhaka."* Click **New chat** to start fresh.

While the agents work, the status line shows what is happening (for example "Data agent: sql_query"). The answer appears once its numbers and citations have been checked.

BizPilot only **reads** data. Requests to change or delete data, reveal passwords or ignore its rules get a short, fixed refusal.

## 3. Reading the answer

![A conversation with a 3D bar chart and a line chart, and the finished agent run on the right](screenshots/conversation-dark.png)

Under each answer you see:
- **✓ numbers verified** (or **numbers and citations verified**): every number and policy section in the answer was found in the data or documents the agents actually used;
- the **tokens** used and the **time** taken;
- **View trace**, which opens the agent run for this answer (see section 6).

Two kinds of note can appear inside an answer:
- **Could not verify** (amber box): numbers or citations the checks could not match to a source. Treat them with care.
- **Not checked:** a rule the data cannot answer. Example: vendor conflicts of interest are not in the order records, so BizPilot says so instead of guessing.

## 4. Charts and tables

Every chart has a toolbar in its top-right corner:

| Button | What it does |
|---|---|
| **3D / Bars / Line / Donut** | Switch between the views that fit the data |
| **Table** | Show the exact values as a table (useful for screen readers and copying) |
| **PNG** | Download the chart as an image |
| **CSV** | Download the data for Excel |

Hover a column, a point or a slice to see its value. On a line chart you can also use the **arrow keys**. Below the chart, a summary line names the largest value.

## 5. Citations

![Light theme: a donut chart, a table of purchase orders that broke the policy, and violet citation chips](screenshots/light-theme.png)

Policy answers cite their source, for example **Procurement Policy · §3.1**.
- **Click a violet chip** to read the exact passage the answer is based on.
- **Other sections searched** lists sections the agent looked at but did not use.

For compliance questions, the doc agent first finds the rules and the data agent then checks the records against them. The table above shows the result: each order, who approved it and which rule it broke.

## 6. Approving a report

![The approval card: the Q3 2026 Sales Review with a note field and Reject / Approve buttons](screenshots/approval-card.png)

When you ask for a report, the report agent drafts it and the run **pauses** until you decide.

1. Read the preview in the **Awaiting your approval** card.
2. Optionally add a **Note**, for example *"Share with the Khulna team"*.
3. Click **Approve** or **Reject**.

The card then shows **Approved** or **Rejected**, and the decision is saved with the report. While a report is waiting you cannot ask anything new; the question box says *"Approve or reject the report to continue"*. Nothing is sent before you approve.

## 7. The agent run panel (trace)

![The agent graph mid-replay: Supervisor and Doc agent done, Data agent active with a fallback badge](screenshots/agent-graph-dark.png)

The right-hand panel shows how the selected answer was produced. On smaller screens, open it with the **pulse button** in the header or **View trace** under an answer.

- **Status line:** running, waiting for approval, failed, or done with the total time.
- **Agent graph:** Supervisor → Doc / Data / Report agent → Final answer. Each node shows a state:
  - **active**: working now, with moving dashes on the line into it;
  - **done**;
  - **not used**: this question did not need that agent;
  - **error**.

  A **fallback** badge means the first model was busy or over its limit and a backup model answered. On a computer the graph tilts gently as you move the mouse; with reduced motion turned on, it stays flat.
- **Trace:** every step grouped by agent: the plan, the tools called, the models used, tokens and time. Click **▸ N rows** to see each step.
- **Totals:** tokens (and how many were cached), LLM and tool calls, and total time.
- **Replay** plays a finished run again, one agent stage every 1.2 seconds. **Stop replay** ends it.

## 8. Command palette

![The command palette with "target" typed: Ask BizPilot, matching questions and actions](screenshots/command-palette.png)

Press **Ctrl + K** (**⌘ K** on a Mac), or click **Search or ask anything…** in the header. Start typing to filter:

- **Ask**: send what you typed as a question;
- **Questions**: sample questions and questions you asked before;
- **Actions**: New chat, switch theme, open the pending report, view the last agent trace, export the last chart as CSV;
- **Recent chats**: reopen an earlier conversation.

Use **↑ ↓** to move, **Enter** to run and **Esc** to close.

## 9. Phone and tablet

![BizPilot on a phone: home, a chart answer and the agent run drawer](screenshots/phone.png)

On narrow screens:
- the sidebar opens from the **menu button** (top left);
- the agent run opens from the **pulse button** (top right);
- both open as drawers that close with the **×** button or **Esc**.

Every button is large enough to tap.

## 10. Keyboard and accessibility

- Press **Tab** first to reach **Skip to content**.
- Every control has a visible focus ring and can be used with the keyboard alone.
- Charts have a **Table** view. KPI cards and chart legends include the exact numbers for screen readers. The agent graph reads as a list such as "Data agent: done".
- If your system asks for **reduced motion**, BizPilot turns off all animation and the 3D tilt, and numbers appear at their final value straight away.

## Tips

- **Name the period:** "last quarter", "the last 6 months" or "Jan–Nov 2026".
- **Ask for a chart type** if you want one: "as a line chart", "as a pie chart".
- **One question per message** gives the fastest answers. Combined requests (policy + data + report) work, but take longer.
- **If an answer says "Could not verify",** check the table or the cited passage before you use that number.
