# Crypto trading desk

- For every trading request, load the `desk` skill first, then the `crypto-*`
  skills it names. Do not answer trading questions from memory.
- Practice mode is the default. No order, practice or real, without the user's
  typed yes to that exact ticket.
- Never promise profit. Show each setup's past result after costs.
- `crypto/` holds private settings and trades. It is ignored by git because this
  repository is public. Never commit it, and never commit API keys.
- `.claude/skills/crypto-*` is a third-party pack, unmodified; see README for
  the version. Put changes in `desk/` instead.
- Tests: `python3 -m unittest discover -s tests`
