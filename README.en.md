<p align="center"><img src="icons/png/256x256/apposoflix.png" width="160" alt="ApposoFlix logo: a clapperboard with a down arrow and .ASS | .SRT"></p>
<h1 align="center">ApposoFlix</h1>
<p align="center"><em>Make your life easier and watch your stuff in peace.</em></p>
<p align="center"><a href="README.md">Português</a> · English</p>

For **TV shows, movies, anime, Asian dramas, cartoons** and whatever else you have on video: it adds subtitles, picks the audio
tracks and organizes **everything at once**, from a single movie to a whole collection. It makes MKV or MP4 files ready for your
media program (Jellyfin, Plex, Emby, Kodi) or for any player, without re-encoding the audio. For Linux.

![A season open in ApposoFlix](docs/screenshots/en/janela.png)

## What it does

- **Add subtitles in bulk**: each one goes to its movie or episode, even with different names.
- **Pick audio and subtitles**: keep, reorder, set default and forced, and apply to all videos.
- **Sync by itself**: fixes delays, frame rates and subtitles from another version of the video.
- **Search for subtitles** on OpenSubtitles and SubDL, with the closest to your video already recommended.
- **Join two videos**: the picture from one file with the audio and subtitles from another, in sync.
- **Generate subtitles from the audio**, on your computer, in the spoken language. Translation is into Brazilian Portuguese only.
- **Turn image subtitles** (Blu-ray) into text, and **edit** subtitle lines and chapters.
- **Check the videos you already have**: finds missing, out-of-sync or faulty subtitles and nonstandard names, and fixes what it can.
- **Organize for Jellyfin, Plex, Emby or Kodi**: standard folders and names, with TMDB data.
- **Compress to AV1**, if you want to save space, and **undo** what was processed.

## Installing

    flatpak install --user --from https://mniceas.github.io/apposoflix-flatpak/ApposoFlix.flatpakref

There is also an RPM for Fedora in the [releases](https://github.com/mniceas/apposoflix/releases/latest). The app follows the system
language; to change it: *Settings → General → App language*.

The full guide is in the app (*Help → Documentation*) and in the [wiki](https://github.com/mniceas/apposoflix/wiki/English).

## License

[GPL-3.0](LICENSE). This product uses the TMDB API but is not endorsed or certified by TMDB. ApposoFlix is an independent project, not
affiliated with Netflix, Jellyfin, Plex, Emby, Kodi, OpenSubtitles or SubDL.
