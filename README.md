# Replay First Agent

Some business applications can only be used through their screen: they have no programming interface (API) and no usable file import. This project enters invoices into such an application. It repeats steps that worked before, without a language model. It can ask a model for help with a single step when the screen has changed, and it stops when it is unsure.

It is a prototype for learning and measuring, with made-up data only. Do not use it for real financial records.

## The question

Teams that automate this kind of work usually choose between two options, and this project compares them with a third:

- **Script only:** a program with fixed steps and no model. It is fast, but when the screen changes it can only stop.
- **Agent only:** a language model looks at the screen and chooses every action. It can adapt, but it is slow and every bill costs money.
- **Combined:** the program replays steps saved from an earlier run that was checked. Only a step that no longer fits the screen goes to the model. This is called a **repair**. After the repair, the replay goes on.

**Can the combined approach give the speed of a script without wrong entries when the screen changes?**

## The answer: partly

No approach saved a wrong bill in 85 runs. The combined approach was faster and cheaper than the agent, but slower than the script whenever the script worked. It is not a clear win.

Three terms used in the table:

- **GnuCash** is a free desktop accounting application. Here it stands in for an application without an API.
- **Tip of the Day** is a small window that GnuCash shows when it opens. The saved steps begin by closing it, so they expect to see it.
- **Safe stop** means that the program stopped without entering the bill. Nothing is wrong in the accounts, but a person has to do the work.

Each cell shows how many of 5 bills were entered, the median time for an entered bill, and the average model cost per run.

| Screen | Script only | Agent only | Combined | How combined did, and why |
|---|---|---|---|---|
| Unchanged | 5 of 5, 5.2 s, free | 5 of 5, 55.1 s, $0.0040 | 5 of 5, 12.2 s, free | **Worse than the script, better than the agent.** It compares the screen before and after each of 30 steps, but needs no model |
| Tip of the Day already closed | 5 of 5, 5.2 s, free | 5 of 5, 51.2 s, $0.0038 | 5 of 5, 24.3 s, $0.0004 | **Worse than the script, better than the agent.** It waits 10 seconds for the tip, then pays for a repair, and does so in every run. The script does not need the tip |
| Box renamed, new name not approved | 0 of 5, safe stops | 0 of 5, safe stops | 0 of 5, safe stops | **No better.** The safety check blocks a box whose name no person has approved |
| Box renamed and approved, but the model not told | 0 of 5, safe stops | 5 of 5, 54.9 s, $0.0045 | 1 of 5, 30.7 s, $0.0007 | **Worse than the agent.** The model saw only one step, and usually would not believe that the new name meant the old box |
| Box renamed and approved, and the model told | 0 of 5, safe stops | 5 of 5, 57.0 s, $0.0043 | 5 of 5, 27.0 s, $0.0006 | **Better than both.** The model had to do only one step |
| The next run after that repair | not run | not run | 5 of 5, 14.1 s, free | The new name was saved, so no model was needed |

"Renamed" means that the box `Billing ID` was really called `Reference` in GnuCash. "Approved" means that a person has confirmed that the new name is the old box.

**What this does not show**

- Five runs of each kind are few. Only one invoice, one model (Claude Haiku 5.5), one computer and one renamed box were measured.
- Only the bill in GnuCash was measured, not the website.
- Once a person has approved a new name, ordinary code could use it **without any model**. That was not built or measured. It would probably remove the need for a model in the one case where combined beat both others.

The full table and all limits are in [docs/RESULTS.md](docs/RESULTS.md).

## What it does

1. Opens an invoice on a small carrier website, which is part of this project. A carrier is a company that ships goods.
2. Compares the amount charged with the agreed price, in ordinary code.
3. If they are equal to the cent, enters the bill in GnuCash, posts it (records it in the accounts) and saves.
4. If they are not equal, notes a dispute in the run log and stops. GnuCash is not touched.
5. Reads the saved GnuCash file and compares it with the invoice.

There are three made-up invoices: `INV-203` and `INV-205` are right, and `INV-204` charges $32.50 too much.

## Try it

You need [Docker](https://docs.docker.com/get-started/get-docker/) and Git. The first part needs no API key and costs nothing.

This was tested only on a Mac with Apple silicon. On Linux, the container may not be allowed to write to the `runs` folder.

### 1. Start

```bash
git clone https://github.com/Eugene2710/replay-first-agent.git
cd replay-first-agent
docker compose up --build --detach
```

The first build takes a few minutes and makes an image of about 2 GB. Wait about 10 seconds for the desktop to start, then open <http://localhost:6080/vnc.html> and press **Connect** to watch GnuCash. Do not move the mouse in there during a run.

### 2. Without an API key, free

Every run that opens GnuCash starts with a fresh copy of the test accounts. Each command prints a summary: look at `outcome`, `stop_reason`, `seconds` and `model_calls`. A run that stops also ends with exit code 1.

Enter a bill with the fixed script:

```bash
docker compose exec desktop python -m replay_agent.enter_bill script INV-203
```

A new copy of the project has no saved steps. Load the ones that come with it, which were saved from checked runs of the model on `INV-203`:

```bash
docker compose exec desktop python -m replay_agent.load_steps
```

Do the whole workflow for another invoice, from the website to the saved bill, with zero model calls:

```bash
docker compose exec desktop python -m replay_agent.workflow INV-205
```

Look at the bill in the saved file:

```bash
docker compose exec desktop python samples/check_bill.py /home/agent/book/test-books.gnucash INV-205
```

Try the invoice that charges too much. The outcome is `disputed`:

```bash
docker compose exec desktop python -m replay_agent.workflow INV-204
```

Rename the website's search button. Without a model, the run stops safely:

```bash
docker compose exec desktop python -m replay_agent.workflow INV-205 --renamed-button
```

### 3. With an API key, paid

You need a key for the [Claude API](https://platform.claude.com/). Copy the settings file, write your key into `.env`, and start the container again so that it gets the key:

```bash
cp .env.example .env
```

```bash
docker compose up --detach
```

| What | Usual cost | No new model call after |
|---|---|---|
| Repair the renamed button | $0.0003 | $0.02 |
| Let the model enter a whole bill | $0.005 | $0.10 |
| Let the model find its way on the website | $0.0004 | $0.01 |
| The whole experiment, 36 minutes | $0.10 | $0.18, the budget in the command |

The first three come from one run or a few runs, at the prices of 28 December 2026.

Repair the renamed button:

```bash
docker compose exec desktop python -m replay_agent.workflow INV-205 --renamed-button --repair
```

The new name is now saved, so the same command without `--repair` works for free. To go back to the original steps, run `load_steps` again.

Let the model enter a whole bill, and then find its way on the website. If the saved bill is right, their steps replace the loaded ones:

```bash
docker compose exec desktop python -m replay_agent.enter_bill agent INV-203
```

```bash
docker compose exec desktop python -m replay_agent.workflow INV-203 --learn
```

Repeat the experiment. This also needs [uv](https://docs.astral.sh/uv/), and nothing else should run meanwhile, because it measures time:

```bash
./scripts/run_experiment.sh 5 0.18 my-runs.jsonl
```

### 4. Stop

```bash
docker compose down
```

The run log and the saved steps stay in `runs/`.

## How it works

This is the combined approach. With no model allowed, a step that would go to the model is a safe stop instead.

```mermaid
flowchart TD
    A["Next saved step"] --> B{"Screen as saved, and action allowed?"}
    B -- Yes --> C["Do the step"]
    C --> D{"Screen as expected afterwards?"}
    D -- Yes --> E{"More steps?"}
    B -- No --> F["Repair: the model does this one step"]
    D -- No --> F
    F --> G{"Does code agree that the step is done?"}
    G -- Yes --> E
    G -- No --> H["Safe stop: a person takes over"]
    E -- Yes --> A
    E -- No --> I{"Is the saved file right?"}
    I -- Yes --> J["Success. Keep the repaired name"]
    I -- No --> K["Reported as failed. Nothing is learned"]
```

| Part | What it does |
|---|---|
| **Engine** | Replays saved steps and decides when a step goes to the model. It contains no GnuCash or website code |
| **Step store** | Keeps checked steps in SQLite, with placeholders such as `{invoice_number}` instead of values |
| **Browser adapter** | Operates the website through Playwright, and lets out only the requests that are needed |
| **Desktop adapter** | Operates GnuCash through AT-SPI, the Linux interface that screen readers use. The table of invoice lines cannot be read that way, so it is filled by keyboard and checked against the status bar |
| **Planner** | Asks the model for the next action. Only Claude Haiku 5.5 is set up |
| **Safety check** | Allows or blocks each action, in code and not in a prompt |
| **Verifier** | Reads the saved GnuCash file and compares it with the invoice. It does not trust the screen or the model |
| **Run log** | Adds one line of JSON per run to `runs/runs.jsonl`, with time, model calls, cost and every action |

Rules behind the design:

1. Use ordinary code wherever the rule is clear, such as comparing two amounts.
2. Save steps only after the saved bill has been checked.
3. When unsure, stop. A person doing the work is better than a wrong entry.

## Run the tests

This needs [uv](https://docs.astral.sh/uv/). No test calls a paid model.

```bash
uv sync
./scripts/check.sh
```

The tests that operate the real GnuCash and a real browser run in the container. They take about 11 minutes, and end with a harmless warning that pytest cannot write its cache:

```bash
docker compose exec desktop pytest -m desktop
```

## When not to use this approach

Use an API, a file import or direct database access if there is one. Operating the screen should be the last resort. GnuCash itself can import bills from a file.

Not included: scanned invoices, real data, payments, and many tasks at once.

## Related work

[OpenAdapt](https://github.com/OpenAdaptAI/OpenAdapt) and [Workflow Use](https://github.com/browser-use/workflow-use) already record and replay workflows. This project does not claim to have invented the idea. It is a small version, built to measure where replay with repair helps and where it does not.

## More

- [docs/DEMO.md](docs/DEMO.md): a two-minute demo to follow
- [docs/RESULTS.md](docs/RESULTS.md): all measurements and their limits
- [docs/SPEC.md](docs/SPEC.md): what was built, and what was observed about GnuCash
- [docs/BY_HAND.md](docs/BY_HAND.md): how to enter one bill by hand
