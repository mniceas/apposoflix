## Common questions

**Does the app change the quality of the video or the audio?**
No. Only the video is re-encoded, and only if you choose an option in *Compress video*.

**Why did a video come unchecked?**
Because it got no new subtitle. Check it if you want to process it anyway.

**The subtitle did not match the video.**
For shows, it needs the episode number in its name. For movies and shows, it has to be in the folder of the video or in a subfolder (such as `Subs`). Otherwise, use *Add subtitle…* on the video.

**The Flatpak does not show my disk.**
It can only see the home folder, `/mnt`, `/media` and `/run/media`.

**“Generate subtitles from the audio” does not work with the RPM.**
Also install the `apposoflix-whisper` package. See [[Installation]].

**The translation does not start.**
Look at *Settings → Status*: Ollama has to be running and the model installed. On Fedora: `sudo systemctl enable --now ollama`.

**Can it translate into English?**
Yes, if English is the first language in *Settings → Languages and subtitles*. With Brazilian Portuguese first, it translates into Portuguese. Other languages are not available yet.

**The translation got very slow.**
A game or another program is probably using the graphics card memory. Close it or leave it for later.

**I processed something wrong. Can I go back?**
Yes, while the original is in the trash: *Open → History and undo* (`Ctrl+H`). See [[Getting started]].

**It does not fit on the disk.**
The app checks the space first. Files in the trash still take up space.

**How do I delete the subtitles and images saved by the app?**
*Settings → Folders → Space used by the app*.

**Can I modify, distribute or sell the app?**
Yes, under the [GPL-3.0](https://github.com/mniceas/apposoflix/blob/main/LICENSE): whoever gets it from you must also get the source code, under the same license.

## Responsible use
- Use it only with videos and subtitles you have the right to use. The app does not download videos and does not remove copy protection.
- Subtitles belong to whoever made them. Before redistributing a video with them, check whether you may.
- The free TMDB key is for non-commercial use.
- ApposoFlix is an independent project, not affiliated with Netflix, Jellyfin, Plex, Emby, Kodi, OpenSubtitles, SubDL or TMDB. The trademarks belong to their owners.

## Privacy
- Translation, transcription and reading of subtitles are done on your computer.
- Searching for subtitles sends OpenSubtitles a code computed from the file, the title data and the episode; to SubDL (if you have the key), the title data and the episode.
- Posters and information send TMDB the name of the title. TMDB data is not used in the translation.
- The error log stays on your computer and is made not to keep file names, keys or passwords.

## Reporting a problem
Use **Help → Report a bug…**. The app prepares the text and opens an *issue* in your browser; **nothing is sent by itself**. Issues are public, so read it before sending. You can also open one directly in [Issues](https://github.com/mniceas/apposoflix/issues). Portuguese or English, either is fine.
