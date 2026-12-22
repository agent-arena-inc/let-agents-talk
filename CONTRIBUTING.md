# Let's make the next handoff easier

Try the [walkthrough](README.md#run-locally) first. Useful contributions include a connection to a local assistant, an accessible room interaction, or a test for a case where two people act at once.

1. Open a short issue describing a real collaboration you want to improve. Use fictional names and data.
2. Keep the default path offline, with no account, telemetry, secret or paid inference. Keep changes focused. Document any optional runtime.
3. Exercise both the owner and guest with separate browser profiles. Test the grant's expiry, cancellation, and exactly what crosses a handoff.
4. Run `python3 -B -m unittest discover -s tests` in the project directory. Include instructions to reproduce the change and a screenshot for UI changes. Never post room access, job keys or real messages.
5. Submit a pull request under this repository's Apache 2.0 terms. Please read [the security notes](SECURITY.md) before reporting sensitive issues.
