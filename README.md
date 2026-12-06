# ee-job-radar

Resume-aware job alerts for **Electrical, Electronics, and Embedded Systems** roles in India.

It watches company ATS boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workday) plus Indian job boards, filters for your profile, scores each role, and pushes a grouped digest to **Telegram**. It runs entirely on **GitHub Actions**, so there is no server to host.

```
ATS APIs ─┐
Naukri ───┤
Foundit ──┼─> normalize ─> dedupe ─> hard filters ─> keyword score
Shine ────┘                                                │
                                                           v
                                          LLM rerank (top 40 only)
                                                           │
                                                           v
                                             Telegram digest + state
```

## Why this design

Generic job repos are built for software/IT roles. Embedded and electronics hiring in India is different:

- Many good roles are on **company ATS pages**, not Naukri.
- Searches return noise like sales engineers, validation managers, and senior roles.
- A single LLM call per job burns free quota quickly.

This tool is **ATS-first**, uses cheap keyword scoring to cut ~80% of jobs, and only sends the top ~40 per run to a free LLM. If every free LLM is rate-limited, it still sends keyword-ranked alerts.

## Quick start (local)

```powershell
cd C:\Users\HP\Documents\ee-job-radar

py -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
python -m playwright install chromium

Copy-Item .env.example .env
# Edit .env and add your Telegram + AI keys (see below)

python scripts\smoke_test.py
python -m src.main --dry-run --source ats
python -m src.main --dry-run
```

If PowerShell blocks the virtualenv activation, use the executable directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m src.main --dry-run
```

Useful flags:

| Flag | What it does |
|---|---|
| `--dry-run` | Print the digest; do not send or save state |
| `--source ats` | Only run company ATS boards |
| `--source naukri` | Only run Naukri |
| `--no-llm` | Keyword scoring only |
| `--limit 10` | Cap alerts |
| `--max-searches 4` | Override `max_searches` for a quick test |
| `--max-pages 2` | Override `max_pages` |
| `--verbose` | Debug logging |

## 1. Tune your profile

Edit `config/profile.yaml`. This is what makes the scoring "according to your resume."

The important fields:

```yaml
experience_years: 1
max_experience_years: 2
target_titles: [Embedded Software Engineer, Firmware Engineer, ...]
preferred_locations: [Bengaluru, Hyderabad, Pune, Chennai, ...]
skills:
  core: [Embedded C, C, C++, STM32, FreeRTOS, UART, SPI, I2C, CAN, ...]
  nice: [AUTOSAR, Linux, Yocto, PCB, Altium, Verilog, FPGA, ...]
exclude_titles: [Senior, Staff, Principal, Manager, Sales, ...]
scoring:
  alert_threshold: 55
  strong_threshold: 75
  llm_top_n: 40
  first_run_limit: 10
```

Keep this file public-safe: **do not** put your phone number, email, address, or full resume text in it. Skills + titles + experience are enough.

ATS pages keep roles open for weeks, so the default `max_age_days` is 45. Lower it to 7–14 if you only want very fresh roles; raise it if you want a wider net.

## 2. Tune your searches

Edit `config/searches.yaml`. The runner creates keyword/city pairs, rotates them by day, and runs `max_searches` pairs per run. That keeps each run under ~10 minutes and still covers all cities over a few days.

```yaml
max_searches: 18
max_pages: 1
sources:
  ats: true
  shine: true
  naukri: false    # Akamai often blocks cloud runners
  foundit: false   # same
```

These are keyword/city pairs for the job boards only. ATS boards are fetched fully every run, so more pairs mainly means more Shine coverage. Lower `max_searches` if a run is too slow.

## 3. Add company ATS boards

This is the highest-signal part. `config/companies.yaml` already contains verified examples:

- **Lever:** Aeva (Bangalore embedded/LiDAR), Alif Semiconductor, Dozee
- **Greenhouse:** Motive, Astera Labs, Graphcore, Tenstorrent
- **Ashby:** Quadric (Pune SoC), Axelera (India-remote edge AI)
- **Workday:** Micron, Flex, KLA (filtered to the India country facet automatically)

Workday's API is filtered to India with a country facet. That is why entries no
longer need `searches:`; each tenant is fetched once and the normal title/location
filters run locally. Keep `max_pages` small, because Workday rate-limits with 429.

To add a company:

1. Open the company's careers page.
2. Run:

```powershell
python scripts\discover_ats.py https://company.com/careers
```

3. Paste the printed YAML into `config/companies.yaml`.
4. Test just that source:

```powershell
python -m src.main --dry-run --source ats --verbose
```

Target companies worth adding: Texas Instruments, Qualcomm, NXP, STMicroelectronics, Infineon, Renesas, Analog Devices, Microchip, Bosch, Continental, Aptiv, Valeo, KPIT, Tata Elxsi, L&T Technology Services, Medtronic, Philips, GE Healthcare, ABB, Schneider Electric, Honeywell, Ather, Ola Electric, TVS, Dixon, Kaynes, Syrma SGS, Data Patterns, BEL, DRDO, ISRO, BHEL, HAL.

## 4. Telegram setup (free)

1. In Telegram, open **@BotFather** → `/newbot` → copy the token.
2. Send any message to your new bot.
3. Open this URL in a browser:

```
https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates
```

4. Copy `result[0].message.chat.id`.
5. Put both values in `.env`:

```env
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=123456789
```

If you leave Telegram unset, the digest is printed to the console instead.

## 5. Free AI keys (optional)

The tool works without any AI key. AI only reranks the top ~40 jobs per run and explains the match.

Recommended order:

| Provider | Free allowance (check current console) | Role |
|---|---|---|
| **OpenRouter** | 50 requests/day on `:free` models (more with credit) | Primary |
| **Requesty** | 600+ models; Nemotron 3 Ultra is listed at $0 | Fallback |
| **Gemini** | Free tier for a Flash model | Second fallback |

Add whichever keys you have:

```env
OPENROUTER_API_KEY=sk-or-...
REQUESTY_API_KEY=...
GEMINI_API_KEY=...
```

The default OpenRouter model is `nvidia/nemotron-3-ultra-550b-a55b:free`. It accepts JSON mode, but if a given model rejects `response_format` the client detects that on the first call and stops sending it for the rest of the run. Reasoning is capped with `reasoning_effort: low` so the model answers instead of thinking through the whole token budget.

OpenRouter `:free` models are capped at roughly **50 requests/day** (1,000/day if you have bought $10 of credit). The default `llm_top_n: 40` plus three runs a day can exceed that; if you see `rate limited`, the next provider takes over automatically and keyword-only alerts continue to work if all of them fail.

The Requesty fallback uses `nemotron-3-ultra-550b-a55b`, the same model as the OpenRouter default but as a Requesty **managed policy** name (no `nvidia/` prefix). Requesty lists that model at **$0** in and out, so the 5% service fee is also $0. The managed name lets Requesty pick the provider; `nvidia/nemotron-3-ultra-550b-a55b` also works and pins NVIDIA. Its endpoint does not advertise JSON-object mode, so the client skips `response_format` for Requesty and parses the JSON out of the reply. Get current IDs from `https://router.requesty.ai/v1/models/managed`.

## 6. GitHub Actions setup

The repo is intended to be **public** so standard GitHub Actions minutes are free. Never commit `.env` or API keys.

1. Push the repo to GitHub (first push only):
   ```powershell
   cd C:\Users\HP\Documents\ee-job-radar
   & "C:\Program Files\Git\cmd\git.exe" push -u origin main
   ```
   A Git Credential Manager window opens; sign in to GitHub and approve. If you are on a headless shell, create a classic Personal Access Token with `repo` scope and use it as the password when Git asks.
2. Go to **Settings → Secrets and variables → Actions**.
3. Add repository secrets:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - `OPENROUTER_API_KEY` (optional)
   - `REQUESTY_API_KEY` (optional)
   - `GEMINI_API_KEY` (optional)
4. Optional repository **variables** (not secrets):
   - `OPENROUTER_MODEL` (default `nvidia/nemotron-3-ultra-550b-a55b:free`)
   - `REQUESTY_MODEL` (default `nemotron-3-ultra-550b-a55b`)
   - `GEMINI_MODEL` (default `gemini-2.5-flash`)
5. Open the **Actions** tab, select **ee-job-radar**, and click **Run workflow** once to test.
6. The workflow runs at **08:00, 14:00, and 20:00 IST** and commits `state/seen.json` back to `main` so you do not get duplicate alerts.

If the state commit fails, check **Settings → Actions → General → Workflow permissions** and allow read/write access. If you protect `main`, allow the GitHub Actions bot to push, or move state persistence to a separate branch.

## How scoring works

1. **Hard filters** — location, title, experience, blacklist, age. Cheap and strict.
2. **Keyword score** — title 35%, skill overlap 35%, domain 15%, recency 10%, location 5%. The skill denominator is capped at 6 core / 6 nice skills, so short job-board cards are not penalized for omitting skills the full JD would mention.
3. **LLM rerank** — only the top `llm_top_n` jobs. The model returns a score, matched skills, missing skills, and a one-line reason.
4. **Alert** — jobs above `alert_threshold` go to Telegram, grouped into strong matches and worth-a-look.

The LLM result is blended with the keyword score (`llm_weight: 0.7`), so one bad model response cannot promote an irrelevant job.

## Cost

| Item | Cost |
|---|---|
| GitHub Actions (public repo) | ₹0 |
| Telegram Bot API | ₹0 |
| OpenRouter / Requesty / Gemini free tiers | ₹0 |
| State storage (JSON in repo) | ₹0 |
| Server / database / domain | ₹0 |
| **Total** | **₹0/month** |

## Troubleshooting

**Naukri returns 0 cards / "Access Denied".** Naukri sits behind Akamai and blocks many cloud and home IPs. It is disabled by default in `config/searches.yaml` for that reason. Test it locally first with `HEADLESS=false` and `--source naukri`; if you see a captcha, wait and retry, or paste a logged-in session cookie into `NAUKRI_COOKIE`. ATS boards and Shine are the reliable core.

**Foundit returns 0 cards / "Access Denied".** Same Akamai block. It is also disabled by default. Foundit and Shine are JS-rendered and change their DOM; the parsers are best-effort. Check `--verbose` logs and adjust selectors in `src/sources/foundit.py` / `shine.py`.

**Workday returns 422 or 404.** The tenant/site pair is wrong. Run `scripts/discover_ats.py` on the actual careers URL. The `422` usually means the Workday host exists but the site name or request shape is wrong.

**Workday returns 429.** Workday throttles by IP. The client spaces requests, respects `Retry-After`, and skips a tenant after two failures. If it happens on every run from your machine, rely on the ATS boards that work or run the scan from GitHub Actions, whose IPs are usually less throttled.

**I changed my profile, but nothing new appears.** Jobs that pass the hard filters are marked seen, even if they did not alert; jobs that fail the filters are re-checked every run. Delete `state/seen.json` (or set it back to `{}`) to rescore everything from scratch on the next run.

**Indeed/LinkedIn.** They block GitHub runner IPs. This scaffold intentionally does not use them in Actions. Run `JobSpy` locally if you need them.

**Telegram sends nothing.** The bot must have received at least one message from you. Recheck `TELEGRAM_CHAT_ID` via `getUpdates`. Also check that the workflow has the secrets set.

**LLM provider fails (400, 404, 429, 402).** Manual workflow runs first execute **Probe LLM**, which scores one synthetic job and prints the provider order and result. Check that step first. The probe lists providers as `openrouter(...), requesty(...), gemini(...)`; the first one that answers wins.

- `404 Provider and/or model not supported` (Requesty) or `404 model_not_found` (OpenRouter): the model ID is stale or misspelled. Verify it against `https://router.requesty.ai/v1/models` or `https://openrouter.ai/models`, then fix or remove the `*_MODEL` variable so the default applies.
- `401` / `403 Invalid authorization token`: the key is wrong or was saved as a repository **Variable** instead of a **Secret**. The workflow reads keys from `secrets.*` and model names from `vars.*`.
- `429 rate limited`: OpenRouter's `:free` allowance is exhausted. The next provider takes over; no action needed unless every provider is rate limited.
- `400` on the first request: the client retries without `response_format`/`reasoning_effort`, then with a minimal payload, and disables that provider for the rest of the run instead of retrying every job.

Keyword-only scoring still works when every provider fails, so alerts are never blocked.

**No new alerts on a re-run.** This is normal. The first run marked every job that passed the filters as seen. The next run only evaluates jobs it has not seen, so a quiet second run is expected.

**`git` is not recognized on Windows.** Git may be installed but not on PATH. Either add `C:\Program Files\Git\cmd` to PATH, or use the full path:

```powershell
& "C:\Program Files\Git\cmd\git.exe" status
```

## Project layout

```
config/
  profile.yaml       # your resume-derived profile
  searches.yaml      # keywords, cities, source toggles
  companies.yaml     # ATS boards
src/
  main.py            # pipeline
  filter.py          # hard filters + keyword score
  score.py           # LLM rerank
  llm.py             # OpenRouter -> Requesty -> Gemini fallback
  notify.py          # Telegram digest
  state.py           # seen-job dedupe
  sources/
    ats.py           # Greenhouse/Lever/Ashby/SmartRecruiters/Workday
    naukri.py        # Playwright
    foundit.py       # Playwright, best-effort
    shine.py         # Playwright, best-effort
scripts/
  discover_ats.py    # find a company's ATS + YAML snippet
  smoke_test.py      # offline sanity check
  test_llm.py        # one-shot LLM key probe
.github/workflows/
  scan.yml           # scheduled GitHub Actions run
```

## Next steps checklist

- [ ] Edit `config/profile.yaml` with your real skills and target roles.
- [ ] Decide whether to keep internships/trainee roles (remove `Intern`/`Trainee` from `exclude_titles` if you want them).
- [ ] Create the Telegram bot and set `.env`.
- [ ] Run `python scripts\smoke_test.py`.
- [ ] Run `python -m src.main --dry-run --source ats --verbose`.
- [ ] Add 10–20 target companies to `config/companies.yaml`.
- [ ] Run `python -m src.main --dry-run` and inspect the digest.
- [ ] Add GitHub secrets.
- [ ] Trigger the workflow manually once.
- [ ] After the first run, check that `state/seen.json` was committed and the next run does not repeat alerts.
- [ ] Add `OPENROUTER_API_KEY` and confirm the LLM rerank improves the ordering.

## Disclaimer

This is a personal job-search tool. Scraping job boards may violate their terms of service; use it at low volume, for personal use, and do not auto-apply. Prefer company ATS APIs, which are public JSON that power the companies' own career pages. No warranty; selectors and APIs change.
