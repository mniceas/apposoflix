Folders come out in the layout that Jellyfin, Plex, Emby and Kodi recognize. The examples on this page use Jellyfin.

In *Output of this tab → Save*:

| Option | Result |
|---|---|
| In the same folder | The new file stays next to the original |
| In a new folder | Creates, for example, `Season 1-apposoflix` |
| In another folder… | Recreates the subfolders there |
| **Jellyfin folders** | Builds the complete folder right there, ready to copy |
| **Jellyfin library** | Builds the complete folder straight in the library |

## What the folders look like
```
TV Shows/
  Island Journey (2025) [tmdbid-9001]/
    Season 01/
      Island Journey S01E02.mkv
Movies/
  The Northern Lighthouse (1998) [tmdbid-9002]/
    The Northern Lighthouse (1998).mkv
```

## Which media program?
In *Settings → Folders → Organize for*. With *Automatic*, the app uses the program it finds on this computer (or Jellyfin, if it finds none). Its name shows in the save options. The folders are the same for all of them; only the TMDB number changes:

| Program | TV show | Movie |
|---|---|---|
| Jellyfin and Emby | `[tmdbid-9001]` | `[tmdbid-9002]` |
| Plex | `{tmdb-9001}` | `{tmdb-9002}` |
| Kodi (21 or newer) | no number | `{tmdb=9002}` |
| Other or none | no number | no number |

Changing the program does not rename what already exists: if the title already has a folder with the TMDB number, new episodes go to it.

### What is `[tmdbid-…]`?
It is the number of the title on TMDB. It is not required, but the media program uses it to identify the right title without depending on the name, which avoids confusion with remakes, repeated titles and translated names. It shows in the folder name and in the `.nfo` file (below). Without the TMDB key set, the folder comes out without the number.

### The `.nfo` file
Next to the finished video, the app writes a small file with just the number of the title: `tvshow.nfo` in the show folder, or `Movie.nfo` next to the movie. With it, the media program finds the right title even if the folder name does not help, and downloads the poster and overview by itself. Tested with Jellyfin 12.4; not yet with Kodi, Emby and Plex.

- The title has to be identified on TMDB. An existing `.nfo` is never replaced.
- If the folder is not named after the show (Downloads, for example), `tvshow.nfo` is not written: it would apply to everything in there.
- For videos you are not going to process: right-click → *Write the title code (.nfo)*.
- If the title came out wrong, delete the `.nfo` before fixing it in the media program: it takes precedence over the search.
- To turn it off: *Settings → Folders*.

The poster and overview are not saved because the TMDB terms do not allow storing them.

Avoid renaming the folder once it is in the library: the program may treat it as a new title.

## Libraries
![Libraries in Settings, Folders](pastas.jpg)

The first time you save to the *Jellyfin library*, the app looks for libraries by itself (mounted disks, the Videos folder, folders named like a media server) and shows what it found, with the type of each one: *Use these*, *Change…* (opens *Settings → Folders*) or *Choose a single folder*. Later, *Settings → Folders* is where you change the type, remove or add libraries. With *Library: Automatic*:
1. if the title is already in a library, the video goes there;
2. if it is new, it goes to the one for its type. Anime and Asian dramas are recognized through TMDB: anime is an animated show from Japan, China, Korea or another East Asian country (an animated movie from there goes to Movies); an Asian drama is a show from there that is not animation.

A library of the type *Only when I choose it* never gets anything by itself.

## Wrong name or title?
- *Not this one? Fix…*, below the poster, changes the title.
- The file name and folder of each video can be edited. The option then shows *Customized for this video*; choose another to undo it.

To avoid seeing duplicate subtitles in the player (the one in the video and the one in the file), check *Move the used subtitles to the trash*, next to the process button.
