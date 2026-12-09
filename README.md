# Tee Time Sniper

Set the time window you want ahead of time. The bot waits for the course's tee sheet to release, then books the best slot in that window within about a second.

```mermaid
flowchart LR
  A[config.yaml<br/>day + window + courses] --> B[Plan: release time<br/>per course + date]
  B --> C[Sleep until<br/>T-90s]
  C --> D[Pre-warm<br/>login / load pages]
  D --> E[Poll every 0.75s<br/>from T-2s]
  E -->|sheet opens| F[Rank times in window<br/>earliest / closest]
  F --> G[Book #1]
  G -->|taken| H[Book #2, #3...]
  G -->|booked| I[Push + Mac notification]
  G -->|checkout snag| J[Open page on screen<br/>+ urgent push]
```

## Control panel

```bash
streamlit run app.py
```

![Requests tab](docs/app-requests.png)

| Tab | What it does |
|---|---|
| **Requests** | Set day(s) or a date, time window, players, courses in priority order, earliest/latest/closest-to, and cancellation watching. Save writes `config.yaml`. |
| **Upcoming** | Every release the bot will hit and when, the release rule for each course, one-click release-time discovery, and bookings made |
| **Find times** | What's open right now, plus a one-click **Rehearse** that walks the real checkout and stops before the final click |
| **Accounts** | foreUP login saved to your Mac Keychain, and sign-in windows for Tega Cay and the county courses |
| **Activity** | Live log and the latest checkout screenshots |

The **Start / Stop / Restart** buttons run the bot in the background and keep the Mac awake while it runs. After you save changes, press Restart so the bot picks them up.

## Usernames & passwords

![Accounts tab](docs/app-accounts.png)

- **Springfield / Fort Mill (foreUP):** the bot books through foreUP's API, so it needs your email and password. Enter them on the **Accounts** tab and they go into the **macOS Keychain**, never into `config.yaml` or git. `FOREUP_EMAIL` and `FOREUP_PASSWORD` env vars also work and take priority. Keep a credit card saved in your foreUP account, because the public rate requires one.
- **Tega Cay and the county courses:** the bot never handles these passwords. Click **Open sign-in window**, sign in once in the bot's own browser (tick "remember me"), and close the window. The site's login cookie lives in `~/.teetime-sniper/browser-profile` and gets reused. If a site signs you out, the bot sends an alert and you sign in again.
- `config.yaml` is git-ignored, and nothing secret lives in the repo.

## Courses (researched Dec 2026)

| key | course | system | opens |
|---|---|---|---|
| `springfield` | Springfield GC | foreUP | 6 days ahead at **midnight** |
| `fort_mill` | Fort Mill GC | foreUP | 7 days ahead at **midnight** |
| `tega_cay` | Tega Cay (Pines/Grande View) | Club Prophet | 7 days ahead, time TBD (`discover`) |
| `myers`, `harry_jones`, `sunset_hills`, `sifford` | Meck County munis | TeeItUp/GolfNow | 14 days ahead, time TBD (`discover`) |

The midnight release is set in foreUP's own settings for Springfield and Fort Mill. Release times for Tega Cay and the county courses aren't published. Until you measure them with `discover`, the bot polls every 2 seconds around the top of each hour and every 30 seconds otherwise. It learns the real time the first time it sees a sheet open.

## Setup on your Mac (about 5 minutes)

```bash
git clone https://github.com/c0lin25/GolfBooking.git
cd GolfBooking
bash setup.sh                      # makes .venv, installs everything + the bot's browser
./"Tee Time Sniper.command"        # opens the control panel (or double-click it in Finder)
```

Follow the **Getting started** checklist at the top of the app. Everything below also works from the command line after `source .venv/bin/activate`.

**Accounts** | foreUP login saved to your Mac Keychain, and sign-in windows for Tega Cay and the county courses |
| **Activity** | Live log and the latest checkout screenshots |

The **Start / Stop / Restart** buttons run the bot in the background and keep the Mac awake while it runs. After you save changes, press Restart so the bot picks them up.

## Usernames & passwords

![Accounts tab](docs/app-accounts.png)

- **Springfield / Fort Mill (foreUP):** the bot books through foreUP's API, so it needs your email and password. Enter them on the **Accounts** tab and they go into the **macOS Keychain**, never into `config.yaml` or git. `FOREUP_EMAIL` and `FOREUP_PASSWORD` env vars also work and take priority. Keep a credit card saved in your foreUP account, because the public rate requires one.
- **Tega Cay and the county courses:** the bot never handles these passwords. Click **Open sign-in window**, sign in once in the bot's own browser (tick "remember me"), and close the window. The site's login cookie lives in `~/.teetime-sniper/browser-profile` and gets reused. If a site signs you out, the bot sends an alert and you sign in again.
- `config.yaml` is git-ignored, and nothing secret lives in the repo.

## Courses (researched Dec 2026)

| key | course | system | opens |
|---|---|---|---|
| `springfield` | Springfield GC | foreUP | 6 days ahead at **midnight** |
| `fort_mill` | Fort Mill GC | foreUP | 7 days ahead at **midnight** |
| `tega_cay` | Tega Cay (Pines/Grande View) | Club Prophet | 7 days ahead, time TBD (`discover`) |
| `myers`, `harry_jones`, `sunset_hills`, `sifford` | Meck County munis | TeeItUp/GolfNow | 14 days ahead, time TBD (`discover`) |

The midnight release is set in foreUP's own settings for Springfield and Fort Mill. Release times for Tega Cay and the county courses aren't published. Until you measure them with `discover`, the bot polls every 2 seconds around the top of each hour and every 30 seconds otherwise. It learns the real time the first time it sees a sheet open.

## Setup on your Mac (about 10 minutes)

```bash
cd ~/Downloads/teetime-sniper          # wherever you unzipped it
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium
streamlit run app.py                   # set requests, accounts, start the bot
```
Everything below also works from the command line.

**Accounts**
- **foreUP (Springfield / Fort Mill):** create a golfer account on the Springfield booking page and **save a credit card in it**. Then add your login on the app's Accounts tab, which saves it to Keychain.
- **Tega Cay and the county courses:** sign in once in the bot's browser, from the Accounts tab or here:
  ```bash
  python -m sniper login tega_cay
  python -m sniper login myers         # one login covers all 4 county courses
  python -m sniper status              # confirms all three systems are good
  ```

## Before you trust it with a real release: rehearse

`rehearse` runs the whole booking flow on a date that's already open. It stops one click before the final Book/Confirm button, takes a screenshot and books nothing. Do this once per booking system.

```bash
python -m sniper check springfield myers --date sat -w 07:00-12:00   # see what's open
python -m sniper rehearse tega_cay sat -w 07:00-15:00 -p 2
python -m sniper rehearse myers sat -w 07:00-15:00 -p 2
python -m sniper rehearse springfield sat -w 07:00-15:00 -p 2        # checks your foreUP login
```

Each rehearsal should leave the browser on the final confirm step with 2 golfers and 18 holes selected. If it stops early or picks something wrong, send me the screenshot from `~/.teetime-sniper/screenshots/`.

## Learn the unknown release times (once)

```bash
python -m sniper discover tega_cay      # leave running; it records the exact time the next date opens
python -m sniper discover myers
python -m sniper courses                # now shows the learned times
```

## Use it

One-off:
```bash
python -m sniper snipe springfield 2026-12-19 -w 07:00-09:00 -p 2
python -m sniper snipe myers sun -w 08:00-10:00 -p 2 --prefer 08:30 --watch   # --watch = keep checking for cancellations
```

Standing requests (recommended). Edit `config.yaml`, then:
```bash
python -m sniper plan                         # shows every upcoming release it will hit
caffeinate -dimsu python -m sniper run        # leave running; caffeinate keeps the Mac awake
```

- **First course to book wins.** The other courses in that request stand down for that date. Bookings are stored in `~/.teetime-sniper/state.json`, so a restart never double-books.
- **Phone alerts:** install the free **ntfy** app, subscribe to a random topic name, and put it in `ntfy_topic`.
- **Logs:** `~/.teetime-sniper/sniper.log`.

## Good to know
- **Singles at the county courses:** the booking banner says singles must call the pro shop. Use `players: 2` there.
- **Cancellation policies:** Tega Cay and foreUP charge no-shows that aren't cancelled 24 hours ahead. The bot books, but cancelling is up to you.
- **Bot rules:** some courses' terms ban automated booking and can cancel bot-made reservations. The bot polls politely, using hard polling only near release, but that's your call.
- **Fallback:** if a checkout step changes and the bot can't finish, it opens that exact tee time on screen and sends an urgent push so you can finish in seconds.
- **Changing what counts as best:** `prefer: earliest | latest | "08:15"` sets the ranking, per request or per snipe.
