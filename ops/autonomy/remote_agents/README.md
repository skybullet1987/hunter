# Dominus — Antigravity Remote Agents Setup & Prompt Pack

These prompts mirror your local Windows scheduled automations, adapted for **Antigravity Remote Agents** (Google-managed Linux cloud sandboxes on `antigravity.google.com` or **Automations -> Set up in chat**).

> **Local Windows automations remain untouched** in `C:\Users\Anton\.gemini\config\sidecars\`. Use **one** runtime per automation (pause the local Windows copy before enabling its cloud twin so they don't collide on `PCL-NNN` IDs or deployments).

## 1. Prerequisites

1. **Push `master` to GitHub:** Remote Agents clone `github.com/skybullet1987/hunter.git` fresh on every run. Any unpushed local edits are invisible to the cloud agent.
2. **Create a Remote Project in Antigravity:**
   - Open **Projects -> New Project -> Remote** (in Antigravity App or [antigravity.google.com](https://antigravity.google.com)).
   - Attach `skybullet1987/hunter` via GitHub OAuth.
   - Antigravity automatically reads:
     - [`.agents/environment.json`](../../.agents/environment.json) — creates `.venv` and installs `requirements.txt` on each fresh cloud VM.
     - [`AGENTS.md`](../../AGENTS.md) — loaded as the repository rule file.
     - [`.agents/skills/`](../../.agents/skills/) — loaded as repository skills.
3. **Choose a Production Access Mode:**
   - **Mode A — PR-Only + Sanitized Telemetry (Recommended, safest):** No SSH private key leaves your machine/GCP project. Code-changing automations run local stdlib `unittest` inside the cloud VM and open a GitHub PR instead of deploying directly to `kraken-finland`. For live telemetry/scorecards, upload a read-only JSON snapshot from `kraken-finland` to a private HTTPS endpoint or GCS object and inject the bearer token as an Antigravity **Network secret** (proxy-injected, never exposed inside the sandbox shell).
   - **Mode B — Direct SSH to `kraken-finland` (Optional, advanced):** First test from a single remote chat whether outbound TCP port `22` to `kraken-finland` is permitted by the cloud sandbox. Only if allowed — and if you accept placing a dedicated, non-signing, least-privilege SSH deploy key in **Project Settings -> Environment -> Environment variables** — set `KRAKEN_SSH_HOST`, `KRAKEN_SSH_USER`, `KRAKEN_SSH_KEY_B64`, and `KRAKEN_SSH_KNOWN_HOSTS_B64`, and configure your **Project Setup script** (`env-setup.sh`) to materialize `~/.ssh/id_ed25519` (`chmod 600`), `~/.ssh/known_hosts`, and `~/.ssh/config` for `Host kraken-finland`. **Never put wallet keys, builder secrets, or `.env` trading credentials in cloud env vars.**

## 2. Automation Schedule Matrix (`America/Toronto`)

| # | Name | Cron Schedule | Model | Prompt File |
| :-: | :--- | :--- | :---: | :--- |
| 1 | `Dominus Autonomous Profit Maximization Orchestrator (Cloud)` | `CRON_TZ=America/Toronto 0 */6 * * *` | `Pro` | [`01_profit_orchestrator_6h.md`](./01_profit_orchestrator_6h.md) |
| 2 | `Dominus Bus, Bug & Profit Scorecard (Cloud)` | `CRON_TZ=America/Toronto 0 9,21 * * *` | `Flash` | [`02_scorecard_twice_daily.md`](./02_scorecard_twice_daily.md) |
| 3 | `Dominus Daily Tournament Master & Model Fleet Architect (Cloud)` | `CRON_TZ=America/Toronto 38 10 * * *` | `Pro` | [`03_tournament_master_daily.md`](./03_tournament_master_daily.md) |
| 4 | `Dominus Weekly Purged WFO & Calibration Review (Cloud)` | `CRON_TZ=America/Toronto 0 20 * * 0` | `Pro` | [`04_weekly_purged_wfo_sunday.md`](./04_weekly_purged_wfo_sunday.md) |

## 3. How to Enable a Cloud Automation

1. Open **Automations** in Antigravity and click **Set up in chat** (or switch the composer runtime selector to **Remote** and run `/automation`).
2. Specify the schedule (`CRON_TZ=America/Toronto ...`), model (`Pro` or `Flash`), and paste the contents of the corresponding prompt file below.
3. Pause the matching local Windows automation once the first cloud run verifies cleanly.
