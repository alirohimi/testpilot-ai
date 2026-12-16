# Staging safety foundation

Build a separate, fixture-only worker with no browser and no public entry point. It accepts only an injected loopback fixture endpoint and fixed allowed paths, does not follow redirects or parse or execute responses, and returns a fixed status schema without body, headers, URLs or logs. Test with two local HTTP servers, including an unapproved port, a redirect and a page containing a subresource. Real mode must fail closed before any secret lookup or network connection.

This fixture transport is not the real deployment network boundary. Future staging execution requires an independently verified worker sandbox and an out-of-process default-deny egress proxy/firewall covering every socket, DNS, redirects and subresources. Application and browser checks are defense in depth only. Keep UI real-staging disabled until the full deployment boundary, scoped secret provider, evidence policy, authorization and independent review pass.
