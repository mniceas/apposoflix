Everything runs **on your computer**: the audio and the subtitles are not sent to any service.

The commands are in the right-click menu of the videos:

![Right-click menu](menu.jpg)

| The video has | Use |
|---|---|
| Subtitles in another language | *Translate subtitles into English* |
| No subtitles | *Generate English subtitles from the audio* (transcribes and, if needed, translates) |
| No subtitles, and you want them in the spoken language | *Generate subtitles from the audio, in the spoken language* |
| Only an image subtitle (PGS, from Blu-ray) in another language | *Translate*: the text is read first with Tesseract |
| An image subtitle in your language | *Turn image subtitles into text (SRT)* |

The translation is written in **your main language** (the first one in *Settings → Languages and subtitles*) if it is English or Brazilian Portuguese, the two it was tested with. The commands follow it: with Portuguese first, the menu says *Translate subtitles into Portuguese*. If the audio is already in English, the transcription is your subtitle and nothing is translated.

## Turning image subtitles into text
Blu-ray subtitles (PGS) are **images**, not text: they cannot be edited, do not fit in MP4 and some devices do not show them. Right-click the subtitle, or the videos in the list, and choose **Turn into text (SRT)**.

- The new subtitle joins as a track, with the same timing and in place of the image one, which is unchecked. Nothing changes in the video until you process.
- It takes a few seconds per movie (about 900 lines in 4 to 14 s) and runs on your computer.
- It reads Portuguese, English, Spanish, French, German and Italian. If a language is missing, the app offers a 14 MB download, which you can remove whenever you want in *Settings → Translation and transcription → Optional extras*.
- It may get a letter wrong here and there, mostly in italics: check the lines (📄).

DVD subtitles (VobSub) cannot be read yet.

## Other languages: Japanese, Chinese, Korean, Hindi…
Transcription understands dozens of languages. Before transcribing, the app **listens to the audio** to find out the spoken language (see [[Tracks and languages]]). That way a sung opening or a passage in another language does not fool the model.

Into English, every language goes straight, in about 2 min per episode. A subtitle made by people gives a better result than the transcription, so if the video has one in any language, the app offers to translate that one.

Into Portuguese, Japanese, Chinese, Korean, Hindi, Arabic, Russian and similar languages **go through English** first. Measured on anime with the official Brazilian subtitle, this made the translation much more faithful (Japanese from 32.6 to 37.8 points; Chinese from 28.8 to 35.1). It takes twice as long (about 3 min per episode). Spanish, French and Italian, close to Portuguese, go straight.

**Hindi:** there is an optional model (1.1 GB) that hears Hindi and writes in English. Measured on two parts of a movie with the official Brazilian subtitle, it went from 31 to 48 and from 28 to 44 points. Install and remove it in *Settings → Translation and transcription → Optional extras*. It is only used in *Generate English subtitles from the audio* (or Portuguese, if that is your main language). For Japanese, Chinese and Korean the result tied with the regular model, so the app does not use it there.

## Names in the show
If other episodes in the same folder already have a good Portuguese subtitle, the app takes from it the **names of characters, places and terms** and gives them to the translator, which then writes them the same way. Measured on a Chinese animation: correct names went from 6 to 10 out of 11. The rest of the sentence does not change. Only complete text subtitles count, not made by the app itself and not looking machine translated; the episode being translated is never included. Nothing comes from the internet.

## Translation models
![Translation model in the settings](traducao.jpg)

**The recommended one is enough**, `translategemma:4b`, the lightest. The others are behind *Show other models*, and none is installed unless you ask.

| Model | Size | Time per episode* |
|---|---|---|
| `translategemma:4b` (recommended) | 3.3 GB | ~2 min |
| `translategemma:12b` | 8.1 GB | ~12 min |

\* Measured on an RX 7600 with 8 GB, with no other program using the card. Transcribing a 45 min episode took about 1 min on the same card; on the processor alone it takes much longer.

## Meanwhile
The tab stays free: you can adjust tracks and process other videos. The translation has its own queue, progress and *Stop*. Videos still waiting for their subtitle are left for later.

**Game open?** Before using the graphics card or compressing, the app sees whether the card (AMD) or the processor is already busy and asks whether to continue. If you wait, it starts by itself when it is free.

> This is machine translation. It gets names, gender and expressions wrong: check before keeping it.
