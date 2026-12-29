This works for shows, movies, anime and any other video. The example is a season with loose subtitles in the same folder; movies work the same way.

1. **Open the folder.** Drag it to the window or use *Open*. Each subtitle is matched to its episode **by number** (S01E05, 1x05, “- 05 [BD]”, “Episode 5”…), even when the names are different. Movies need no number: with one movie per folder, the subtitle next to it belongs to it.
2. **Look at the list.** Only videos that got a subtitle come checked. `★` is the default track, `F` the forced one and `+` one that came from a file.
3. **Click a video** and adjust its tracks below: what to keep, language, name, default and forced.
4. **Repeat it in the others** with *Apply to all videos*.
5. **Wait for the sync.** New subtitles are checked automatically; the result shows in the *Status* column.
6. **Test first**, if you like: *Test a clip* opens a minute and a half in your player.
7. **Choose where to save**, in *Output of this tab*. See [[Organize the library]].
8. **Process checked videos.**

Each finished video gets a **green** row and a green ✔. When all the videos in the tab are done, the tab turns green too.

## Several things at once
- **Tabs:** a show in one, a movie in another. Each tab has its own options and they process at the same time.
- **Several folders:** on the arrow of the *Open* button; select them with Ctrl or Shift, or drag them all together.

![A tab with two movies](filmes.jpg)

## Notice of new videos in Downloads
Turn it on in *Settings → Folders → New videos* (it is off by default) and choose the folder. When a video finishes downloading, the app tells you and shows an **Open** button; the option is also in the *Open* menu. Each show opens in its own tab.

- It only works while the app is open. When it opens, it tells you about the videos that arrived while it was closed.
- What was already in the folder when you turned the notice on does not count.
- The app only reads names, sizes and dates, and never opens anything by itself.
- A paused torrent that already reserved all its disk space may look finished too early.

## History and undo
On the arrow of the *Open* button, **History and undo** (`Ctrl+H`) lists what the app already processed, with the date. Choose a video, or the date row for all of that batch: what is going to happen shows below, before you confirm. You can also right-click a processed video: *Undo the processing*.

![History: the processed videos, by date, and what undoing will do](historico.jpg)

- The new file goes to the **trash**, and the original and the subtitles come back from it to where they were.
- When only the tags changed, the old ones go back into the file itself.
- The folders and `.nfo` files the app created are removed, if nothing else needs them.
- **It only works while the original is in the trash**: once emptied, there is nothing to bring back. The app checks first and touches nothing if it cannot go all the way.
- A file with the same name that you told it to *Replace* does not come back.
- It covers videos processed from version 0.6.13 on. The list stays on your computer, with the last 500 videos, and *Clear the history* forgets it without touching the videos.

## The originals are safe
The app creates new files. The original only goes to the **trash** if you check that option, and only after the new one is ready. When only the tags change in an MKV that would be replaced, the app changes the file itself and tells you first (see [[Tracks and languages]]). If the destination already exists, it asks whether to replace or skip it.

Closing the app, closing a tab or clearing the list with unprocessed videos asks for confirmation:

![Warning with the list of what was not processed yet](fechar.jpg)
