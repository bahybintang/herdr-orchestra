# Contributing

## Before you start

- Python 3.12 or newer. The service uses the standard library only. Keep it that way.
- Node 24, only if you change the dashboard. The built page is committed, so a deploy needs no Node.
- Never test against a real Opsgenie or PagerDuty account. Use the tests and the demo. A second agent on a live account works the same alerts twice.

## Make a change

All paths here start at this folder, `modules/on-call`. The CI file is `.github/workflows/tests.yml` at the top of the repository.

1. Write or change a test in `tests/`. Each file runs in its own process as `python3 -m tests.test_<name>`.
2. Run `make test`. Run one area with `python3 -m tests web vpn`.
3. If you changed `ui/`, run `make ui` and commit `oncall_agent/static` with it. CI fails when they differ.
4. After a merge conflict in `oncall_agent/static`, do not edit those files by hand. Run `make ui`.
5. Look at the page: `make demo MODE=alarm`.
6. Lay the code out with the two commands in [crew/AGENTS.md](../../crew/AGENTS.md#the-layout-of-the-code). CI checks it.
7. Update the docs and [CHANGELOG.md](CHANGELOG.md) in the same change.

`tests/__init__.py` points the agent at an empty folder first, so a test cannot see your real settings.

## Rules for this code

- Investigators only read. A new tool or a wider policy needs a test for what it must refuse.
- Never put a secret in a file, a log line, a command argument or an environment variable.
- Do not weaken the Host check, the `X-Oncall` header, the content security policy or the file modes.
- Find programs with `system.need("name")`, never with a fixed path. If something exists only on a Mac, the agent must go on without it and say so once.
- Every customer in code, tests and docs is invented: acme, globex, initech, umbrella. Addresses come from the documentation ranges, such as `192.0.2.0/24`.

## Commits

One subject per commit, in the imperative, with the reason in the body when it is not obvious.
