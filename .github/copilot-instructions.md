# Repository instructions

Read `AGENTS.md` and `AGENT_ENGINEERING_STANDARD.md` before implementation; follow
more specific instructions in the affected directory. Preserve existing tracked
and untracked work, inspect the diff, and present the required plan before edits.
Use the project production-change, safe-testing, documentation-impact, and
quality-gates skills when applicable and available.

AverQel's backend is in `backend/`, its shared web frontend is in `frontend/`,
and its Electron shell is in `applications/desktop/`. NeoSIS is a separate
repository. Preserve tenant isolation, authentication, authorization, encrypted
credentials, and API compatibility. Never include secrets in code or logs.

Run database-backed tests only through `./backend/scripts/test-isolated.sh`;
never point tests at active services. Follow the isolated browser test guidance
in `backend/docs/security/isolated-test-runs.md`. Add focused tests and update
applicable documentation for behavior changes. Do not deploy, publish, push,
release, reset data, or restart active services without explicit authorization.
Report actual commands, results, skips, and limitations; do not claim that
instructions or an unrun CI workflow enforce protection.
