# Cloud Run persistence check — 2026-12-05 03:33–03:45 UTC

1. `POST /demo/scenario` (S01-bad-deploy-payments) on revision `opswarden-agent-00007-dsx`
   → incident `INC-20261205-033306-4e0f`, 3 tool calls, status `awaiting_approval`,
   approval `apr-3c03036d5d`, proposal `rollback_deploy({'service': 'payments', 'version': '2.4.0'})`.
2. `gcloud run services update opswarden-agent --region us-west1 --update-env-vars REDEPLOY=<ts>`
   → new revision `opswarden-agent-00008-jmn` serving 100 % of traffic (the old instance is gone).
3. On the new revision: `GET /api/incidents/INC-20261205-033306-4e0f` → `awaiting_approval`, approval `pending`,
   same proposal; `GET /approvals/apr-3c03036d5d` renders the action, action hash and Approve/Reject form.
   The paused LangGraph thread and the approval record were read from Firestore.

The approve step (POST with the approver token) is done in the demo recording (docs/DEMO_SCRIPT.md segment 7);
it resumes the thread with `Command(resume=...)` on whichever revision receives the request. The same
pause → new process → approve → resume path is covered locally by `docker compose restart agent` and by
`tests/test_agent_offline.py` (new `IncidentRunner` object between pause and resume).
