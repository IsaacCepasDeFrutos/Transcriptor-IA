# Third-party runtime notices

The application bundles FFmpeg 7.0.2, built from the official source archive
with GPL, version-3, nonfree, network, and autodetected external components
disabled. The exact build flags are documented in `packaging/build_ffmpeg.sh`.
The corresponding `ffmpeg-7.0.2.tar.xz` source archive and its LGPL license are
included beside the application executable.

FFmpeg is a separate executable invoked by the application. See the
[FFmpeg legal notices](https://ffmpeg.org/legal.html) and the
[FFmpeg source archive](https://ffmpeg.org/releases/ffmpeg-7.0.2.tar.xz).

The Whisper model weights are not bundled. The selected model is downloaded
the first time it is used and cached in the user's Transcriptor IA data folder.

Text correction uses Qwen2.5-Instruct model weights (0.5B, 1.5B or 7B),
downloaded separately from Hugging Face. These model releases are distributed
under the Apache License 2.0; each download includes its LICENSE file.
See https://huggingface.co/Qwen for the original model and license information.
