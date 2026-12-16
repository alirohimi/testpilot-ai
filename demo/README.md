# Synthetic Render demo

This dedicated branch supplies `render.yaml` and `Dockerfile.demo` for a free
Docker web service. The health endpoint is public and returns only `ok`.
Everything else requires a browser access gate. The only application pages
exposed are the synthetic project console and its sign-in page. Registration,
bootstrap, invitations and the existing SaaS pages are disabled in the demo
wrapper. All browser checks use bundled fixtures. They do not access the network.

Render provisions three independent values using `generateValue`. Retrieve the
values privately from the service environment. Use `operator` as the gate name
and `DEMO_GATE_PASSWORD` as its password. Then sign in using
`operator@demo.invalid` and `DEMO_LOGIN_PASSWORD`. `SECRET_KEY` signs sessions.
Never put these values in a URL or source control. The service refuses to start
if any secret is missing or too short. Keep the Render environment private and
rotate all three values if exposed.

Build using `docker build -f Dockerfile.demo -t testpilot-demo .`. Render provides
`PORT` and probes `/health`. The free service uses temporary SQLite and result
storage under `/tmp`. Restarts or redeploys can remove projects and evidence.
The service sleeps on inactivity, and the first request can take time to wake.
The deployment has not been validated against an actual Render service. It is
for synthetic demo data only, with no real clients, credentials or Slack.
