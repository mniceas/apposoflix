![Settings, Status section](config.jpg)

**Apply** saves and takes effect right away, without closing the window. **OK** saves and closes. **Cancel** discards only what changed after the last *Apply*.

| Section | What it has |
|---|---|
| **Status** | What is ready and what is missing |
| **General** | App language, notification when finished, warning when the graphics card or processor is busy, look for a new version on startup, export and import |
| **Appearance** | Color mode (same as the system, light, dark, or light by day and dark at night), color scheme (the system's, ApposoFlix's or a well-known theme: Dracula, Catppuccin, Nord, Gruvbox, Solarized, Tokyo Night, Rosé Pine, One, Everforest, Kanagawa, plus High contrast and Negative; all have a light and a dark version), accent color and control style (Union, Breeze, Darkly, Fusion) |
| **Languages and subtitles** | Order of the languages, SDH, automatic sync, default audio, find out the audio language by listening, clean track names, tags in the file itself, remember the choices of each show, metadata language |
| **Folders** | Media program, libraries, notice of new videos in Downloads, starting folder, space used by the app |
| **New tabs** | Which output options a tab starts with |
| **Accounts and keys (API)** | OpenSubtitles, TMDB and SubDL |
| **Translation and transcription** | Models and optional extras (install and remove) |
| **Keyboard shortcuts** | All of them can be changed |

![Color schemes in Settings, Appearance](aparencia.jpg)

## App language
*General → App language* switches between English and Portuguese. The app offers to restart and opens the same folders again; the choices made in the tracks are not kept. The languages of the subtitles are separate, in *Languages and subtitles*: the first one in the list is your main language, the one the app looks for in every video.

## TMDB key (poster, names and folders)
1. Create a free account at [themoviedb.org](https://www.themoviedb.org).
2. In [Settings → API](https://www.themoviedb.org/settings/api), request a key.
3. Paste the *API Key* or the *Read Access Token* in *Accounts and keys (API)* and click **Connect**.

## OpenSubtitles key (searching for subtitles)
1. Create an account at [opensubtitles.com](https://www.opensubtitles.com).
2. In [consumers](https://www.opensubtitles.com/consumers), create a key.
3. Paste the key and click **Connect**. User and password are optional and increase the daily quota. Use your **username**, not your email.

## SubDL key (optional, more subtitles)
With it, *Search for subtitles* also looks on SubDL. The app never asks for the site password.
1. Create an account at [subdl.com](https://subdl.com) and generate the API key.
2. Paste it in *Accounts and keys (API)* and click **Connect**.

On startup, the app checks the accounts online by itself, in the background and at most every 6 hours. If a key is rejected, the **Settings** button shows an alert and *Status* says which one. Without internet, nothing changes.

The keys are kept in the settings file, readable only by your account, not encrypted. The password is only saved if you check *Remember the password*.

## Taking it to another computer
*General → Export…* creates a file with languages, folders, options, model, notices, appearance and shortcuts. Accounts, passwords and keys are **not** included.
