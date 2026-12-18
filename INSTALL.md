# BluWall Studio on Unraid: install guide (Option B)

You get one BluWall on your Unraid server. Your PC, phone and tablet all use it, every change saves to the
server automatically (collection **and** photos), and it shows up in the Docker tab with its own logo.

```
              server code only                                  app file (96 MB), straight over your network
This PC ──git push──▶ GitHub ──Actions──▶ ghcr.io/<you>/bluwall      This PC ──deploy_app.py──▶ \\<unraid-ip>\bluwall-app
                                               │ auto-update                                        │ read-only
                                               ▼                                                    ▼
                                   Unraid container "BluWall" ◀─────────────────────────────────────┘
                                        │  /data = /mnt/user/appdata/bluwall  (collection, photos, devices, versions)
                                        ▼
                         PC • Phone • Tablet  (https via Tailscale)
```

**Nothing personal ever goes to GitHub.** The repo and image hold only the server code and the logo. Your app
file, collection, photos and sign-ins stay on your own hardware.

---

## 1. GitHub (one time, on this PC)
1. Make a free GitHub account if you don't have one.
2. Install the GitHub CLI and sign in. A browser window opens, and you sign in there yourself:

       winget install GitHub.cli
       gh auth login

3. Create the repo (your name `yukkerz` is already filled in everywhere):

       cd "%USERPROFILE%\Downloads\BluWall\BluWall Backups\Server kit"
              gh repo create BluWall --public --source . --push

   **Public is recommended.** There is nothing personal in it, and it lets Unraid download the image and show the
   logo without a login. Prefer private? See "Private repo" at the end.
4. Watch **Actions** on the repo page until the run is green (about 2 minutes). Then on GitHub go to your profile →
   **Packages** → `bluwall` → **Package settings** → **Change visibility → Public**.

## 2. Unraid shares (one time)
1. **Shares** → **Add Share** → name `bluwall-app` → **Add Share**.
2. Open the new share → **SMB Security Settings** → Export: **Yes**, Security: **Private** → give *your* user
   **Read/Write** → Apply. This is the only folder this PC can write to.
3. On this PC, check that `\\<server-name>\bluwall-app` opens in File Explorer. **Use the same name your other
   mapped Unraid drives use** (e.g. `\\TOWER\…`). Windows refuses a second connection to the same server under a
   different address (IP vs name), which looks like a login that never works.
4. Tell the publish script where the share is. This is a one-line file that stays on this PC and is never committed:

       echo \\<server-name>\bluwall-app> .deploy-target

5. Send the app the first time:

       python deploy_app.py

## 3. Add the container
1. Unraid web UI → `>_` (terminal, top right) → paste this one line:

       wget -O /boot/config/plugins/dockerMan/templates-user/my-BluWall.xml https://raw.githubusercontent.com/yukkerz/BluWall/main/unraid/bluwall.xml

2. **Docker** tab → **Add Container** → Template **BluWall**:
   - **Passphrase**: at least 12 characters. Each device types it once.
   - **Web port** 8094, **Collection data** `/mnt/user/appdata/bluwall`, **App folder** `/mnt/user/bluwall-app`
     (read-only). Leave these as they are.
3. **Apply**. BluWall now appears in the Docker tab **with its logo**, and the log ends with `BluWall on :8080`.

Logo missing? The `Icon` URL in the template points at your GitHub repo, so it shows once the repo is public.
Backup option: copy `unraid/bluwall-icon.png` to `\\<unraid-ip>\flash\config\plugins\dockerMan\images\BluWall-icon.png`.

Quick check: `http://<unraid-ip>:8094` shows your wall, with the BluWall logo on the browser tab.

## 4. HTTPS with Tailscale (recommended for sync; required for the barcode camera)
1. Unraid **Apps** → install **Tailscale** → sign in. Install the Tailscale app on your PC and phone, using the same account.
2. login.tailscale.com → **DNS** → turn on **MagicDNS** and **HTTPS Certificates**.
3. Unraid terminal:

       tailscale serve --bg --https=8443 http://127.0.0.1:8094
       tailscale serve status        # prints e.g. https://tower.tail1234.ts.net:8443

   Use port **8443**: Unraid's own web server already holds 443 for itself, so a Serve on 443 never answers.

   Bookmark that address, **including `:8443`**, on every device. Only your Tailscale devices can open it. On your phone,
   **Share → Add to Home Screen** gives you the BluWall logo as an app icon.

### Optional: Home Network Mode

On an existing Unraid container, update the image, then edit **BluWall** and add
a **Variable** with key `BLUWALL_HOME_NETWORK` and value `1`. Apply and confirm
`/api/health` reports `homeNetwork: true`. Open the app by its private IPv4
address (for example `http://<unraid-ip>:8094`) and sign in separately. If your
collection is already on Unraid, use **Use server copy** unless you deliberately
want to replace it. Export any older browser-only edits first, or redo them on
the synced copy. Both addresses use the same data; browser sessions are separate.

This mode defaults to off. HTTP transmits the passphrase and device key without
encryption, and the browser's camera scanner still needs HTTPS. Don't forward
the BluWall port or expose it to untrusted networks; use Tailscale HTTPS away
from home. Remove the variable or set it to `0` to turn the mode off.

## 5. Moving your collection over (one time)
1. Open the old file (`Downloads\BluWall\BluWall Studio.html`) → **💾** at the top → **Export JSON**.
2. Open your `https://…ts.net` address → **💾** → **Import JSON** → choose that file.
3. **💾 → Unraid sync** → name `PC` + passphrase → **Sign in** → **Start server with this collection**.
   Your photos upload right after.
4. Phone: same address → **💾 → Unraid sync** → `Phone` + passphrase → **Sign in** → **Use server copy**.

From then on, every device stays signed in and syncs by itself. Use **Devices** to remove a lost phone, and
**Versions** to restore an earlier collection.

## 6. Updates
- **App updates (new features):** after each round we run

      python deploy_app.py

  It copies to a temp file, checks the SHA-256, copies the current version into `old-versions/` (last 10), then swaps
  the new one in with a single rename, so the app is never missing, even for a moment. Open tabs show **"New BluWall version ready · Reload"**. Undo with `python deploy_app.py --rollback`. You can repeat it to step further back. A version you undo is kept in
  `old-versions/rolled-back/` but is never restored by another rollback.
- **Server updates (rare):** push to GitHub, and Actions builds a new image. Unraid → **Apps** → install
  **CA Auto Update Applications** → **Docker Auto Update** → on for `BluWall`. Roll back a server update by changing the
  Repository tag from `:latest` to an older tag (listed under GitHub → Packages → bluwall).

Neither kind of update touches `/mnt/user/appdata/bluwall`.

## What's where
| Place | What | Shared over the network? |
|---|---|---|
| `/mnt/user/bluwall-app/index.html` | the app (BluWall Studio) | yes: only this PC, to publish |
| `/mnt/user/bluwall-app/old-versions/` | last 10 app versions | yes |
| `/mnt/user/appdata/bluwall/collection.json` + `versions/` | collection + last 300 saves | **no** |
| `/mnt/user/appdata/bluwall/art/` | your photos (`.trash` keeps the last 300 replaced or removed) | **no** |
| `/mnt/user/appdata/bluwall/devices.json` | signed-in devices (key fingerprints only) | **no** |

Include `appdata/bluwall` in your Unraid appdata backup.

## Private repo instead?
That works too. Then Unraid needs a read-only key: GitHub → Settings → Developer settings → Tokens (classic) →
**read:packages** only, and on Unraid run `docker login ghcr.io -u <your-name>` and paste the token. For the logo, use
the flash-drive icon step in section 3.
