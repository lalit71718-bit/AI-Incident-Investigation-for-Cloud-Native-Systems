# AEGIS Phase 1 technical verification

Date: 25 December 2026. Audited commit: `e893cd1` (same code as `7d435e5`), in a test environment with real PostgreSQL. No code was changed during the audit.

**Verdict:** company isolation held in every test. Phase 1 is safe to deploy only after the steps in section 5.

**New findings from this audit**

1. One older test fails sometimes (section 5).
2. The "second look" could push the AI away from a correct answer (section 4).
3. The version that is live now cannot save alerts or investigations once the database is upgraded (section 5).

## 1. Organization isolation

**Are all APIs protected?** Yes. Every incident, investigation, decision, recovery and audit endpoint depends on `require(...)` in `backend/app/tenancy.py:83`, for example:

```python
async def run_investigation(request, stream=None, ctx: Ctx = Depends(require("investigate"))):
```

Naming another company is refused (`tenancy.py`, function `current`):

```python
hit = next((o for o in orgs if o["id"] == named), None)
if not hit:
    raise AccessError(403, "You do not have access to this company. Reload the page.", "not_a_member")
```

The incident query is limited to the company (`backend/app/repo.py:80`). `NULL` means a built-in sample:

```sql
WHERE i.id=%s AND (i.org_id=%s OR i.org_id IS NULL)
```

**Are there unscoped queries?** Yes, four kinds. None returns a company's records.

| Query | Why it is global |
|---|---|
| `gemini_attempts_today` | One daily AI limit is shared, so one company can use it up for all |
| `eval_runs` | Accuracy results from our own test faults |
| Sample loading at start-up | Built-in incidents only |
| Webhook | Always uses the Original workspace |

Request rate limits are also partly shared between companies.

**Was cross-company access tested with different signed-in users?** Yes, in `backend/tests/test_tenancy.py`:

| Test | Result |
|---|---|
| `test_b_cannot_read_anything_of_a` | Passed |
| `test_b_cannot_change_anything_of_a` | Passed |
| `test_b_cannot_enter_a_by_naming_it` | Passed |
| `test_work_on_a_shared_sample_stays_private` | Passed |
| `test_invitations_of_a_cannot_be_withdrawn_by_b` | Passed |
| `test_every_endpoint_checks_the_company` | Passed |
| `test_every_company_endpoint_refuses_strangers` | Passed |
| `test_database_itself_refuses_a_record_in_the_wrong_company` | Passed |

**Can one company reach another's telemetry or history?** No way was found. Another company's incident gives the same 404 as one that does not exist. A separate reports feature does not exist yet.

## 2. Authentication and user management

| Feature | Status |
|---|---|
| Sign-up, sign-in, sign-out | Working |
| Session expiry after 24 hours, checked on the server | Working; an expired session got 401 |
| Hashed passwords and session tokens | Working |
| Invite, assign a role, remove a member | Working and tested |
| Email verification | Missing |
| Password reset | Missing |
| Multi-factor sign-in, "sign out everywhere" | Missing |
| Automatic invitation emails | Missing; the owner sends the link |

**When a member is removed,** they stay signed in to AEGIS but lose that company at once (403). If they belong to another company, they continue there. Role changes also apply at once.

**One exception:** with several API servers, another server could still show pages to a removed member for up to 60 seconds. Changes are always refused. Today there is one server.

## 3. Alert ingestion and incident creation

| Question | Answer |
|---|---|
| Does the webhook create an incident? | Yes, but it does not start an investigation |
| How is the company identified? | It is not. The Original workspace is fixed in the code (`backend/app/main.py:221`) |
| Is it restricted to the Original workspace? | Yes |
| Can companies connect their own alert sources? | No, planned for Phase 2 |
| Missing or wrong token? | 401, nothing is stored |
| Webhook switched off? | 404 |
| Unknown company named with a valid token? | The name is ignored, and the alert goes to the Original workspace |

## 4. AI investigation pipeline

- **Correct company?** Yes. The incident is loaded with the company check first, and the engine receives only that one incident. It has no database access of its own.
- **Can shared evaluation contain customer data?** No. It loads incidents with `org_id = None`, which returns samples only. Tested by `test_evaluation_never_uses_company_incidents`.
- **Do the service map and the seven checks improve detection?** Not proven. The last measured result (top 3: 3 of 10) is from before they existed.

The checks were also run on the 10 recorded real faults, without Gemini:

| Finding | Result |
|---|---|
| Runs with measured service calls | 0 of 10 (5 inferred, 5 none) |
| True cause labelled "unclear" | 7 of 10 |
| True cause labelled "no sign of trouble" | 3 of 10 (F06, F08, F09) |
| Services flagged as in trouble | 11 to 12 of 14 to 15 in every run |

The trouble detection is too sensitive on real data. In those three cases, if Gemini had named the right service first, the check would have asked it to reconsider. This needs fixing before any benefit is claimed.

## 5. Testing and deployment readiness

**Run on this commit**

| Check | Result |
|---|---|
| Full backend suite, run twice | First run 111 passed, 1 failed; second run 112 passed |
| Company isolation tests | 18 of 18 passed |
| Type check, workbench tests, harness tests, secret scan | Passed |
| Production build and browser checks | Passed on the same code earlier, not repeated in this audit |

**The unstable test** is `test_connections_are_reused`. It expects at most 3 database connections and sometimes sees 4. It also failed in 1 of 10 separate repeats. It is older than Phase 1 and checks speed, not isolation. Its limit is probably too strict; this is not confirmed.

**Missing tests:** real Gemini with Phase 1, load, an outside security test, a copy of the live database, and the automatic GitHub checks, which run only on `main`.

**Was migration 007 tested on a copy of production?** No. Only on a small test database with old-style data.

**Migration risk,** tested with the version that is live now on an upgraded database:

| Action in the old version | Result |
|---|---|
| List incidents, sign up | Works |
| Submit an alert, run an investigation | Fails (500) |

This means a few minutes of errors during the update. Going back to the old version also needs the database backup.

**Before deployment**

1. Create a Neon backup branch.
2. Run migration 007 on a second Neon copy and check the record counts.
3. Confirm that the new owner of the Original workspace (the oldest account) is the right person.
4. Deploy at a quiet time, not just before a demo.
5. Check sign-in, one investigation and two separate companies on the live site.

## 6. Acceptance table

| Feature | Implementation status | Test evidence | Remaining work |
|---|---|---|---|
| Company isolation | Verified | 18 tests; 6 deliberate breaks caught | Outside security test |
| Six roles | Verified | Every role tested on six actions | None for Phase 1 |
| Members and company switching | Verified | Backend and browser tests | "Sign out everywhere" |
| Invitations | Partial | Backend and browser tests | Automatic emails |
| Authentication | Partial | Sign-in and expiry tests | Email verification, password reset, multi-factor sign-in |
| Alert webhook | Partial | Token and storage checks | Token per company, automatic investigation |
| Investigation inside one company | Verified | Isolation tests | Test with real Gemini |
| Benefit of the map and seven checks | Not proven | Offline check in section 4 | Fix sensitivity, measure again |
| Migration 007 | Partial | Small old-style database | Test on a live copy |
| Company activity history | Not working | Events are stored | A page to read them (Phase 4) |

## Final recommendation

**Accept Phase 1 with conditions.**

- **Required first:** the backup, the migration test on a live copy, and the owner check. No isolation bug needs fixing.
- **Fix soon:** the unstable test and the "second look" problem. The second look is already on the live site, so it is not a reason to hold Phase 1 back.
- **Carry into Phase 2:** webhook tokens per company, AI limits per company, automatic emails, email verification and password reset.
- **Until then:** do not store real customer data.
