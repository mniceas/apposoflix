For the videos **you already have**: finds problems in the subtitles, the name and the file data, solves what it can by itself and shows what is missing.

The app looks **only at what you point it to**, never at the whole computer. Checking changes nothing.

## A folder that is already open: Check subtitles
You opened a folder normally and want to know how its subtitles are? Click **Check subtitles**, above the list. It does not open another tab or change your output options.

The *Status* of each video says whether there are subtitles in your language, whether they are complete and whether they are in sync. The panel above the list shows what is missing, with the button that solves it (*Search for subtitles*, *Generate from audio*, *Translate*…). What the app can fix by itself, such as the sync, comes already fixed and with the video checked; those that are right stay as they were.

- With several videos selected, it checks only those. *Check subtitles* is also in the right-click menu.
- Where there is only one subtitle, the sync is checked by the audio: a few seconds per video. *Stop* keeps what was already seen.
- *Complete and in sync* says nothing about the translation. If a Portuguese one looks automatic and poor, Status says *poor translation?*, with examples on hover. Not every bad translation is noticed: if in doubt, use *Test a clip*.
- The *×* on the panel closes the result.

The *Check* button in the top bar, below, is for the library: it also checks names and folders and replaces the files in place.

## 1. Choose what to check
On the *Check* button in the top bar:

| Option | What for |
|---|---|
| **Library** (`Ctrl+Shift+B`) | The folders set in the [[Settings]]. It is fast; turn on *Full check* to also verify the sync and the text of the subtitles |
| **A folder…** | A show, a season or a movie. Always a full check |
| **One or more files…** | Only the chosen videos. Always a full check |

For a video already in the list, right-click it and choose *Check and fix in place, in another tab*.

## 2. See the result
The check has two parts, with the time left:
- **Tracks, subtitles and names**: a few seconds, even for a long show.
- **Sync by the audio**: only for videos without another subtitle to compare with. It reads each video in full (seconds per video on an SSD). *Skip this part* goes on without it.

If it is a single show, it opens right away, with **one tab per season**. If there are several, a list by show or movie appears: check the ones you want and click *Fix the checked ones*.

![Result by show and movie](verificar.jpg)

### The same problem in the whole library
In *Show*, change *By show or movie* to **By problem**. The list then has a group for each thing that is missing: no subtitles in your language, audio with no language set, nonstandard name… Check a group (or only some of its videos) and click *Fix the checked ones*: they all open together in one tab, and the button in the panel applies to all of them at once. The fix touches only the chosen problem; for example, setting the audio language does not move any video to another folder.

## 3. Solve what is missing
The tab has all the videos with problems. The panel above the list says how many are ready and what is missing, with the button that solves each thing. The *Status* column shows the same, video by video.

![Check panel in the tab](corrigir.jpg)

| What was found | What happens |
|---|---|
| Subtitle out of sync | Already fixed |
| Loose subtitle, outside the video | Already added: it goes into the video, and its file goes to the trash |
| Nonstandard name or folder | Already comes with the right name and folder, from TMDB. Check the poster and the season |
| Subtitle with no language set | The app finds out from the track name or the text; if it cannot, the panel asks |
| Internal title from a download site | Already replaced |
| Faulty automatic subtitle (looping lines, made-up times) | *Search for subtitles* or *Generate from audio* |
| Translation that looks automatic and poor (Portuguese only) | *Search for subtitles* or, if you think it will do, *It is fine: keep* |
| No subtitles | *Search for subtitles* or *Generate from audio* |
| Subtitles only in another language | *Search for subtitles* or *Translate* (into Portuguese) |
| Sync that could not be confirmed | *Compare with the transcription* (about 1 minute per video). If that is not certain either, watch a clip with *Test a clip* and click *I checked: it is right* |
| Subtitle from another episode (the lines do not match the audio at any point) | Shows up after *Compare with the transcription*. *Search for subtitles* or *Generate from audio*; if you checked and it is right, *I checked: it is right* |
| Commentary audio (two audio tracks in the same language with different content) | If the subtitle shows which one belongs to the movie, the commentary comes unchecked (check it again if you want). If there is no certainty, *Listen to 20 s* and choose *Remove this audio* or *I listened: keep it* |
| Audio with no language | The app finds out from the track name (“EN”, “JP”…) or by listening; if it cannot, the panel offers *Find out by listening* and *Set the language…* |
| Group or site name in the tracks | Already cleaned |
| File that does not open | Download it again; it cannot be fixed from here |

When a video is ready, it is checked by itself. Click the episodes mentioned in the panel to select them all in the list.

*Generate from audio* and *Translate* only show up when your main subtitle language is Portuguese, the language the translation writes in. For other languages, use *Generate subtitles from the audio, in the spoken language* in the right-click menu.

**Apply to all** copies the track choices of one video to the others. If the season has videos with different tracks, the app asks whether to apply to all or only to those with the same ones. None loses the subtitle it had in your language.

## 4. Process
In this tab the button is green: *Reprocess checked videos*. Before starting, the app shows what the folder will look like and asks about the originals:
- **Replace the originals**: each one goes to the **trash** only after the new one is ready. In MKV files where only the tags change (language, name, default), the file itself is changed instantly, with no copy in the trash.
- **Keep the originals**: both stay on the disk.

- You do not have to wait for all of them: those still missing something stay unchecked.
- If the file name does not give the season, the app looks for the season name on TMDB (“Part 4 – …”) or uses running numbers (episode 118 = season 4, episode 5). If that fails, it uses 1 and says so in *Status*: right-click → *Change the season…*.
- When TMDB joins or splits the seasons differently (2 seasons of 12 in the files, 1 of 24 on TMDB), the app uses the TMDB numbering, which is what the media program understands, and says so in *Status*.
- The old folder goes to the **trash** when it becomes empty or only has leftovers: covers, `.nfo`, subtitles and the seek bar previews the media program creates (`trickplay` folder). If it still has another video, it stays. Covers do not go to the new folder (the media program downloads them again), and the program may forget what was already watched.
- The options in this tab do not change your preferences.

A complete subtitle that the file marks as forced is not a problem: the app sees how many lines it has.
