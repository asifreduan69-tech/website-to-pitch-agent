# Website-to-Pitch Agent (Agentic Stack)

Enter any public business website URL and niche (e.g., `dental clinic`, `coaching centre`). The agent crawls up to 15 public pages (respecting `robots.txt`), audits conversion/mobile/SEO/speed gaps, builds a mobile-friendly grounded demo chatbot labeled **"Unofficial demo by Agentic Stack"** (`noindex`), drafts an email + `<80`-word LinkedIn message, displays everything on a human-in-the-loop Approval Dashboard (**Approve / Edit / Reject** — never auto-sends), and tracks pitches in Google Sheets.

## Pipeline
1. **Intake (`pitch_agent/intake.py`):** Normalizes URL, blocks local/private IPs (SSRF safety), and returns clear errors for broken/unreachable sites.
2. **Research (`crawler.py`, `extractor.py`):** Respects `robots.txt`, crawls up to 15 same-origin public pages, and extracts services, verbatim prices, FAQs, hours, contact details, and booking links (treating all page text strictly as untrusted data).
3. **Audit (`auditor.py`):** Checks online booking, live chat, contact visibility, FAQs, mobile viewport, SEO title/meta/H1/image alt text, and server response speed.
4. **Prioritise (`prioritizer.py`):** Picks the top 3 verified failed checks with evidence page links and niche-specific business benefits.
5. **Demo Chatbot (`demo_chat.py`, `/demo/<slug>`):** Mobile-friendly web chatbot answering ONLY from crawled content, clearly stating when information isn't on the site, labeled **"Unofficial demo by Agentic Stack"** with `<meta name="robots" content="noindex, nofollow, noarchive">` and `X-Robots-Tag: noindex, nofollow`.
6. **Outreach (`outreach.py`):** Drafts an email and a LinkedIn message strictly **under 80 words** with 1 verified gap, the demo link, and 1 question.
7. **Approval Dashboard (`web.py`, `/`):** Clean FastAPI UI with **Approve**, **Edit**, **Reject**, and **Reply status** controls. Never sends messages automatically.
8. **Tracking (`store.py`, `tracker.py`):** Local SQLite + formula-safe Google Sheets (`gspread` service account, with in-memory fallback if unconfigured).

## Setup & Running
1. Copy `.env.example` to `.env` and add `GEMINI_API_KEY` (and optionally `GOOGLE_SERVICE_ACCOUNT_JSON` + `GOOGLE_SHEET_ID`).
2. Install dependencies:
   ```powershell
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
3. Run tests:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
4. Launch the Approval Dashboard + Demo Chatbot server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe pitch_agent.web:app --host 127.0.0.1 --port 8000
   ```
   Open `http://127.0.0.1:8000/` in your browser.
