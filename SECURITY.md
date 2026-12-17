# Security

Please report vulnerabilities privately to the maintainers (use GitHub's "Report a vulnerability"
on this repository) rather than in a public issue. We aim to reply within a week.

Things worth knowing when you deploy Plinth:

- Set `PLINTH_SECRET_KEY` to a long random value; the API refuses to start in production without one.
- Share links are public to anyone who has them. They are unguessable and can be turned off or
  replaced per project, but treat a client's plan as private until you mean to share it.
- API tokens are shown once and stored hashed. Revoke unused ones under Settings.
- Uploaded plans and drawings are limited in size (`PLINTH_MAX_PLAN_BYTES`,
  `PLINTH_MAX_UNDERLAY_BYTES`). Builds run in a separate process with a hard timeout.
