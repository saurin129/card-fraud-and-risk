# Card fraud and risk demo

A practice project for fraud and risk assessment. It will compare a pending card charge, and any tip, with the cardholder's past activity, using fixed rules for the scores and AI agents to investigate and explain them.

**Demonstration only.** All people, charges and scores are made up. Never enter a real card number.

**Status:** stage 0 of 6. The local setup runs, but there is no sign-in or scoring yet. The full plan is in [CLAUDE.md](CLAUDE.md), and the diagrams are in [docs/architecture.html](docs/architecture.html).

## Run it

You need Docker Desktop, running.

```sh
make up      # start everything, then open http://localhost:5173
make test    # run all checks
make down    # stop, keep the database
make reset   # stop and delete the local database
```

If port 5173 is taken, run `WEB_PORT=5180 make up`.
