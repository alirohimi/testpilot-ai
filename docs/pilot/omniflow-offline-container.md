# Offline OmniFlow rehearsal

**Not yet verified end to end.** The image definition packages TestPilot, Chromium, and a local static build of OmniFlow at commit `f39bd174c80c27d46e6905a50ed442d11470cec7`. The entry point checks the container's network namespace outside Chromium before starting local services, uses dummy accounts and data, and requires an operator to type `APPROVE` for each restricted report before publication. The external staging capability remains disabled.

The lightweight scaffold was run under this Docker runtime with no network, no capabilities and no-new-privileges. Its network namespace exposed only `lo` and no IPv4 route; loopback worked. A separate host canary was reachable from the host but unreachable from that container. The independent Python checker also returned true in that scaffold. **These observations do not prove the final image works or that it shares the same runtime boundary.**

The full image has not been built here: the filesystem had approximately 320 MB free, while the local Chromium installation alone occupies approximately 495 MB and the rootless Docker `vfs` driver duplicates layers. More disk capacity is needed, as well as access to the base image and package repositories during the build. Never mount host data or add capabilities to work around this.

The ignored build input `build/omniflow-synthetic-dist` must be prepared from the exact pinned clean local checkout, with all Vite `.env` files absent (the `.env.example` template is not loaded) and a scrubbed environment. This checkout's Vite build used generated local files only. The image build context is allowlisted; it excludes credentials, database files, and Git history. The source and build artifact must be rechecked on the destination host before use.

Once the pinned checkout and its local Vite dependencies are available on an authorized host, run from the TestPilot worktree (replace the path with that disposable checkout):

```sh
python scripts/prepare_omniflow_dist.py /path/to/omniflow-checkout
docker compose -f compose.omniflow-rehearsal.yml build
docker compose -f compose.omniflow-rehearsal.yml run --rm --pull never --no-deps rehearsal
```

The run must have an interactive terminal: inspect each fixed-schema synthetic preview and type `APPROVE` to record review and publish to the local synthetic client. The process returns nonzero if isolation, either local service, a journey, an expected result, or operator review fails. It uses no client data or real secrets and destroys its temporary state on exit. Verify the actual image's network namespace and a controlled host canary independently before trusting any result; no public destinations should be contacted. A real staging worker still needs independent target, secret, evidence, network, and authorization controls.
