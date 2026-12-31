# Card fraud and risk demo

A practice project for fraud and risk assessment. It compares a pending card charge, and any tip, with the cardholder's past activity. Fixed rules give the scores. AI agents that investigate and explain them come next.

**Demonstration only.** All people, charges and scores are made up. Never enter a real card number.

**Status:** stage 3 of 6. The whole app works on your own computer: sign-in, charge checks, CSV files and the analyst's review pages. The AI agents and AWS hosting are not built yet. [How well the rules do](docs/calibration.md) on made-up fraud is measured. The full plan is in [CLAUDE.md](CLAUDE.md), and the diagrams are in [docs/architecture.html](docs/architecture.html).

## Run it

You need Docker Desktop, running.

```sh
make up      # start everything with mock data, then open http://localhost:5173
make test    # run all checks
make down    # stop, keep the database
make reset   # stop and delete the local database
make calibrate  # show how much made-up fraud the rules catch
```

On your computer, every mock person (`maya.r`, `devon.k`, `priya.s`, `luis.m`, `hana.o` and `analyst.demo`) has the password `local-demo-password`. Codes that would be emailed appear in `make logs`.

If you ran an earlier version, run `make reset` first. The mock charges are dated the day before `make up` creates them, so do the same to refresh them.

### Things to try

| Sign in as | Do this | What you should see |
|---|---|---|
| `priya.s` | Check a $45 restaurant charge with a 200% tip | A warning before you pay, with your usual tip |
| `maya.r` | Open "Bayside Electronics" under My transactions | High fraud score, with the reasons |
| `analyst.demo` | Open a flag, write a note and decide | The cardholder sees the decision, not the note |
| A new account | Download the sample CSV file and upload it | A preview first, then your history |

The API is described at http://localhost:5173/api/docs.

### Browser test

With the app running, this signs up, uploads a file, checks a charge and reviews a flag, on desktop and phone sizes. It needs Node.js.

```sh
cd frontend
npm ci
npx playwright install chromium
npm run e2e
```

### If it does not start

"Docker Compose was not found" or "unknown flag: --volumes" means the `docker` command cannot see its Compose plugin. Check with `docker compose version`. Docker Desktop includes the plugin, so install or open Docker Desktop first. If it is still missing, link it:

```sh
mkdir -p ~/.docker/cli-plugins
ln -sf /Applications/Docker.app/Contents/Resources/cli-plugins/docker-compose ~/.docker/cli-plugins/docker-compose
```

If port 5173 is taken, run `WEB_PORT=5180 make up`.

## Credits

City locations come from [GeoNames](https://www.geonames.org), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
