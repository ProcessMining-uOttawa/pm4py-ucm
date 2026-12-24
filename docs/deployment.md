# Running your own instance of the web app

**Status:** describes the V7 app (`web/streamlit_app_v7.py`) as of 0.10.

For whoever installs the app for a team, on a server of their own. It says
what the app does, what it does **not** do, and what is therefore yours to
provide. It is not a hardening guide and it certifies nothing: PM4Py-UCM is
research software, provided as is.

For one person on one machine, none of this applies: run
`streamlit run web/streamlit_app_v7.py` and the log never leaves the
machine ([`web/README.md`](../web/README.md)).

## What the app does not provide

| It has no… | So… |
|---|---|
| **sign-in** | anyone who can reach the address can use it. Put it behind your own access control (a reverse proxy with your identity provider, a VPN, a private network). |
| **separation between users or teams** | every visitor is served by the same process. A visitor sees only what their own browser session opened, but nothing in the app enforces a boundary between two groups: run one instance per group that must not share a server. |
| **transport security** | Streamlit serves plain HTTP. Terminate TLS in front of it. |
| **quotas or job limits** | one visitor mining a large log uses the server's memory and CPU for everyone. The only limit is the upload size (below). |
| **audit log** | the app records nothing about who opened or downloaded what. |
| **storage of its own** | there are no accounts, no saved projects on the server, nothing to back up, and nothing to restore. |

## What it keeps, and where

| What | Where | Until |
|---|---|---|
| An uploaded log, and the session's settings | the server process's memory, in that visitor's session | the browser tab is closed or the session times out |
| What was computed from a log (the parsed log, models, statistics, exports being prepared) | the server process's memory, in Streamlit's cache, **keyed by the log's content and the settings** | the expiry you set (below), or the process stops |
| Temporary files while a log is parsed or an export is written | the server's temporary folder | deleted as soon as they are read |
| Recent projects (settings only, never a log), the dashboards of a log, and the tutorial's progress | **the visitor's browser** (`localStorage`) | the visitor clears them (the tutorial's: *Reset my progress…*) |
| Downloads (bundles, exports, the pseudonym mapping) | wherever the visitor saves them | out of the app's hands |

Three consequences:

- **The cache is shared by the process.** It is not a store one can
  browse: a result comes back only to a session that presents the same log
  bytes and settings. But it holds every visitor's data in one memory, for
  as long as the expiry allows.
- **Restarting the process forgets everything** on the server side. That is
  the deletion the app offers.
- **Server logs are yours.** The app prints progress and errors to the
  process's output. It does not print log contents on purpose, but an error
  message can quote a value. Treat the output as you treat the data.

## The settings you have

| Setting | Where | Default | What it does |
|---|---|---|---|
| `PM4PY_UCM_CACHE_TTL_MINUTES` | environment variable | none on a server of your own (**never expires**); 120 on Streamlit Community Cloud | minutes after which a cached result expires. Set it on any shared server. `0` means never. |
| `server.maxUploadSize` | `.streamlit/config.toml` | 1024 (MB) | the largest file a visitor can upload. The 75 MB limit of the public demonstration applies there only; a server of your own gets this value. |
| `server.maxMessageSize` | `.streamlit/config.toml` | 100 (MB) | the largest message between server and browser (a rendered picture). |
| `browser.gatherUsageStats` | `.streamlit/config.toml` | `false` | Streamlit's own usage statistics; off. |

The app recognises Streamlit Community Cloud by its host name and folder
layout (`web/ucm_app/hosting.py`). **It cannot recognise your server**: a
private VM gets the single-user defaults, no expiry and a 1 GB upload,
until you set them. The notice shown where a log is uploaded follows the
expiry: with one set, it says the log is sent to a server and when what is
computed from it expires.

## Yours to decide and to provide

- Who may reach the instance, and how access is removed.
- TLS, and the network it listens on.
- The expiry, the upload limit, and how much memory the server has for
  the largest log you expect (the app has no guard beyond the upload size).
- Whether the process's output is kept, where, and for how long.
- The version you run, and when you update it. From 0.10.0rc5 on, each
  release carries `constraints-<version>.txt`, the exact package versions
  its app was tested with: `pip install -c constraints-<version>.txt -r
  web/requirements.txt` installs that set rather than whatever the ranges
  in `web/requirements.txt` resolve to that day. Graphviz is a system
  package; the file's header names the version of the build.
- Which inductive miner the instance uses. PM4Py's is the default. Set
  `PM4PY_UCM_MINER=fast` in the environment, or in the app's Streamlit
  secrets, for the optional fast one, which returns the same models; the
  rail then says so. It runs only on the PM4Py releases it was checked on
  and otherwise PM4Py's runs, so pin the versions as above to keep it.
- Whether personal data may be processed there at all: that is a decision
  for your institution's privacy and security officers, on your
  deployment, not something this page or the app can settle. Until it is
  made, use synthetic logs, or logs pseudonymised before they are uploaded
  ([`privacy.md`](privacy.md)).

## Related

- [`privacy.md`](privacy.md): pseudonymising a log, the export check, what
  each downloadable file contains, where an uploaded log goes.
- [`../SECURITY.md`](../SECURITY.md): reporting a vulnerability. How a
  third party operates its own instance is outside its scope.
- [`web/README.md`](../web/README.md): running and deploying the app.
