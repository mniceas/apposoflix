## MKV or MP4?
**MKV accepts everything** and is the default. Use MP4 only if your device requires it:

| | MKV | MP4 |
|---|---|---|
| SRT subtitles | yes | yes, as plain text |
| ASS subtitles (colors and positions) | yes | loses the style |
| Image subtitles (PGS, VobSub) | yes | left out; PGS can become text |
| Attached fonts | yes | left out |
| TrueHD audio and some DTS | yes | may not work |

The app warns you, per video, before starting.

## Compressing the video (AV1)
By default **nothing is re-encoded**: the app only rebuilds the file, fast and without loss. The audio is never re-encoded.

To save space, choose a level in *Compress video*:

| With | Advantage | Drawback |
|---|---|---|
| Processor | Better quality for the size | Slow |
| Graphics card | About 10× faster | Slightly lower quality |

**How big will it be?** When you choose a level, the app compresses up to 40 short clips of the video, without saving anything, and shows the size below the options, with the margin. It takes from a few seconds to about 2 minutes, in the background, and the number gets more accurate as it goes. For a 4K movie on the processor the margin is larger, because fewer clips fit in that time. For a season, the clips come from up to 8 episodes. In tests against whole compressed videos, the error was 3 to 16%. Changing the level measures again; going back to one already measured is instant.

**How long does it take?** It shows next to the size, and the bar at the bottom shows how much is left from the start. A 4K movie on the processor takes hours; an open game makes it slower. After the first compressed video, the estimate uses how long it took on your computer. If you process before the app measures, it measures a few clips at the end; for that, the original video has to stay in the folder.

The gain varies a lot from video to video, and re-encoding always loses a little quality: test one episode before doing the season. If it would save almost nothing, the app tells you.

**HDR**: regular HDR is kept. HDR10+ is lost in the compression; without compressing, everything stays.

**Dolby Vision**: compressing with the *Processor*, it stays in profile 8 videos with HDR10, the most common type in streaming movies. With the *Graphics card*, it is lost and regular HDR remains. In AV1 it becomes profile 10, which not every TV recognizes: compress a clip or an episode and see whether the *Dolby Vision* notice shows up before deleting the original. Profile 5 cannot be compressed, because the colors would come out wrong.

**AV1 faster** uses the same level as balanced, on the processor, in about 2/3 of the time. Measured on 7 1080p videos, the file came out 7 to 28% larger and with slightly lower quality. Use it when speed matters more than space. On the graphics card, it is the same as balanced.

On AMD cards, video made by the card may have 2 black lines at the bottom. Also check that your TV or device plays AV1.
