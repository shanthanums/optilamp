# OptiLamp: start here

This zip has the whole OptiLamp project in `smart_lamp_ppt/`. It replaces the files in your folder on the laptop.
`older-updates/` holds the earlier login + Lumi update; it is already included in the new project, so you do not need to copy it in.


Everything here is typed in the **Antigravity terminal** (Terminal > New Terminal).
The commands are for Windows PowerShell, which Antigravity opens by default.

## 1. Get your GitHub copy up to date

```powershell
cd C:\Users\HP\.gemini\antigravity-ide\scratch\smart_lamp_ppt
git remote -v              # should show your GitHub repository
git status                 # note anything you changed and haven't pushed
git pull
```

If `git status` lists changes of yours, commit them first (`git add -A`, then `git commit -m "my changes"`),
then `git pull`.

## 2. Copy in the new files

1. Unzip `optilamp-full-project.zip`.
2. Open the unzipped `smart_lamp_ppt` folder, select everything inside it (Ctrl+A) and copy it.
3. Paste into `C:\Users\HP\.gemini\antigravity-ide\scratch\smart_lamp_ppt` and choose
   **Replace the files in the destination**.

Then remove the old files the new app no longer uses. `models.py` and `routes/` hold the old demo
passwords (user1/user123), which must not be on the live site. Git keeps a copy in its history
if you ever need them back.

```powershell
git rm -r --ignore-unmatch routes models.py static/js/login.js static/js/dashboard.js static/js/login-extras.js static/js/dashboard-lumi.js static/css/styles.css
```

## 3. Try it on the laptop

```powershell
pip install -r requirements.txt
python app.py
```

Open http://localhost:8085/admin and create the owner account, then http://localhost:8085 and
create your user account. Press Ctrl+C in the terminal to stop.

## 4. Send it to GitHub

```powershell
git add -A
git status
```

Check the list: `optilamp.db`, `clips/`, `.env` and `instance/` must NOT be in it (they're
ignored on purpose). Then:

```powershell
git commit -m "OptiLamp: database, admin console, Lumi everywhere, phone app, Render deploy"
git push
```

If `git push` says there is no upstream branch, run the command it prints
(usually `git push -u origin main`).

## 5. Make the sync key

The laptop and the live site share one secret so nobody else can send readings or commands.

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Copy the line it prints. You'll paste it twice (steps 6 and 7). Don't put it in any file that goes to GitHub.

## 6. Create the live site on Render (free)

1. Go to https://render.com and sign in with GitHub.
2. Click **New +** > **Blueprint**.
3. Pick your OptiLamp repository. Render reads `render.yaml` and shows one free web service
   named `optilamp`.
4. It asks for **OPTILAMP_SYNC_KEY**: paste the key from step 5.
5. Click **Apply** (or **Deploy Blueprint**). Wait until the service says **Live** (a few minutes).
6. Open the service and copy its address, for example `https://optilamp.onrender.com`.
   If that name was taken, Render adds a few letters to it.

From now on, every `git push` updates the live site by itself.

## 7. Link the laptop to the live site

In the `smart_lamp_ppt` folder, copy `.env.example` to `.env` and fill it in:

```
OPTILAMP_CLOUD_URL=https://optilamp.onrender.com
OPTILAMP_SYNC_KEY=the-key-from-step-5
```

Start OptiLamp again with `python app.py`. The terminal shows `Live site sync: on`.
Within a minute the live site knows your accounts, and you can sign in there with the same
user ID and password. **Admin > Devices** shows "Live site sync: Active".

## 8. Phone app

Open the live site address on your phone, sign in, then:

* **Android (Chrome):** ⋮ menu > **Install app**
* **iPhone (Safari):** Share > **Add to Home Screen**

## 9. Show up in Google

The login page already has a title, description and sitemap. To be listed sooner:
go to https://search.google.com/search-console, add your live site address, and submit
`https://<your-site>.onrender.com/sitemap.xml`. Admin pages, the dashboard and the app are
always hidden from search engines. You can turn listing off under **Admin > Site settings**.

## Good to know about the free plan

* The live site sleeps after 15 minutes with no visits and takes about a minute to wake up.
  While the laptop is running OptiLamp it syncs every second, which keeps the site awake.
* The live site forgets everything when it restarts or sleeps. That's fine: the laptop sends
  everything back within seconds. Your history only ever lives in `optilamp.db` on the laptop.
* Sign-in on the live site works only while the laptop runs OptiLamp (accounts live on the laptop).
* Free sites get 750 hours a month, enough to stay on all month.
