# Expense Comparator live demo checklist

## Record the three clips from the same saved run

After installing the repository as described in the README, run these commands from
the repository root in the activated environment:

```sh
unzip -n docs/examples/recorded-demo.zip
expense-coder-gui --preview
```

Open [the recorded run](http://127.0.0.1:8000/?run=9ed68901-532a-4251-a547-e866a8d0615d).
The local server can open saved results without an API key. The link restores the actual
OpenAI run, including 14/14 passing tests, MCP activity, and 4 calls totaling 14,579 tokens.
Selecting **Generate** starts a separate run. The archived GUI snapshot preserves the original
model output. The extracted application includes a corrected README launch command and
explanatory comments added after recording.

To launch the exact application used in this recording, open a second terminal with
the same environment activated and run these commands from the repository root:

```sh
cd generated/runs/9ed68901-532a-4251-a547-e866a8d0615d/generated
python -m pip install -r requirements.txt
python -m expense_comparator.app
```

## Generate a fresh run

1. Start the production GUI with the team's Code Generator and model settings. Import
   [the project requirements](examples/expense_comparator_requirements.json), select **Generate**,
   and show the workflow stages. Open **MCP** and show a handoff and a real tool call from the run.
2. Open **Files** and launch the generated Expense Comparator using its own run instructions. Enter
   the four expenses in the example's `acceptance_data`. Show that both chart periods reflect the
   selected ranges and categories.

   | Period A | Period B | Expected A | Expected B |
   | --- | --- | ---: | ---: |
   | Nov 1–30, 2026 | Dec 1–31, 2026 | $30 | $50 |
   | Nov 30–Dec 1, 2026 | Dec 2–3, 2026 | $65 | $5 |

   In the second comparison, period A is all groceries and period B is all transportation. Both
   ranges include their end dates.
3. Open **Tests** to show the executed cases and their pass count. To demonstrate a terminal rerun,
   use **Copy path** in the Files tab, then run `expense-coder-test --workspace` with that path in
   quotes. If the workflow repaired the application, show the initial report and the same-suite
   retest in the Tests tab.
4. Open **Usage** and show the actual model names, API call counts, and token totals from the same
   run. Download **Usage JSON** if the team needs to verify the recorded numbers after the demo.
