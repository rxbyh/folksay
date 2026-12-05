# Security

folksay runs on your own computer. The local page listens on `127.0.0.1` only, API keys are read from the environment and never written to disk, and ideas and answers are cached in a folder that folksay creates readable only by your user (on macOS and Linux; on Windows it relies on your user folder's own protection). The workflows that test and publish folksay pin every action to an exact commit and store no password or token.

If you find a security problem, please do not open a public issue. Use "Report a vulnerability" under the Security tab of the repository on GitHub, and describe how to reproduce it.

## What runs automatically

- **CodeQL** reads the Python, the page's JavaScript and the workflows for known kinds of security mistakes, on every change and once a week.
- **Gitleaks** searches every commit for passwords, keys and tokens.
- **Dependency review** blocks a pull request that would add a package or action with a known vulnerability.
- **Dependabot** proposes updates to the pinned actions once a month, grouped in one pull request.

Every workflow starts with read-only permissions and asks for more only in the one job that needs it.
