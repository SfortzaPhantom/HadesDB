# Global media support

The initial Global 293/303 scan identified 322 USM movies, 41,880 encrypted HCA tracks and 544 ADX tracks flagged as incomplete. The current reader resolves the CRI key, applies the AFS2 subkey for HCA and uses the authored ADX sample count to stop before the footer. On Global 2.23.303 the English and Japanese versions of `story_1041701` each decoded to 960 frames and four 32-second audio streams. These checks cover selected files. See [local setup](../docs/LOCAL.md) and [the CDN workflow](../docs/SERVER.md#media).

## Earlier PC sample


The PC 307/334 manifest lists 302 USM containers under `SofdecAsset`. All 302 were present on 26 December 2026. Their combined size was 5,232,251,008 bytes. The local filenames use the cache key and a .ys extension. The manifest supplies the original .usm names.

| Manifest directory | Movies | Character or outfit ID in the name |
|---|---:|---:|
| story | 67 | 6 |
| activity | 52 | 26 |
| function/draw | 119 | 115 |
| function/dlc | 51 | 51 |
| function/pool | 6 | 5 |
| function/login | 4 | 0 |
| function | 3 | 0 |
| Total | 302 | 203 |

## Metadata

The [reader](../movie_media.py) examines up to 16 KiB at the start of each file. It counts distinct audio track headers and reads the dimensions, VP9 codec identifier, frame rate and frame count from the IVF header of the first video stream. Duration in seconds is the number of frames divided by the frame rate. The total is about 2 hours 45 minutes 34 seconds. Audio tracks may contain effects or silence. The count does not establish a language.

The [tests](../tests/test_movie_media.py) check malformed and missing inputs, character links and all 302 files when the complete PC 307/334 movie collection is present. Run `.venv\Scripts\python.exe -B -m unittest -v tests.test_movie_media` from the project root.

## Character links

Movie names in the draw, DLC, pool and activity directories sometimes include a four-digit character code and an optional two-digit outfit code. For example, `1076_skin02_start` gives outfit 107602. The side story pattern `story_2NNNN0112_X` suggests a character ID in the four positions marked N. Other story numbers identify scenes and are excluded from character matching. These associations are filename-based. A portrait associated with a movie shows the corresponding character or outfit. It is not a frame extracted from the movie.

## MP4 export

The [local converter](../cutscene_export.py) reads a movie from disk with PyAV and FFmpeg. It removes the IVF container headers in VP9 packets delivered by the USM demuxer. It encodes the first video stream as H.264 and each audio track as 48 kHz AAC. Mono tracks remain mono and multichannel tracks use stereo. A failed decode, corrupt frame or mismatch with the declared frame count discards the temporary output. The original USM is available separately.

An alternate local copy can use the exact game name, for example `movies/SofdecAsset/story/story_1010910.mp4` under the project root. The converter also looks under the selected cache root for the same relative path and beside the original `.ys` for a file with the same cache key. In each location it looks for MP4, WebM, MKV, IVF and USM in that order. The original cached USM is the fallback. Refresh the index after adding movies to update the source labels.

The [conversion tests](../tests/test_movie_media.py) build a synthetic one-second USM with VP9 video and stereo ADX silence. All 24 H.264 frames and 48,000 AAC samples decoded after export. The tests also convert a regular MP4, reject a truncated USM and check selection of local copies.

## Installed files

MP4 conversion requires a readable video stream. Both the native FFmpeg VP9 decoder and the independent libvpx VP9 decoder failed with `InvalidDataError` on all 302 movies. The check used PyAV 19.1.0 to read up to 150 video packets from each USM, open the embedded IVF stream in memory and send its packets to each decoder. A synthetic IVF sample decoded all ten frames in the libvpx control test.

| Frames decoded before failure | FFmpeg vp9 | libvpx-vp9 |
|---|---:|---:|
| 0 | 209 | 209 |
| 1–4 | 77 | 77 |
| 5–34 | 13 | 13 |
| 35 or more | 3 | 3 |

The three longest partial results showed a black opening before decoding failed. The cause was not established. Running the new converter against all 302 original PC 307/334 movies reproduced the FFmpeg decoder error for every file. The installed Global client's Windows manifest lists 63,517 entries and no USM movies. A separate local `3.3PV.usm` also failed to decode.
