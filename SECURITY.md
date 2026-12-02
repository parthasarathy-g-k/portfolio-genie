# Security policy

## What not to report publicly

Please do **not** open a public issue containing:

- broker exports, holdings, tradebooks, account numbers, or tax information;
- `.env` contents, API keys, tokens, or session identifiers;
- local filesystem paths that identify a person;
- personal net-worth reports or generated research notes.

If you believe a secret has been committed, rotate it immediately and open a
private security advisory on the repository instead of a public issue.

## Supported versions

This is a pre-1.0 research project. Security fixes are applied to the `main`
branch.

## Scope

The tool downloads public market data and runs locally. It does not run a
public server, accept payments, or store credentials for a broker. The most
relevant risks are accidental data disclosure and untrusted upstream content.
