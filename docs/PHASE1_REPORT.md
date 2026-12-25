# AEGIS Phase 1 completion report

Date: 25 December 2026. Branch `claude/inspiring-bell-fq1dtu`, commit `7d435e5`. **Not live yet:** the live site runs `adb2a26`, the version before Phase 1. A database backup is needed before the update.

**Scope.** Phase 1 was multi-tenancy, organizations, authentication and role-based access. The eight areas in the review checklist mostly describe the investigation product, which existed before Phase 1 and is extended in Phases 2 to 4. They are classified below as they are today.

## 1. The eight areas

| No. | Area | Status | What is true today | What is missing |
|---|---|---|---|---|
| 1 | Automated investigation | **Not working** | An Alertmanager webhook turns alerts into an incident. A person must then press "Run Investigation". | Starting by itself, and fetching telemetry when an alert arrives |
| 2 | Root-cause analysis | **Partial** | Gemini ranks up to 3 causes; seven fixed checks test the answers. | Accuracy: on 10 real injected faults the true cause was first in 1 and in the top 3 in 3. Target: 75% in the top 3. |
| 3 | Telemetry analysis | **Partial** | Logs, metrics, traces and changes are compared per service, with a map of failed calls between services. | No linking of a log line to its trace by trace ID. Telemetry is pasted or collected by a script; there is no live connection. |
| 4 | Evidence validation | **Verified** | Code checks that each cited item exists and belongs to the named service. Real run: 94 of 94 citations valid. | It proves that the evidence is real, not that the diagnosis is right. |
| 5 | AI reports | **Not working** | Results are stored in the database and shown right after a run. The audit trail downloads as CSV or JSON. | A report document, and a page to open earlier investigations |
| 6 | Human approval | **Partial** | The server enforces the order: diagnosis confirmed or corrected, then approve or block, then recovery check. Roles limit who may do it. | Execution states: AEGIS never executes anything. Approval is recorded as a dry run and an engineer applies the fix. |
| 7 | Reliability | **Partial** | Model failures fall back to labelled rules; retries, missing data and limits are tested; accuracy was measured. | Accuracy is far below target and was measured before the service map and the seven checks. Not re-measured. |
| 8 | End-to-end workflow | **Partial** | Investigate, confirm, approve, check recovery and audit run in one automated test, on a sample incident. | The automatic start (1), the report (5) and live recovery data. "After" telemetry is pasted by a person. |

Total: 1 verified, 5 partial, 2 not working.

## 2. Phase 1 itself

| Feature | Status | Evidence |
|---|---|---|
| Separate companies | Verified | 18 tests in `backend/tests/test_tenancy.py`; browser run with two companies |
| Six roles, enforced on the server | Verified | Each role tested on six actions |
| Member management, company switching | Verified | Tests and browser run |
| Invitations: accept, decline, withdraw, expire | Partial | They work through a private link. AEGIS does not send emails. |
| Sign-up, sign-in, sign-out | Partial | They work and are tested. No email verification, password reset or multi-factor sign-in. |
| Login and activity history page | Not working | Events are recorded, but there is no page yet (Phase 4). |

"Verified" means tested on the development machine with a real PostgreSQL database. None of this has run on the live site yet.

## 3. Files (35 changed: 1,496 lines added, 174 removed)

- **New, backend:** `backend/app/tenancy.py`, `backend/app/org_routes.py`, `backend/migrations/007_organizations.sql`, `backend/tests/test_tenancy.py`
- **New, website:** `app/company`, `app/invite`, `app/welcome`, `components/CompanySettings.tsx`, `CreateCompany.tsx`, `InviteAnswer.tsx`, `OrgSwitcher.tsx`, `CardPage.tsx`, `lib/api.ts`
- **Changed, backend:** `auth.py`, `auth_routes.py`, `evaluate.py`, `main.py`, `platform_status.py`, `repo.py`, `webhook.py`, and three test files
- **Changed, website:** dashboard, workbench and login pages, `AuthForm.tsx`, `PlatformDashboard.tsx`, `Workbench.tsx`, `lib/session.ts`, `next.config.ts`
- **Changed, documents:** `README.md`, `docs/DEMO_SCRIPT.md`, `docs/DEPLOYMENT.md`

## 4. Backend and API

- New: `POST /api/orgs`, `POST /api/orgs/switch`, `GET /api/orgs/workspace`, `PATCH /api/orgs/current`, `PATCH` and `DELETE /api/orgs/members/{id}`, `POST /api/orgs/invitations`, `DELETE /api/orgs/invitations/{id}`, `POST /api/invitations/preview`, `/accept` and `/decline`.
- Every existing endpoint that serves incidents, investigations, decisions, recovery, statistics or audit data now checks the company and the role.
- An incident of another company gives the same "unknown incident" answer as one that does not exist.
- Requests that change something check the session, membership and role in the database, not in a cache.

## 5. Database (migration 007)

- New tables: `organizations`, `memberships`, `invitations` (link tokens are stored only as hashes).
- `org_id` added to `incidents`, `investigations`, `decisions` and `audit_log`. It is empty only for built-in samples and for account events such as sign-in.
- Constraints and triggers refuse a record that belongs to one company but points at another company's incident.
- Existing data moves to one "Original workspace". The upgrade was tested on a small test database with old-style data, not on a copy of the live one.

## 6. AI pipeline

No change to the investigation logic in Phase 1. Its input and stored results are now limited to one company, and company incidents can never enter the shared accuracy evaluation. The service map and the seven checks were added just before Phase 1.

## 7. Tests and results

| Check | Result |
|---|---|
| Backend tests, real PostgreSQL | 112 passed (18 new) |
| Six deliberate breaks of the protection | All 6 caught |
| Browser: two companies, invitation, roles, removal, phone layout | 16 of 16 passed |
| Browser: investigation and approval still work | 11 of 11 passed |
| Type check, production build, workbench tests, harness tests, secret scan | Passed |

Not run: the project's CI for this commit (it runs on `main`), any test with real Gemini for Phase 1, a load test, and an outside security review.

## 8. Known limitations

1. Phase 1 is not live.
2. Diagnosis accuracy is low (top 3: 3 of 10), and the newer checks have not been measured on real faults.
3. The alert webhook has one token for the whole server, so its incidents go to the Original workspace.
4. The daily Gemini limit is shared by all companies.
5. After a fix is blocked, a person with the right role can confirm the diagnosis again and approve it. Both steps are recorded.
6. Projects, environments and integrations are planned for Phase 2; automatic investigation and reports for Phase 3; the eight pages and the activity feed for Phase 4.
