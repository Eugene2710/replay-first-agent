# Replay First Agent

An agent that operates business applications through the screen. It learns a workflow once, replays it without calling a language model, and asks the model for help only when something has changed.

> **Status:** planning. Nothing here has been measured yet, and results will be added once the experiments are run.

## The problem

Some business applications have no application programming interface (API) and no usable file import. Staff retype data into them by hand. Teams that automate this work usually choose between two options:

- **Fixed scripts:** fast, but they break or do the wrong thing when a screen changes.
- **AI agents:** they adapt to changes, but they are slow because the model decides every step.

This project tests one question: **can combining the two give the speed of a script without wrong entries when the screen changes?**

## Example workflow

Checking a carrier invoice and recording the bill, using made-up data:

1. Open an invoice on a carrier website.
2. Compare the amount charged with the agreed price, using ordinary code.
3. If they match, enter the bill in GnuCash, a desktop accounting application.
4. If they do not match, mark the invoice as disputed and leave it for a person.
5. Read the saved record back and confirm the amount is right to the cent.

Invoices are the example, not the product. A different workflow should need new saved steps and rules, not a new engine.

## Who it is for

- **Engineers** building automation for applications that can only be used through a screen.
- **The teams they support,** such as accounts payable and logistics staff who retype the same data between systems.

This is a prototype for learning and measurement. It is not ready for real financial records.

## Goals

- Complete the same workflow across one browser application and one desktop application, using one engine.
- Make no model calls on a repeat run when the screen has not changed.
- Send only the changed step back to the model, not the whole workflow.
- Stop instead of guessing when a screen or a saved record is not as expected.
- Compare three approaches: **script only, agent only and combined**.

**Measurements:** success rate, time per task, model calls, cost and wrong entries.

## Not included

- Reading complicated or scanned invoices
- Real customer, company or payment data
- Making payments
- Running many tasks at the same time

## Architecture

```mermaid
flowchart TD
    A["Task: record invoice INV-203"] --> B["Engine: next step"]
    B --> C{"Step is known and screen matches?"}
    C -- Yes --> D["Replay saved step"]
    C -- No --> E["Model plans the step"]
    D --> F{"Safety check: action allowed?"}
    E --> F
    F -- Yes --> G["Browser or desktop application"]
    F -- No --> H["Stop and ask a person"]
    G --> I{"Result is as expected?"}
    I -- Yes --> J["Log it, and save new steps"]
    I -- No --> H
    J --> B
```

| Part | What it does |
|---|---|
| **Engine** | Runs the workflow and decides between replay and the model |
| **Step store** | Keeps verified steps, with placeholders such as `{invoice_number}` |
| **Browser adapter** | Reads and operates the carrier website through its page structure |
| **Desktop adapter** | Operates GnuCash through its accessibility tree, the list of controls that screen readers use. The line-item grid is missing from that list, so it is filled by keyboard and checked against the status bar |
| **Screenshot backup** | Used when a control cannot be found by name |
| **Model planner** | Plans steps that are new or have changed |
| **Safety check** | Blocks actions that are not allowed, using code instead of a prompt |
| **Verifier** | Reads the saved record back and compares it with the source |
| **Run log** | Records each step, its timing and whether the model was called |

### Design rules

1. Find controls by name first, and use screenshots only as a backup.
2. Use ordinary code wherever the rule is clear, such as comparing two amounts.
3. Save a new step only after its result has been verified.
4. When unsure, stop. A slow result is better than a wrong entry.

## Prerequisites

**To run it**

- Docker, which will hold the virtual desktop, GnuCash and the carrier website
- An API key for one supported language model. The planner will sit behind a small interface, so the provider can be changed in the settings:
  - **Built with:** Anthropic Claude
  - **Benchmarked against:** Mistral, using the same invoices, instructions and tools

**To develop it**

- Python 3.12
- [uv](https://docs.astral.sh/uv/) for dependencies
- Git

**Planned tools**

- Playwright for the browser
- AT-SPI, the Linux accessibility interface, for the desktop
- SQLite for saved steps and run logs
- Pydantic for data formats
- pytest, ruff, black and mypy in strict mode for code quality

**Helpful to know first**

- How a tool-calling loop works: the model asks for an action, your code runs it, and the result goes back to the model
- How to enter one vendor bill in GnuCash by hand: see [the walkthrough](docs/BY_HAND.md)

## When not to use this approach

Use an API, a file import or direct database access if one is available. Operating the screen should be the last resort.

GnuCash can import bills from a file. It is used here as a stand-in for an application that cannot.

## Related work

[OpenAdapt](https://github.com/OpenAdaptAI/OpenAdapt) and [Workflow Use](https://github.com/browser-use/workflow-use) already record and replay workflows. This project does not claim to invent the idea. It is a small version built to measure when replay is safe and when it is not.
