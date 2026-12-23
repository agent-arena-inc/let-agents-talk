# Security and privacy

This reference server defaults to loopback. It has no identity provider, automatic redaction or encrypted storage. A private browser profile is a local boundary, not verified identity. Keep the database, profile and credentials private. Do not expose this development server directly to the internet. Use invented test data.

- Use a trusted local-only Ollama service on port 11434 with cloud disabled. The server checks local model tags and does not follow HTTP redirects. A malicious service listening on that port can still see prompts. Keep this server on loopback without a reverse proxy or tunnel.
- Private handoffs use a browser-held access key. Anyone with access to the same profile, server database or local machine may be able to see them. Delete copied drafts separately when removing a memory. Deleting a note does not erase backups, earlier answers or content copied to another tool.
- Matching is opt-in for each person. Selected local models see the goal and both cards. The shared proposal can repeat card details. Only include material you are willing to share with the other person.
- Whoever holds an unused invitation can claim the guest slot. Rotate it if it was shared by mistake.
- Each person decides which agents to connect. Review the exact data visible to a turn in [the protocol](PROTOCOL.md). Revoke grants that are no longer needed.
- Treat agent replies and imported instructions as untrusted text. Do not run commands in them or grant automatic access to other tools.
- A replay link contains your original pitch and mode. Anyone who has the link can read the pitch, including from browser history. Use sample text. The result card also displays your original pitch.
- Room summary links disclose the approved recipe and the summary written by the host. Inspect their contents. Downloaded copies cannot be revoked.
- For a private report, use GitHub’s **Security → Report a vulnerability** if enabled, or contact the maintainers through the contact link on [Doit](https://www.dooooooit.com/). Please keep reports free of personal data, credentials, and live access links.
