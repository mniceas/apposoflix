Download the files from the [releases](https://github.com/mniceas/apposoflix/releases/latest) page.

## Flatpak (any distribution)
Already includes ffmpeg, whisper.cpp (transcription) and Tesseract (reading image subtitles). The KDE runtime comes from Flathub.
```
flatpak install --user --from https://mniceas.github.io/apposoflix-flatpak/ApposoFlix.flatpakref
```
This way your system's store (such as Discover) shows the logo and the version numbers. If you prefer to download the release file:
```
flatpak install --user ApposoFlix-0.7.0.flatpak
```
The Flatpak can see your home folder, `/mnt`, `/media` and `/run/media`. Videos anywhere else are invisible to it.

## RPM (Fedora)
```
sudo dnf install ./apposoflix-0.7.0-1.fc45.noarch.rpm ./apposoflix-whisper-1.9.6-1.fc45.x86_64.rpm
```
The second package, `apposoflix-whisper`, is optional: it is only needed to **generate subtitles from the audio**. Everything else works without it.

## Optional
| For | What it needs |
|---|---|
| Translating subtitles (into Portuguese) | [Ollama](https://ollama.com) installed and running. The model is installed with a button in *Settings → Translation and transcription* (3.3 GB) |
| Generating subtitles from the audio | A 1.6 GB model, downloaded the first time. A graphics card with Vulkan is much faster |
| Poster, overview and correct names | A free [TMDB](https://www.themoviedb.org/settings/api) key |
| Searching for subtitles online | A free [OpenSubtitles](https://www.opensubtitles.com/consumers) key and, optionally, a [SubDL](https://subdl.com) one |

Transcription needs a processor with AVX2 (most of them since 2013).

**Settings → Status** shows what is already working.

## App language
The app follows the system language: Portuguese if the system is in Portuguese, English otherwise. To choose, use *Settings → General → App language*; the change takes effect when the app is reopened.

## Updating
Every time it opens, the app asks GitHub, in the background, whether there is a new version. If there is, the **Check for updates** button (in the right corner of the top bar, next to *Current version*) becomes **Update to X**, painted green. Clicking it opens a panel with what's new; you can close the panel and keep using the app while it downloads. Nothing is downloaded unless you ask. Clicked when there is no new version, it checks right away, and *Settings → General* turns off the check on startup.

With **Update now**, the app downloads the package for your type of installation and checks the SHA-256 sum of the release:
- **Flatpak**: downloads and installs right there, and the button becomes **Restart the application**. The system does the installing and checks the signature; the first time, it asks whether the app may update itself (just confirm). Discover also starts telling you about new versions;
- **RPM**: installs with dnf, and the system asks for the administrator password;
- **source code**: `git pull`.

### I installed the new version and the app is still the old one
This happens when coming from 0.6.4, 0.6.5 or 0.6.6 with Flatpak: those versions open Discover, which does not update an app that was installed from a package file. Just this once, with the package in *Downloads*, paste this in a terminal (your settings stay; if it says the system copy is not installed, that is fine):

    flatpak install --user -y ~/Downloads/ApposoFlix-*.flatpak
    flatpak uninstall --system -y io.github.mniceas.ApposoFlix

If there is more than one ApposoFlix package in *Downloads*, type the name of the newest one. From then on, the app updates itself.

### Discover shows a generic icon and "master" instead of the version
This happens when the app was installed from the `.flatpak` file: the system does not download the app's information. To turn it on, just once, paste this in a terminal and open Discover again:

    flatpak remote-modify --user --enumerate apposoflix-origin
    flatpak update --user --appstream apposoflix-origin

What changed in each version is in *Help → What's new in this version* and in the [releases](https://github.com/mniceas/apposoflix/releases).

## Checking the download
Each release lists the SHA-256 sums of the files. Compare them with `sha256sum file-name`.

To run from the source code, see [[Development]].
