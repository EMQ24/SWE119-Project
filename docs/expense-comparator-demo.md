# Expense Comparator live demo checklist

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
