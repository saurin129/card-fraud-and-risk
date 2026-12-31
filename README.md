# Card fraud and risk demo

A practice project for fraud and risk assessment. It will compare a pending card charge, and any tip, with the cardholder's past activity, using fixed rules for the scores and AI agents to investigate and explain them.

**Demonstration only.** All people, charges and scores are made up. Never enter a real card number.

**Status:** stage 2 of 6. The scoring rules, database, mock data and API work, but there are no sign-in or charge pages yet. The web page only shows whether the app is ready. [How well the rules do](docs/calibration.md) on made-up fraud is measured. The full plan is in [CLAUDE.md](CLAUDE.md), and the diagrams are in [docs/architecture.html](docs/architecture.html).

## Run it

You need Docker Desktop, running.

```sh
make up      # start everything with mock data, then open http://localhost:5173
make test    # run all checks
make down    # stop, keep the database
make reset   # stop and delete the local database
make calibrate  # show how much made-up fraud the rules catch
```

Until the pages exist, you can read about the API at http://localhost:5173/api/docs.

On your computer, every mock person (`maya.r`, `devon.k`, `priya.s`, `luis.m`, `hana.o` and `analyst.demo`) has the password `local-demo-password`. Codes that would be emailed appear in `make logs`.

If you ran an earlier version, run `make reset` first.

### If it does not start

"Docker Compose was not found" or "unknown flag: --volumes" means the `docker` command cannot see its Compose plugin. Check with `docker compose version`. Docker Desktop includes the plugin, so install or open Docker Desktop first. If it is still missing, link it:

```sh
mkdir -p ~/.docker/cli-plugins
ln -sf /Applications/Docker.app/Contents/Resources/cli-plugins/docker-compose ~/.docker/cli-plugins/docker-compose
```

If port 5173 is taken, run `WEB_PORT=5180 make up`.

## Credits

City locations come from [GeoNames](https://www.geonames.org), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
