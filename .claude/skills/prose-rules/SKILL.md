---
name: prose-rules
description: Use when writing or reviewing prose of the NetLicensing Python client - README, docstrings, commit messages, PR descriptions and GitHub release notes.
---

# Prose rules: NetLicensing Python client

- Clear, plain and short: no marketing, no emoji. Say what the code does and what the reader does next.
- Every claim matches the code and the API spec. Link only pages that answer 200.
- Docstrings say what is raised and when, and what is not checked.
- Release notes go into the GitHub release of the version, not a CHANGELOG file. Sections: "New", "Fixed",
  "Behaviour change". Under "Behaviour change", say what callers must do.
- Commit subjects: imperative, under about 70 characters.
