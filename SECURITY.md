# Security policy

PM4Py-UCM is research software, maintained on a best-effort basis and
provided without warranty (GPL-3.0-or-later).

## Supported versions

| Version | Supported |
|---|---|
| The latest release on PyPI (0.9.x) | Yes |
| The 0.10 pre-releases on the `next` branch | Yes |
| Anything older, and the deprecated web app versions (V2 to V5) | No |

## Reporting a vulnerability

**Please do not open a public issue for a vulnerability.** Report it
privately through GitHub: on the repository's
[Security tab](https://github.com/ProcessMining-uOttawa/pm4py-ucm/security),
choose **Report a vulnerability**. Only the maintainers see the report.

Say what you found, the version or commit, and how to reproduce it, with
a synthetic log if a log is needed: never attach real data.

## What to expect

- An acknowledgement within about a week.
- An assessment, and a fix or a documented workaround when the report is
  confirmed, in the next release of the supported line.
- Credit in the changelog, unless you prefer otherwise.

## Scope

In scope: the `pm4py-ucm` package, the web app under `web/`, the files
they read (event logs, project bundles, `.jucm`) and the files they write
(exports, reports, the generated Python).

Not in scope: how a third party installs and operates its own instance of
the web app. The app has no sign-in and does not separate users; whoever
runs it for a team is responsible for access, transport security and
retention. The hosted demonstration runs on Streamlit Community Cloud and
is meant for synthetic or public logs; see
[`docs/privacy.md`](docs/privacy.md).
