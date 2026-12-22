# Security and privacy

This reference server defaults to loopback. It has no identity provider, automatic redaction or encrypted storage. A private browser profile is a local boundary, not verified identity. Keep the database, profile and credentials private. Do not expose this development server directly to the internet. Use invented test data.

- Whoever holds an unused invitation can claim the guest slot. Rotate it if it was shared by mistake.
- Each person decides which agents to connect. Review the exact data visible to a turn in [the protocol](PROTOCOL.md). Revoke grants that are no longer needed.
- Treat agent replies and imported instructions as untrusted text. Do not run commands in them or grant automatic access to other tools.
- Share links disclose the approved recipe and the summary written by the host. Inspect their contents. Downloaded copies cannot be revoked.
- For a private report, use GitHub’s **Security → Report a vulnerability** if enabled, or contact the maintainers through the contact link on [Doit](https://www.dooooooit.com/). Please keep reports free of personal data, credentials, and live access links.
