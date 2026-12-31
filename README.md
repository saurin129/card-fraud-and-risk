# Card fraud and risk demo

A practice project for fraud and risk assessment. It will compare a pending card charge, and any tip, with the cardholder's past activity, using fixed rules for the scores and AI agents to investigate and explain them.

**Demonstration only.** All people, charges and scores are made up. Never enter a real card number.

**Status:** stage 1 of 6. The scoring rules, database and mock data work, but there is no sign-in or charge form yet. The web page only shows whether the app is ready. [How well the rules do](docs/calibration.md) on made-up fraud is measured. The full plan is in [CLAUDE.md](CLAUDE.md), and the diagrams are in [docs/architecture.html](docs/architecture.html).

## Run it

You need Docker Desktop, running.

```sh
make up      # start everything with mock data, then open http://localhost:5173
make test    # run all checks
make down    # stop, keep the database
make reset   # stop and delete the local database
make calibrate  # show how much made-up fraud the rules catch
```

If port 5173 is taken, run `WEB_PORT=5180 make up`.

## Credits

City locations come from [GeoNames](https://www.geonames.org), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
