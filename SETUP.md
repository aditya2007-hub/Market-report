# Free Indian Market Report - Setup (about 15 minutes)

## 1. Get the free keys
- **Gmail app password:** Google Account > Security > turn on 2-Step Verification > App passwords > create one (16 characters).
- **Gemini key (optional, free):** go to aistudio.google.com > Get API key. If you skip this, the email contains data + headlines only.

## 2. Test on your computer (optional)
    pip install -r requirements.txt
    DRY_RUN=1 python report.py        # creates preview.html, open it in a browser
    # Windows PowerShell:  $env:DRY_RUN=1; python report.py

## 3. Put it on GitHub (free)
1. Create a new GitHub repo (public repos have unlimited free Actions minutes; secrets stay hidden either way).
2. Upload everything in this folder, keeping the `.github/workflows/report.yml` path.
3. Repo > Settings > Secrets and variables > Actions > New repository secret. Add:
   - `GMAIL_USER` (your Gmail address)
   - `GMAIL_APP_PASSWORD` (the 16-character password)
   - `TO_EMAIL` (where the report should arrive)
   - `GEMINI_API_KEY` (optional)
4. Go to the Actions tab > "Market report" > Run workflow to test it once.

## 4. Schedule
Runs automatically Mon-Fri 6:30 PM IST (daily) and Saturday 9:00 AM IST (weekly). Edit the cron lines in report.yml to change this (times are in UTC).

## Troubleshooting
- No email: check the Actions log; usually a wrong app password or missing secret.
- A price row missing: yfinance symbol hiccup; it is skipped automatically.
- A news section empty: that RSS URL changed; replace it in FEEDS.
- Gemini error: the model name may be retired; set a `GEMINI_MODEL` secret/env to a current free model from AI Studio.
- GitHub pauses scheduled runs after 60 days of repo inactivity; re-enable in the Actions tab.
