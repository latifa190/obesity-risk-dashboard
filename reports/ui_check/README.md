# Browser walkthrough (UI check)

Scripts used for the browser walkthrough and the report screenshots (report Sections 5.4 and 6.2).
They drive a **local** run of the dashboard in headless Chrome with Playwright, using the
developer login (`dev_auth`) and a throw-away SQLite database. They never touch the hosted app.

| Script | What it does |
|---|---|
| `helpers.py` | Login as a developer test user, navigate, wait for Streamlit to settle |
| `seed_demo.py` | Creates `test-user-a`, a **synthetic** 34-year-old woman with invented weigh-ins |
| `screenshots.py` | Full journey at laptop width: questionnaire, Watch file upload, assessment, repeated assessment, what-if, guidance, weight, history, UAE page, sharing, physician review; writes the report figures |
| `mobile_check.py` | Opens every page with full iPhone 13 emulation and reports, per page, whether the menu closed, sideways overflow in pixels and the number of exceptions |

## Run

```bash
pip install playwright pillow && python -m playwright install chromium
python samples/make_weight_demo.py
# .streamlit/secrets.toml for the local run (no real credentials):
#   [database] url = "sqlite:////ABSOLUTE/PATH/reports/ui_check/demo.db"
#   [app] dev_auth = true
#         physician_emails = ["test-physician@example.com"]
streamlit run app.py --server.port 8599 &
python reports/ui_check/seed_demo.py samples/demo_weights_losing.csv
UI_CHECK_WATCH_CSV=/path/to/an/exported_watch_file.csv python reports/ui_check/screenshots.py
python reports/ui_check/mobile_check.py
```

Output goes to `reports/ui_check/out/` (override with `UI_CHECK_OUT`). `UI_CHECK_URL`, `UI_CHECK_DB`
and `CHROME_PATH` are also read.

**Data.** The Watch file used for the report was a team member's own export, used with her consent;
it is not committed. Any file from the Apple Watch page's export format works, for example
`samples/watch_10_days_with_unworn.csv`.

**Result of the final run (14 Nov 2026).** All pages loaded without an exception at both widths.
On the iPhone 13 emulation no page scrolled sideways (0 px overflow on all 8 pages) and the menu closed after each choice.
