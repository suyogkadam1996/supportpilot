# Customer brief: ShopEase support

> **Why this file exists:** Forward Deployed Engineers (FDEs) start with the customer's problem, not with code.
> This one page is what we would agree with the client before building. Every later decision
> (what to build first, how to test it, when it is "good enough") points back here.
> ShopEase is a made-up company, so all data in this repo is fake.

## Who the customer is

**ShopEase** is a mid-sized online shop that sells home and kitchen products in one country.

- About 40,000 orders a month
- A support team of 6 people, working 9:00–18:00 on weekdays
- Customers contact support through web chat and email

## Their pain

1. **Too many repeat questions.** Roughly 6 in 10 messages are the same few questions: "Where is my order?",
   "How do I return this?", "When will my refund arrive?". Agents spend most of the day copying order
   status from the admin panel into replies.
2. **Slow answers out of hours.** Messages sent in the evening or at weekends wait until the next working day.
   Customers then send a second message, which doubles the work.
3. **Lost context.** When a customer writes again, the agent has to re-read old emails to know their history.
4. **Messy tickets.** Tickets arrive with no category or priority, so urgent problems (damaged goods,
   double charges) sit in the same queue as simple questions.

## What we will build (SupportPilot)

An AI support agent that:

- answers questions from ShopEase's own policy documents, and says which document it used
- looks up a customer's orders, only for the customer who is signed in
- sorts each ticket by category and priority, and drafts a reply for the human agent
- remembers each customer's history across conversations
- hands the conversation to a human when it is unsure, and never invents order details or policies

## What it will NOT do (scope limits)

- No refunds, cancellations or changes to orders by the AI. It can only read orders and create tickets.
  *Why:* money-moving actions need a human until the system has proven itself.
- No access to payment details.

## How we measure success

| Metric | Target | How we measure it |
|---|---|---|
| **Deflection rate**: share of conversations solved without a human | ≥ 60% | Test set of 50 realistic questions |
| **Answer accuracy** on the test set | ≥ 90% correct | Each answer checked against the expected answer |
| **Wrong-data incidents**: invented orders or policies, or one customer seeing another's data | 0 | Specific test questions designed to trigger them |
| **Handoff quality**: unsure cases go to a human with a summary | 100% of unsure cases | Test questions with no answer in the documents |
| **Response time** | < 5 seconds per reply | Timed in tests |

## Constraints

- **Budget: free.** Free tiers only while we prove the idea (see `docs/decisions/0001-free-cloud-stack.md`).
- **Data:** fake data only, because the free Gemini tier may use prompts to improve Google's products.
- **Hardware:** the developer laptop has 4 GB of RAM, so everything runs in GitHub Codespaces.
