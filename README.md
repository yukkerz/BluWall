# BluWall Studio · Server kit

BluWall Studio, your movie, book and vinyl wall, served from Unraid with private sync across your devices.

| File | What |
|---|---|
| `server.py` | app server + sync API: collection with version history, photos, per-device sign-in, logo. Python stdlib only |
| `static/` | BluWall logo for the browser tab and phone home screen |
| `Dockerfile` | the server image: server code and logo only. The app is read from the `bluwall-app` share |
| `.github/workflows/build.yml` | on push: run the tests, publish `ghcr.io/<you>/bluwall` |
| `unraid/bluwall.xml` | Unraid container template (with logo) |
| `unraid/bluwall-icon.png` / `.svg` | the Docker-tab logo |
| `deploy_app.py` | send the current `BluWall Studio.html` to `\\TOWER\bluwall-app` (checksum-verified, keeps 10 for rollback) |
| `client/wallSync.js` | the sync client that's built into BluWall Studio (for reference) |
| `tests/` | `python tests/test_server.py` and `python tests/test_deploy.py` |

**Setup: see [INSTALL.md](INSTALL.md).**

Nothing personal is in this repo: no app file, collection, photos or sign-ins.

## Run it locally (testing)
    set BLUWALL_PASSPHRASE=some long passphrase
    set BLUWALL_DATA=%TEMP%\bluwall-data
    set BLUWALL_WEB=%USERPROFILE%\Downloads\BluWall\BluWall Backups\Server kit\local-app
    python deploy_app.py --share "%BLUWALL_WEB%"
    python server.py
Then open http://localhost:8080. `localhost` counts as secure, so sync works there without HTTPS.
