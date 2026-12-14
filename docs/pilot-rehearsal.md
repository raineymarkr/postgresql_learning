# Seed bank pilot rehearsal

Use fictional labels and do not enter real collection locations or recipient details. For an already populated example, start the [sample preview](development.md#try-browser-intake-locally). It prints separate steward and member logins for the same fictional records and does not use your existing database. Open a separate browser profile or private window for the member so the two sessions don't replace one another. For the manual walkthrough from empty records, use a [fresh local database](development.md#set-up-a-persistent-local-development-database) and [persistent browser accounts](development.md#connect-the-browser-to-a-persistent-development-database).

## Automated preflight

From the repository root, use the Python environment with the backend dependencies. The browser check is optional and uses a local Chromium browser through Playwright. On Windows with Microsoft Edge installed:

~~~powershell
backend/.venv/Scripts/python.exe -m pip install playwright
backend/.venv/Scripts/python.exe database/tests/run_isolated.py --browser-rehearsal msedge
~~~

The command creates a fresh PostgreSQL test instance and launches a browser at a 320-pixel viewport. The steward filters, scrolls the table with the keyboard, downloads the CSV, and checks print output. A separate member session finds a split batch, its activities, the lot balance, and a later observation; it also checks that private details and exports stay unavailable. The screenshot and print output go in the temporary cluster directory. The configured database is not used, and the normal test runner still works without Playwright.

## Sample handoff

Give the second person only the member login and the sample plant label **Browser test species**. Ask them to find how many seeds are available, which batch has both a planting and a distribution, and which batch still lacks a survival outcome. Let them work without directions and note the first place they get stuck. The expected results in a fresh preview are **7 seeds available**, **one seedling planted and one distributed from the same batch**, and **a second batch with unknown survival**. The record with no batch ID is direct seed activity, not a batch awaiting an outcome.

## Steward walkthrough

Start with one empty rehearsal garden and local steward and member accounts. Have someone other than the person who set up the app lead the walkthrough.

| Try this | Expected result |
| --- | --- |
| Register a fictional species and collect a lot of 24 seeds. Correct a recount by subtracting 4 seeds. | The lot shows 20 seeds. A correction explains the change without replacing the opening balance. |
| Start batches of 5 and 2 seeds. Record 3 seedlings produced and 2 surviving in the first batch; leave the second outcome unknown. | The lot shows 13 seeds. The first batch can record survival to planting; the second stays unknown. |
| Distribute 4 seeds directly, then distribute 1 seedling and plant 1 seedling from the first batch. Record two observations on the planting. | The lot shows 9 seeds. The first batch cannot allocate another seedling. Observations do not change seed stock. |
| Add a garden and sheet notes in **Tracking sheet**. Assign the lot to that garden using **Edit tracking details**, and add a reported ecotype and lot note. | There are three source rows for that lot: two batches and one direct lot row. Garden notes are separate. Nothing is counted twice. |
| On a phone, filter to the garden and try **Yes**, **No**, and **Unknown** survival. Check the CSV and print view with the same filters. | The outputs agree with the browser. The table scrolls without moving the whole page, and notes and destinations remain legible in print. |
| Sign in as a member. Without asking the steward, use **Tracking sheet** to find the fictional species, identify the split batch and its outcomes, and follow the lot link to check available seeds. Try searching for a private note or recipient and opening the export URLs. | The member can trace dates, quantities and activity without private garden labels, locations, recipients, or notes. Searching private values returns no matching records. CSV and print exports are denied. |

## Before real records

- Ask stewards to confirm which garden labels and optional notes they want to keep, and who may steward records or handle exports. Printed and downloaded copies are outside the app's access controls.
- Record the date, devices used, who reviewed the workflow, and any problems. Rerun failed steps after changes. The automated preflight is not a substitute for steward sign-off or a physical print check on the intended device.
- Run the [backup and restore rehearsal](backup-restore.md), then confirm recovery on a separate instance under the intended maintainer and app roles. Agree who handles hosting, access changes, and recovery before opening a pilot.
- In separate browser profiles, send a fictional direct message and open it from the recipient's **Notifications** bell. Disable message alerts in **Account → Notification settings** and confirm a second message lights the chat icon without a new bell alert.
- As a steward, issue a password recovery code for a disposable test account. Reset that account in a signed-out profile and confirm that an older session no longer works. Keep the two demo passwords unchanged for other participants.
