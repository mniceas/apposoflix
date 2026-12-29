Click a video to see its tracks: audio and subtitles, from inside the video or from files.

| Column | What it is for |
|---|---|
| **Keep** | Unchecked, the track is left out of the new file |
| **Track name** | The text the player shows. Empty, the track gets the name of its language ("Korean", "Brazilian Portuguese"), shown in gray in the field |
| **Language** | Recognized by the file name, the track name or the text of the subtitle. For a subtitle marked just as "Portuguese", the text tells whether it is from Brazil or Portugal; with no clues, Brazil is assumed |
| **Default** | The one that starts turned on; one per type |
| **Forced** | Subtitle only for signs and lines in another language |
| **Sync** | Delay or advance in seconds; *Auto* fixes it by itself |

The arrows change the order, and the button at the end of the row plays 20 s of the audio or shows the first lines of the subtitle, with the option to edit them.

Right-clicking a track also lets you remove it, from this video only or from all videos in the tab. The original file does not change until you process.

## Editing the lines of a subtitle
Right-click the subtitle → **Edit the lines…**. It works for subtitles from files and from inside the video. An image subtitle (PGS) has to become text first: *Turn into text (SRT)*, in the same menu.

![Line editor](falas.jpg)

- **Text**: click the line and type below. The picture shows the video at the moment the line starts.
- **Time**: drag the edges of the line on the sound wave, or type in *Start* and *End*. The times are those of the video, with the track sync already included.
- **Add, Split, Merge and Delete**: *Split* cuts where the cursor is in the text.
- **Change the time…**: advances or delays only the selected lines, everything from there on, or all of them.
- **Find** (`Ctrl+F`): finds and replaces a name in all lines at once.
- **Review** (`F8`): goes through the lines that are too fast to read, overlap, have no text or have a wrong time. They are only hints.
- **Compare with another subtitle**: shows what another subtitle of the video says at that moment, useful for reviewing a translation.
- **See in player**: opens a clip with the lines as they are, even before saving.

`Ctrl+Z` undoes, `Ctrl+↓` and `Ctrl+↑` move from one line to the next, and `Ctrl+S` saves.

**The original file does not change.** The app saves a copy, which joins the tracks in place of the original and goes into the video when you process. To give up: right-click → *Back to the original subtitle*. If you close the app before processing, the copy is kept, and the editor offers to continue from it. In an ASS subtitle, styles and positions stay as they were.

## The dub in your language
When the video has no audio in your main language, the app looks in your libraries, in Downloads and in the last folder used in *Add video or audio…* for another copy of the same episode or movie that has it. If it finds one, a notice above the list offers to **Join the dub**: it brings only that audio and fixes the sync by the sound. The other file does not change. If you close the notice, the *Status* column keeps saying *dub to join*, and right-clicking the video does the same.

If it does not find one, the information panel (`F9`) shows:
- **Dub**: whether it exists, according to [MyDubList](https://mydublist.com). The list covers anime only and does not tell Brazilian from European Portuguese.
- **Where to watch**: the services that have the title in your country (JustWatch data, through TMDB). They do not give the audio language: check there.

The app does not look for or download audio from the internet, and nothing about your files goes to MyDubList: the whole list is downloaded and searched on your computer. It needs the TMDB key. To turn it off: *Settings → Languages and subtitles → Look for the dub in my language*.

## Chapters
Chapters are the points for skipping between scenes in the player. When the video has chapters, the last row of the list shows how many there are, their times and names (many files come without names). They go into the new file; **uncheck the row** to leave them out. Right-clicking it removes or keeps the chapters of all videos in the tab. When joining two videos, the chapters are those of the video the picture comes from.

To change them, click the **pencil** in the row, or right-click → *Edit the chapters…*:
- **Time and name**: double-click and type. The time is `hours:minutes:seconds`, like `0:22:18`.
- **Add** and **Remove**; *See this point* opens a clip from there in your player.
- **Tidy names**: Main Titles becomes Opening, End Credits becomes Credits, Part 01 becomes Part 1. If your player skips the opening by itself, it may depend on the original names.
- **Change the same names in the other videos**: carries only the names; the times of each episode stay.

Video without chapters: right-click the tracks → *Create chapters…*.

![Chapter editor](capitulos.jpg)

## Group and site names
Many files carry, in the track name, who published them or technical data: “[Group]_CR_AAC”, “DTS 1509 Kbps”. The app removes that on opening, and the track gets the name of its language. Hover over the field to see what is in the file. Names that say something (“Director's commentary”, “Classic dub”) stay. To turn it off: *Settings → Languages and subtitles → Remove group and site names from track names*.

## Changing only the tags
Changing language, name, default or forced does not require copying the video. The app changes **the file itself**, in less than a second, when:
- the video is MKV and stays MKV, without compression;
- *Move the original to the trash* is checked, or you chose to replace the originals in *Check*;
- no track is added, removed, reordered or resynced.

Since the file is the same, **no copy goes to the trash**, and the app tells you first. It keeps the old header while writing, checks the file afterwards and, if something does not match or the power goes out, puts back what was there. If the change does not fit in the header, if the destination is another disk or if the file has a second name on the disk (a torrent seeding through a link), it copies the tracks as usual. To always copy: *Settings → Languages and subtitles → If only the tags change, change the file itself*.

## Joining two videos (picture from one, audio from the other)
You have the 4K picture, but the dub only in the 720p version? Open one of them and click **Add video or audio…**, below the tracks, or drag the other file onto the track list. For a season, drag the whole folder of dubs: each one joins its own episode.

1. The other video joins the list with everything it has: picture, audio and subtitles. *Video 1* is the one you opened, *Video 2* the added one, and each track says which one it came from.
2. **Choose the picture** by selecting the video in the list. The ▶ at the end of the row opens each one in your player, to compare.
3. Leave checked the audio and subtitles you want. The app compares the music and effects of the two videos and fixes the sync, even with a dub in another language: about 15 s per episode, 30 s for a movie. Changing the picture redoes the math by itself.

For a season, select all the files at once: each goes to the right episode, and a window asks what to bring. An audio-only file works too.

- **The original is the video you opened**: the name, the folder and *Move the original to the trash* apply to it. The added one is never changed or deleted.
- **Nothing is re-encoded**: the audio is copied as is.
- **Extra or missing scenes** (✂ in Sync): what is extra is removed; where the dub is missing, the audio is silent. Check near the cuts with *Test a clip*, with the audio selected in the list.
- **Another speed** (25 frames per second versions): it can only fit by re-encoding that audio. The app asks first.
- If Status says *check the sync*, the sound of the two did not match: it may be another episode, or a very different version.

An audio that is already in the video but out of time can also be fixed with *Auto*, in the Sync column.

## Audio with no language set
Many videos come with “undefined” audio. With the transcription model installed, the app **listens to 6 clips** of each such audio, in the background, about 6 s per video. When it is certain, it sets the language, and the Status column says *audio language found*. If in doubt, it changes nothing and shows its guess (*maybe Japanese, please check*).

To check an audio that already has a language, right-click it: *Find out the language of this audio by listening*. If what is heard does not match, the app asks whether to change it.

The app checks the model's guess against the text it writes (kana is Japanese, hangul is Korean…), because the guess alone can be wrong: in an old anime, the model said *Korean, 99%* and transcribed Japanese. To turn it off: *Settings → Languages and subtitles → Find out by listening the language of audio with no language set*.

## Subtitles burned into the picture
Some videos have the lines **written in the picture itself**, with no subtitle track. They cannot be removed or replaced, and do not show in the track list. When the video has no subtitles or audio in your language, the app reads the lower part of a few frames, in the background. If it finds lines there, the Subtitles column shows *🇺🇸 in the picture* and Status says *subtitles in English already in the picture: no other needed*. Hover to see some of the lines it read.

A channel logo, a sign or a name in a corner does not count: only text in the middle of the screen that looks like a subtitle, at several different moments. *Check* does not report these videos as *no subtitles* either.

## Apply to all
Set up one episode and click **Apply to all videos**. The tracks match by language and flags, not just by position, so it works when episodes have different tracks. A track the model does not have follows what you chose for the same language; if you kept only a few subtitles, those in languages the model does not have are left out too. With several videos selected (Ctrl or Shift), it applies only to them.

## Repeating the choices of a show
When an episode is done, the app remembers the track choices of that show: which stayed, languages, names and the default. When you open other episodes of it, such as the next season, it offers to **Repeat the choices**. Nothing changes unless you click, and *Undo* goes back to what it was.

- It is also in the right-click menu of the video list.
- The sync is not repeated, because it belongs to each episode. Neither are subtitles and audio brought in by hand.
- To turn it off or forget what was saved: *Settings → Languages and subtitles*.

## Keeping only some languages
*Keep languages…* removes everything you do not care about at once, in one video or in the whole tab. To have videos open that way, turn on *Open videos with only the subtitles in my languages checked* in *Settings → Languages and subtitles*.

## SDH
Subtitles for the deaf, which describe sounds and say who is speaking. By default they are only used when there is no regular one in the language. You can reverse this in the settings.
