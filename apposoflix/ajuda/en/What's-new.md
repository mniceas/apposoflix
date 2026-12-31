# What's new in version 0.7.2

Earlier versions, with the packages to download, are in the [GitHub releases](https://github.com/mniceas/apposoflix/releases) (notes in Portuguese). To update without leaving the app: the **Check for updates** button, in the right corner of the top bar (see [[Installation]]).

## In this version
- **Faster sync for films**: to check a subtitle against the speech, the app now listens only to parts spread over the film. In the films measured, it went from 2 to 3 minutes down to about 1. If the parts are not certain, it transcribes everything, as before. See [[Find and sync subtitles]].
- Fixed: measuring the compressed size at the same time as syncing, transcribing or translating slowed both down. The measurement now waits its turn.
- **Tracks shown in full**: when the video list has empty space, it goes to the tracks section. If you drag the divider, your position is kept.

## Translation into English (0.7.1)
- **Translation into English**: with English as your first subtitle language, the app translates subtitles into English from any language, and generates English subtitles from the audio of any video. Everything runs on your computer. See [[Translate and transcribe]].
- **Check your videos** now offers *Generate from audio* and *Translate* when your main language is English.
- **Restarting opens the same folders**: when you change the app language, and after updating from 0.7.1 on, the tabs come back with the folders and files that were open. The choices made in the tracks are not kept.
- *Status* tells when a video only has subtitles in another language that can be translated.
- Fixed: when translating Japanese subtitles, sound descriptions such as "(sad music)" were kept among the lines.

## ApposoFlix in English (0.7.0)
- **ApposoFlix in English**: windows, notices, help and shortcuts. The app follows the system language, and you can choose in *Settings → General → App language*.
- **Languages from your system**: on a new installation, the list of subtitle languages starts with the one of your system, not always with Portuguese. If you already used the app, nothing changes.
- **Installation by address** for Flatpak: the system's store shows the logo and the version number. See [[Installation]].
