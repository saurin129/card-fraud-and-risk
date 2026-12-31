# Card fraud and risk demo

A practice project for fraud and risk assessment. It compares a pending card charge, and any tip, with the cardholder's past activity. Fixed rules give the scores. AI agents then investigate the history, may adjust the score by up to 10 points, and explain it.

**Demonstration only.** All people, charges and scores are made up. Never enter a real card number.

**Status:** stage 4 of 6. The whole app works on your own computer: sign-in, charge checks, CSV files, the analyst's review pages and the agents. By default a scripted stand-in plays the agents, without AI and for free. AWS hosting is not built yet. [How well the rules do](docs/calibration.md) on made-up fraud is measured. The full plan is in [CLAUDE.md](CLAUDE.md), and the diagrams are in [docs/architecture.html](docs/architecture.html).

## Run it

You need Docker Desktop, running.

```sh
make up      # start everything with mock data, then open http://localhost:5173
make test    # run all checks
make down    # stop, keep the database
make reset   # stop and delete the local database
make calibrate  # show how much made-up fraud the rules catch
make agent-check  # try the agents on a few made-up charges
```

On your computer, every mock person (`maya.r`, `devon.k`, `priya.s`, `luis.m`, `hana.o` and `analyst.demo`) has the password `local-demo-password`. Codes that would be emailed appear in `make logs`.

If you ran an earlier version, run `make reset` first. The mock charges are dated the day before `make up` creates them, so do the same to refresh them.

### Things to try

| Sign in as | Do this | What you should see |
|---|---|---|
| `priya.s` | Check a $45 restaurant charge with a 200% tip | A warning before you pay, with your usual tip |
| `maya.r` | Open "Bayside Electronics" under My transactions | High fraud score, with the reasons |
| `maya.r` | Check a $2,400 electronics charge in Mexico City, number typed in | A first result, then the detailed review. The charge is flagged |
| `analyst.demo` | Open a flag, write a note and decide | What the agent looked up. The cardholder sees the decision, not the note |
| A new account | Download the sample CSV file and upload it | A preview first, then your history |

The API is described at http://localhost:5173/api/docs.

### Use the real AI agents

This uses Claude Opus 5.6 through Amazon Bedrock in your AWS account. Each reviewed charge costs an estimated $0.14. The app stops at 200 reviews a day.

1. In the AWS console, choose the region **US East (N. Virginia)**, open Amazon Bedrock and find Claude Opus 5.6 in the model catalog. If AWS asks for use case details, fill in the form. It is needed once.
2. Open CloudShell in the same region and run the command below. AWS then keeps prompts and answers for up to 30 days and may review them, which this model requires. All data here is made up.

   ```sh
   aws bedrock put-account-data-retention --mode aws_review --region us-east-1
   ```

3. In Amazon Bedrock, open **API keys** and generate a **short-term** key. It lasts up to 12 hours.
4. Run `cp -n .env.example .env`, then set these two lines in `.env`. Git ignores that file. Never share or commit the key.

   ```sh
   AGENTS=bedrock
   AWS_BEARER_TOKEN_BEDROCK=your-key
   ```

5. Run `make agent-check`. It reviews seven made-up charges, shows what the agents say and prints the real cost. Then run `make up` to use them in the app.

"service error 403" means the key is missing or has expired. For other errors, the reason is in the output of `make agent-check` or `make logs`. To go back to the free stand-in, set `AGENTS=stand-in` and run `make up`.

### Browser test

This needs `AGENTS=stand-in`, the default.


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
