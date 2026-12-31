## Searching OpenSubtitles and SubDL
You need the key of at least one of the two sites (see [[Settings]]). With both, the results come together in the same window; those from SubDL have “SubDL” at the end of the line. Use *Search for subtitles* in the toolbar or right-click the videos.

![Search results](busca.jpg)

- The `★ recommended` one is always in **your language** first and, within it, the closest to the video: made for that file, same fps, same source and quality.
- **Download in another language and translate** is for when there is no good subtitle in English. It shows up for the other languages in your list (*Settings → Languages and subtitles*).
- **Does the site use another name for it?** The app finds out by itself from the episode names (needs the TMDB key) and shows the name it found. If there is still nothing, change the name or the season in the window itself and click *Search like this*.
- Searching does not use the daily quota; downloading does. A subtitle already downloaded does not count again.
- On SubDL, many subtitles come in whole-season packages: the app downloads only the file for the right episode.

## Automatic sync
Subtitles that join the videos are compared with the speech in the audio or with another subtitle in the video. The app fixes:
- a fixed delay or advance;
- a subtitle made for another frame rate (25 × 23.976 fps);
- **a subtitle from another version of the video** (extended, TV, with cut scenes): each part gets its own adjustment and the lines of missing scenes are removed.

It usually takes a few seconds. When the audio alone is not certain, *Auto* and the subtitle search transcribe the speech to check, which takes one to a few minutes per video. In films (over 1 h 15 min), the app first listens to 64 half-minute parts, which takes about 1 minute, and only transcribes the rest if they are not certain or if a scene seems to be missing or extra. *Status* shows the step, the percentage and how much is left; *Stop* leaves the subtitle as it was.

The adjustment is only applied when it is certain. If in doubt, the app does nothing and says so in the *Status* column.

**By text**: in shows with fast, continuous speech (Chinese animation, for example), not even the transcription is certain from the timing. Then the app translates the transcription into the language of the subtitle (Portuguese or English) and lines up the lines that **say the same thing**. It finds subtitles that are minutes late, parts with different delays and subtitles made for another frame rate. It needs Ollama with the translation model and takes about 3 minutes per video the first time; after that the translation is saved. It does not make adjustments under 2 s this way: text is not that precise.

### When it does not work
| Situation | What to do |
|---|---|
| “uncertain sync” | The subtitle may come from another episode or version. Test it or find another |
| Cartoon or video with music all the time | Use the *Auto* button: it can use the transcription of the speech |
| A line out of place near a cut | It is a limitation; check with *Test a clip* |
| Only a small adjustment is missing | Type the seconds in the *Sync* column |

To turn off the automatic check: *Settings → Languages and subtitles*.
