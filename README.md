# CueBloom

**Turn a YAML storyboard into a narrated portrait video.** CueBloom times the animation to the actual speech, mixes an original soundtrack, and checks the encoded MP4 against the storyboard. It runs on a CPU using Python, Pillow, NumPy and FFmpeg.

The default US English narrator is **Kokoro `af_heart`**. A seeded **procedural score** plays under the voice. For music from a text prompt, choose **ACE-Step 1.5**. All three work offline after setup and allow commercial use under the terms below. They require no API key, payment, account or GPU.

The included **Sprig** film follows a fictional focus app from a waving seedling to a finished garden. Its eleven scenes include five illustrated app screens, a spelled sample code, a token counter, confetti and a handwritten sign-off. All demo imagery is synthetic. [Open the complete storyboard](src/cuebloom/examples/sprig/project.yaml)

<p align="center">
  <img src="src/cuebloom/examples/sprig/seed.png" width="22%" alt="Sprig's illustrated seed picker">
  <img src="src/cuebloom/examples/sprig/timer.png" width="22%" alt="A twenty-five minute focus timer">
  <img src="src/cuebloom/examples/sprig/plant.png" width="22%" alt="The original Sprig guide on the planting screen">
  <img src="src/cuebloom/examples/sprig/garden.png" width="22%" alt="A lemon tree ready to save">
</p>

## Install

Use Python 3.10+ (3.12 recommended), Git, FFmpeg and ffprobe. The FFmpeg build needs libx264, AAC and the audio and detection filters listed by `cuebloom doctor`. On Ubuntu, `sudo apt install ffmpeg pipx git` supplies the command-line tools. On macOS, use `brew install ffmpeg pipx git`. Make sure pipx's binary directory is on PATH.

```sh
pipx install 'git+https://github.com/jagadeeshgajula/cuebloom.git'
cuebloom setup kokoro
cuebloom doctor
```

For a source install, use a virtual environment. On Windows, activate it with `.venv\Scripts\Activate.ps1` in PowerShell.

```sh
git clone https://github.com/jagadeeshgajula/cuebloom.git
cd cuebloom
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
cuebloom setup kokoro
cuebloom doctor
```

The base install includes ONNX Runtime for CPU inference, fonts, the sample project and procedural instruments. Use a 64-bit Python with an ONNX Runtime wheel for your OS. On Windows install FFmpeg with ffprobe on PATH and use `py -3.12 -m venv .venv` to create the environment.

`cuebloom setup kokoro` downloads about 104 MB once from public Hugging Face URLs. It verifies SHA-256 checksums and reuses valid files. Run it again to repair a missing or damaged download. For an offline machine, copy the verified `~/.cache/cuebloom/models` directory or set `CUEBLOOM_MODELS` to its new location. Keep the `kokoro` and optional `acestep` subdirectories. The local audio providers never send your script or prompt to a service. Recorded takes and procedural music work without model files. [Pinned downloads](src/cuebloom/models.py)

## First film

```sh
cuebloom init my-film
cuebloom audition "Meet your new focus buddy!" -o sample.wav
cuebloom render my-film --stills
cuebloom render my-film
cuebloom qa my-film/build/sprig.mp4 --spec my-film
```

Inspect `my-film/build/sprig.stills/` before the full render. Play `my-film/build/sprig.mp4` and open `sprig.sheet.jpg` and `sprig.qa.md` beside it. The automatic report lists the independent transcript and listening review as pending until you supply them. See [Release QA](#release-qa).

Use `cuebloom init my-short --template shorts` for 1080×1920. The `launch` template defaults to 1080×1350. Both support the same scene types.

### Use with an agent

Install the CLI in the environment where the agent runs. Place the bundled skill in a directory named `cuebloom` in your agent's skills path. For agents that discover skills under `~/.agents/skills`, run these commands after installation. [Read the skill](SKILL.md)

```sh
mkdir -p ~/.agents/skills/cuebloom
cuebloom skill > ~/.agents/skills/cuebloom/SKILL.md
```

Give the agent the intended audience, script, source images, target controls and release criteria. A useful first prompt is “Use CueBloom to render the included Sprig example. Check every tap and caption, run QA and tell me which checks still need a reviewer.”

## CLI reference

| Command | Result |
| --- | --- |
| `cuebloom init DIR [--template launch\|shorts]` | Copies a standalone editable example into a new directory. |
| `cuebloom skill` | Prints the installed version of the agent skill to standard output. |
| `cuebloom setup kokoro\|acestep` | Downloads or repairs one local model pack. |
| `cuebloom doctor` | Checks binaries, codecs, filters, fonts and optional packages. Verifies local model checksums and reports setup instructions without downloading. |
| `cuebloom voices [--online --locale en-US]` | Lists the local voices. The explicit online flag queries the optional Edge directory. |
| `cuebloom audition "Hello!" [-o line.wav] [--voice ID] [--rate=+8%] [--pitch=+0Hz]` | Writes normalized WAV and word event JSON. |
| `cuebloom cutout INPUT -o OUTPUT.png [--method auto\|alpha\|border\|birefnet-general]` | Exports a source-sized matte with the original RGB. |
| `cuebloom render PROJECT [-o FILE.mp4] [--voice ID] [--music procedural\|acestep\|off]` | Builds the timeline, audio, video and evidence directory. |
| `cuebloom render PROJECT --stills` | Generates preview PNGs for each scene and press. |
| `cuebloom render PROJECT --frames` | Also saves every intermediate frame as a PNG. Allow several GB for a minute at full size. |
| `cuebloom qa FILE.mp4 [--spec PROJECT] [--media-only]` | Decodes the file, writes a JPEG contact sheet, Markdown and JSON reports, and returns a failing exit status for failed checks. |
| `cuebloom qa FILE.mp4 --release --transcript FILE --listening-score N` | Also requires an independent transcript and listening score. |

Run any command with `--help`. `PROJECT` accepts a directory containing `project.yaml` or a path to YAML or JSON. Asset paths are relative to that file. Default output is `build/<name>.mp4`. Use different `-o` names for variants. `--spec` compares the supplied project to the effective settings including CLI overrides. Put overrides into the spec for a reproducible comparison. QA retains the original soundtrack source in older timelines. It ignores unused prompts for procedural, file and muted music, and the voice name for recorded takes.

## Write a scene spec

The smallest project needs a filename-safe `name` and at least one scene. This example needs no images.

```yaml
version: 1
name: first-bloom
scenes:
  - kind: headline
    eyebrow: ONE SMALL STEP
    title: "Start today."
    say: "Got a minute? Let's make it count!"
  - kind: celebrate
    title: Points earned
    say: "You just earned a hundred points!"
    amount: 100
    at: hundred
  - kind: signature
    title: See you tomorrow.
    signature: Bloom Studio
    say: "Come back tomorrow and keep your streak alive!"
```

Save it as `first.yaml` and run `cuebloom render first.yaml`. The output is `build/first-bloom.mp4`. Unknown keys, invalid dimensions, missing scene fields, conflicting times and impossible camera positions produce errors. The typed schema is in [spec.py](src/cuebloom/spec.py).

### Scene fields

Each entry has a `kind`, short `title` and one `say` line. Voice duration controls the shot. Optional fields include `transition` (`fade`, `slide`, `cut`), entrance `curve`, `gap` in seconds after this line, explicit `chunks`, a recorded `take` and an alphanumeric `code`. For numeric-only codes, quote the YAML string to preserve leading zeroes.

| Kind | Additional controls | Composition |
| --- | --- | --- |
| `guide` | Project `avatar` required, optional `eyebrow` | Hero avatar, large title, small label. The same image moves to the top-middle guide position on the next walkthrough. |
| `headline` | Optional `eyebrow`, `art` or `code` | Large text over a sweeping dial, a cutout illustration above one or two lines, or a typed code plate. Use `\n` in a double-quoted title for a line break. |
| `phone` | `step`, `image`, optional `camera`, `taps` and `guide` | Numbered pill, rounded phone, source-space camera and timed ripples. |
| `celebrate` | `amount`, `at`, `count_seconds` (default 1.25) | Counter starts on the trigger and confetti travels behind the foreground. |
| `signature` | `signature` | Animated script lettering, an underline flourish and a resolving chime. |

A numeric `at` is in seconds from that scene's narration start. In taps and celebrations a string resolves to the first matching spoken word. Use seconds for repeated words. Place a literal `{code}` inside `say` to speak one character at a time. For example, `say: "Use {code}!"` and `code: EXAMPLE123` produce “Use E X A M P L E 1 2 3!” with a separate caption event for each character.

### Design, timing and export defaults

Sections can be omitted or overridden field by field. Coordinates use a 1080-wide design canvas, with proportional output scaling. Choose even dimensions from 4:5 through 9:16 and 12–60 fps. The sample overrides the navy plate with a forest image, a lime accent and a larger screenshot window.

```yaml
video: {width: 1080, height: 1350, fps: 30, crf: 17, preset: medium, aac_kbps: 192}
seed: 11
theme:
  background: "#0B1026"
  accent: "#FFC93C"
  orbs: ["#FF9933", "#FFFFFF", "#138808"]
  particles: 64
  confetti: 280
motion:
  enter: ease_out_back
  enter_seconds: 0.55
  guide: ease_in_out_cubic
  guide_seconds: 0.75
  camera: ease_in_out_cubic
  transition_seconds: 0.38
```

Set `theme.backdrop` to an image path for a full-bleed plate. Three soft light fields move behind the foreground. Curves include `linear`, `ease_out_cubic`, `ease_in_out_cubic`, `ease_out_back` (s = 1.4) and `ease_out_elastic`. Transitions fit into the actual inter-line gap. Set a scene's `gap` to zero for an immediate cut to the next beat.

### Speech and captions

```yaml
voice:
  provider: kokoro
  name: af_heart
  rate: "+8%"
  pitch: "+0Hz"
  volume: "+0%"
  fade_ms: 30
  lead: 0.28
  gap: 0.35
  tail: 1.6
  lufs: -16
  peak: -2
  lra: 11
captions:
  enabled: true
  max_words: 2
  size: 74
  stroke: 6
  active_scale: 1.06
  color: "#FFFFFF"
  active: "#FFC93C"
  bottom: 110
```

**Kokoro.** Run `cuebloom voices` and try `cuebloom audition "Here's the fun part!" --voice af_sarah -o sarah.wav`. Select the same ID in YAML or with `cuebloom render my-film --voice af_sarah`. The four local voices speak US English. Adjust `rate` between `-50%` and `+100%`. Leave pitch and volume at zero. Use short sentences, punctuation and plain English. Write numbers as words, since digits are read individually. Use `{code}` for letter names and deliberate pauses. Audition names, acronyms and homographs in context. The lightweight pronunciation dictionary chooses a default reading for words like “read”.

CueBloom looks up each word in Misaki, uses its small neural fallback for unknown words and synthesizes each line locally. The timestamped Kokoro export returns 24 kHz speech and predicted phoneme durations at 40 frames per second. CueBloom maps those durations back to the script, including time for spaces and punctuation, and splits long lines at word boundaries. The resulting events drive captions, taps and rewards. They are model estimates. Review the actual audio for pronunciation and sync.

**Older Edge projects.** A Microsoft ID such as `en-US-AvaNeural` still selects Edge if the provider is omitted. To migrate, change the provider and name together as above and set pitch and volume to zero. For a single render, `--voice af_heart` resets Edge pitch and volume to neutral and keeps the speaking rate. To keep Microsoft synthesis, install `python -m pip install '.[edge]'` from the checkout or `pipx inject cuebloom 'edge-tts>=7.2.3,<8'`. Edge sends each uncached line online and supplies WordBoundary events. Local synthesis failures never switch to Edge automatically.

FFmpeg applies 30 ms fades at both ends of each take, resamples to 48 kHz, and uses `loudnorm=I=-16:TP=-2.0:LRA=11:linear=false`. Short takes repeat internally to fill the three-second loudness analysis window. CueBloom keeps only the original duration and inserts sample-counted gaps after processing.

Captions use uppercase DejaVu Sans Bold with a black stroke, shadow and an enlarged gold active word. Boundaries start each highlight. Punctuation and the two-word cap split phrases. Override grouping with `chunks: [1, 2, 2]` for a five-word line. Counts must match the word events. The final group stays visible through the decoded audio duration, even when the last boundary ends much earlier. To use another font, set `captions.font` to a local TrueType file. Check glyph coverage on new languages. The included display typography and word matching are designed primarily for space-separated text.

**Recorded speech.** Set `voice.provider: recorded` and give each scene a `take` such as `audio/intro.wav`. Supply `audio/intro.json` beside it with a list of word timings in seconds relative to the untrimmed take. This path runs offline. Fit the timings to the recording and check them by ear.

```json
[{"text":"Hello","start":0.1,"end":0.45},{"text":"there","start":0.48,"end":0.91}]
```

### Avatar fidelity

```yaml
avatar:
  image: sprig.png
  method: auto
  face: [344, 411, 335, 159]
```

`face` is an optional interior rectangle in original pixels, expressed as `[left, top, width, height]` after EXIF orientation. Keep it inside the face. Without a rectangle the RGB comparison covers the entire image. `auto` prefers existing alpha, then optional BiRefNet, then a border-connected key with a feathered edge for a uniform backdrop. A busy backdrop needs a transparent input or the cutout extra.

```sh
# From a checkout with an active virtual environment
python -m pip install '.[cutout]'
cuebloom cutout original.png -o guide.png --method birefnet-general
```

BiRefNet downloads its model on first use. The session uses `birefnet-general`, `only_mask=True` and `alpha_matting=False`. Original RGB is preserved, including fine edge colour. Store the transparent result and select `method: alpha` to reuse it. The matte is cropped only for composition. All resizing preserves the original aspect ratio.

### Phone, camera and taps

```yaml
phone:
  card: [220, 110, 640, 1180]
  screen: [232, 118, 616, 1164]
  radius: 54
  layout: fit
scenes:
  - kind: phone
    step: 1
    title: Plant your tree
    say: "Now, tap Plant to start your focus session."
    image: plant.png
    camera:
      - {at: 0, center: [540, 1000], zoom: 1}
      - {at: 0.85, center: [557, 1030], zoom: 1.09}
    taps:
      - {at: Plant, point: [824, 1535], radius: 48}
```

The card and screen rectangles above are the **native design geometry**. On a 1350 px canvas the native card bottom is y=1290 and captions end at y=1240. CueBloom reserves dedicated lanes and adapts the card. `fit` scales the whole card uniformly. `window` keeps the card wide and crops its internal viewport vertically. With captions and guide disabled the default card fits at native size.

Use an original, high-resolution screenshot. Read `center` and `point` from its pixels, with the origin at top left. One transform maps the center crop, zoom and pan to the screen and maps the tap to the same location. Keyframes must advance in time. The sampler clamps at source edges and rejects upscaling over 1.5× or a press outside the visible screen. A marker on the wrong button can still pass a geometric test. Review the tap previews at phone scale.

### Music, effects and mastering

```yaml
music:
  source: procedural
  bpm: 130
  level_db: -21.5
  effects_db: -2
  percussion: true
  crossfade: 2
  duck: {threshold: 0.02, ratio: 8, attack: 20, release: 350, mix: 0.9, makeup: 1}
```

The original stereo arrangement uses a seeded eight-bar progression, FM plucks, bass, pads, a bridge, kick, hats, tambourine and claps. Timed effects include whooshes, pops, code ticks, reward sparkles and a closing chime. `level_db` is the bed RMS target before ducking. `effects_db` is the gain applied to the effects bus. FFmpeg sidechains the bed against narration. Attack and release are in milliseconds. The master uses two-pass `loudnorm` with measured values, `linear=true`, I=−14, TP=−1.5 and LRA=11. QA measures the actual AAC stream after encoding.

For a licensed music bed, use `music: {source: file, file: bed.wav, percussion: false}`. File and generated clips loop via a two-second equal-power crossfade, capped at half the clip length. Use `source: "off"` to mute the bed while retaining timed effects.

#### Optional AI music with ACE-Step 1.5

For a prompt-driven instrumental, install Git, CMake and a C++17 compiler. On Ubuntu use `sudo apt install git cmake build-essential`. On macOS use the Xcode command line tools and Homebrew CMake. On Windows use Visual Studio Build Tools with Desktop development with C++ and run CMake from a developer shell. The following builds just the synthesizer at the tested revision. Keep its build directory and libraries together. [acestep.cpp build options](https://github.com/ServeurpersoCom/acestep.cpp)

```sh
git clone https://github.com/ServeurpersoCom/acestep.cpp.git
git -C acestep.cpp checkout dea01b490beb0a58dfd6d4b8d37bfb8392236176
git -C acestep.cpp submodule update --init --recursive
cmake -S acestep.cpp -B acestep.cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build acestep.cpp/build --config Release --target ace-synth --parallel 4
export CUEBLOOM_ACE_SYNTH="$PWD/acestep.cpp/build/ace-synth"
cuebloom setup acestep
cuebloom doctor
cuebloom render my-film --music acestep -o my-film/build/ai.mp4
```

Alternatively, put `ace-synth` on PATH. With Visual Studio's default generator, replace the export in PowerShell with `$env:CUEBLOOM_ACE_SYNTH = "$PWD\acestep.cpp\build\Release\ace-synth.exe"`. The download is 3.67 GB for the Turbo Q8 model, Qwen3 text encoder and VAE. CueBloom runs local inference directly, without the separate lyrics model, server or PyTorch. CPU works. Upstream also supports GPU builds including CUDA, Vulkan and Metal.

```yaml
music:
  source: acestep
  prompt: "Gentle upbeat instrumental, muted electric piano, warm bass, room for narration"
  bpm: 112
  percussion: false
seed: 11
```

CueBloom requests an instrumental in 4/4 at the rounded BPM. It generates 10–60 seconds based on the timeline, trims near-silent padding and crossfades short clips to fit. Additional drums default to off for ACE-Step. Listen for stray vocals, early endings, loop seams and tempo drift. Change `seed` or `prompt` to generate a different take. If setup is unavailable, use `--music procedural` for the built-in score.

Old `source: musicgen` projects and `--music musicgen` select procedural music with a warning. Change the source to `acestep` to use the prompt. The former `tokens`, `guidance`, `temperature` and `top_k` fields are accepted for compatibility and ignored.

## Audio choices and licences

The comparisons below use public model cards, local CPU trials and model-based listening reviews. Sizes are approximate downloads, excluding runtimes. The two setup commands fetch the selected weights and voices from public repositories without authentication, separately from the CueBloom package.

### Speech

The original team rated Ava about 7–8/10 and found several earlier Kokoro voices mechanical. Of the local voices sampled for this version, **af_heart** came closest to Ava's bright, conversational tone. It has a different voice identity, less consistent phrasing on very short lines and occasional name or acronym errors. The timestamped export supplies the phone durations missing from the original experiment. `af_bella` sounded more rigid and `af_sarah` calmer. `am_michael` is a male alternative.

| Option | Quality, access and cost on device | Code | Models, voice files and redistribution |
| --- | --- | --- | --- |
| Kokoro v1.0 82M | Free public ONNX downloads, ~104 MB including pronunciation data and four US voices. Offline CPU. Upstream lists 54 voices across eight languages. This integration uses US English only. | CueBloom adapter and ONNX Runtime MIT. Upstream Kokoro and Misaki Apache-2.0. | Apache-2.0 for the timestamped model, voice vectors and Misaki dictionary/G2P export, including commercial use and redistribution. [Model and voices](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped) · [Voice list](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) · [Pronunciation files](https://huggingface.co/nekwo/misaki-en-us-g2p-onnx) |
| Piper | Free offline CPU engine, `pip install piper-tts` plus ONNX and JSON per voice. The public catalogue listed 192 models across 64 locales. Tested `en_US-hifi_tts_92-medium` (~63 MB) was fast but choppier, with mistakes on “seed”, the brand and code. | Current engine GPL-3.0-or-later, commercial use allowed with copyleft obligations on distribution. | Rights vary by voice and training chain. This voice was trained from scratch on NVIDIA Hi-Fi TTS (CC BY 4.0, attribution). Piper grants no blanket voice licence. Check each card and carry it when redistributing. [Catalogue](https://huggingface.co/rhasspy/piper-voices/blob/main/voices.json) · [Card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/hifi_tts_92/medium/MODEL_CARD) · [Piper licensing](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) · [Training chains](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md) |
| KittenTTS Nano 0.8 | Eight English voices, ~60 MB ONNX and voice archive, free public downloads and offline CPU. Clear but slower delivery in the sample. The tested path supplied no word events. | Apache-2.0 engine. Common phonemization paths also use GPL eSpeak NG. | Model and voice archive published under Apache-2.0. Commercial use and redistribution allowed. Newer Pico offers smaller 4–8 MB language models and eight languages. [Code](https://github.com/KittenML/KittenTTS) · [Nano](https://huggingface.co/KittenML/kitten-tts-nano-0.8) · [Pico](https://huggingface.co/KittenML/kitten-tts-2-pico) |
| Supertonic 3 | Public offline ONNX files (~398 MB), ten voice styles, 31 languages. Designed for fast on-device synthesis. Desk review only. | MIT sample code. | OpenRAIL-M allows commercial use subject to use restrictions. Redistribution requires passing on its terms and restrictions. [Model and licence](https://huggingface.co/Supertone/supertonic-3) |
| eSpeak NG | Free offline CPU synthesizer available from OS packages. A few MB for the core program and speech data. Fast, intelligible formant speech in over 100 languages and accents, with a more robotic sound than Ava. Desk review of speech output. | GPL-3.0-or-later. | Built-in voice rules and dictionaries ship with the GPL project. No neural weights. Commercial use allowed, redistribution subject to GPL obligations including source availability. [Engine and licence](https://github.com/espeak-ng/espeak-ng#license-information) |
| Microsoft Ava via Edge | Small client, no local model, many online locales. Fluent and expressive with word events. Requires service availability and sends uncached text to Microsoft. | `edge-tts` LGPLv3, SRT module MIT. | Proprietary service. No downloadable Ava weights or redistribution grant from the client licence. [Client](https://github.com/rany2/edge-tts/blob/master/LICENSE) |

In a three-line CPU trial on Linux (eight vCPUs, models already loaded), Kokoro synthesized 10.9 s of audio in 3.6 s, Piper 10.1 s in 0.43 s and Kitten Nano 16.8 s in 1.27 s. These were short Sprig scripts, including the spelled code, with different voice pacing and front ends. They measure local inference, excluding setup and video encoding. Timing estimates and speech quality vary with the text.

### Music

| Option | Quality, setup and speed | Code | Weights and redistribution |
| --- | --- | --- | --- |
| Procedural (default) | Offline NumPy score, no samples or downloads. ~0.8 s for the 51.5 s demo on CPU. Precise tempo and repeatable results, with a narrower palette than MusicGen. | CueBloom MIT. | No weights. The original instruments and demo can be used commercially. |
| ACE-Step 1.5 Turbo | Free public GGUF files and local `ace-synth` (~3.67 GB). A 15 s test took 42 s on CPU. More variety and longer arrangements than the old six-second MusicGen loop. Prompt adherence and endings vary. | ACE-Step and acestep.cpp MIT. | ACE-Step model and GGUF pack marked MIT. Underlying Qwen3 embedding model Apache-2.0. Commercial use and redistribution allowed with their notices. [ACE-Step](https://huggingface.co/ACE-Step/Ace-Step1.5) · [GGUF](https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF) · [Qwen](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) |
| MusicGen Small | Public download, ~2.36 GB Transformers weights plus PyTorch. Local CPU sampling is slow, GPU helps. The previous 300-token preset produced 5.94 s of textured audio to loop. | AudioCraft MIT, Transformers Apache-2.0. | CC BY-NC 4.0 weights restrict use and redistribution to noncommercial purposes with attribution. [Model card](https://huggingface.co/facebook/musicgen-small) |
| Stable Audio Open Small | Gated download with terms acceptance. ~1.68 GB weights, local GPU or optimized mobile CPU path. Designed for short loops and effects up to 11 s. Desk review only. | stable-audio-tools MIT. | Stability Community License. Commercial registration, redistribution conditions and a $1M annual revenue threshold make paid enterprise terms possible. [Model](https://huggingface.co/stabilityai/stable-audio-open-small) · [Terms](https://stability.ai/license) |

The full 51.5 s Sprig example took 1 min 17 s with procedural music and 3 min 43 s with ACE-Step on an eight-vCPU Linux host with 31 GiB RAM. Both renders started with empty audio caches and ran concurrently, including local Kokoro synthesis and 1080×1350 video encoding. The generated track had a synth melody, bass and electronic drums. Its 52 s file contained about 43 s of music, which CueBloom trimmed and looped to cover the ending. The procedural score avoids that variation and the optional model download.

For redistribution, retain MIT copyright and permission notices. For Apache-2.0 files, include the licence, retain required notices and attribution, mark modifications and preserve applicable NOTICE contents. Review generated audio for originality before publishing. [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) · [ONNX Runtime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) · [ACE-Step guidance](https://github.com/ACE-Step/ACE-Step-1.5#-license--disclaimer)

## Release QA

```yaml
qa:
  lufs: -14
  tolerance: 0.5
  peak: -1.5
  lra: 11
  voice_margin_db: 12
  margin: 40
  face_diff: 2
  listening: 7
  freeze_seconds: 0.75
```

1. **Decode the actual movie.** FFprobe checks dimensions, frame rate, frame count and duration. Check H.264/yuv420p, faststart atom order, AAC-LC stereo at 48 kHz, stream start and duration differences, integrated loudness and true peak. FFmpeg runs blackdetect, blackframe and freezedetect over the full stream before sampling frames for the contact sheet.
2. **Compare the render data.** Check the movie and retained-file hashes, line offsets, spoken word events, caption windows, every frame's highlighted word and pre-clip boxes, tap visibility, and the original avatar against its unscaled matte. Require a 40 px design inset for content and no caption intersection. Background light, sparkles, shadows and confetti are decorative. With a face rectangle, require ≥95% opaque coverage and a maximum RGB difference of 2/255.
3. **Check the mix.** Cross-correlate the decoded narration at zero lag with the voice stem. Measure voice-to-ducked-music RMS separation in 50 ms windows above −40 dBFS, across the film and on each voiced line. Require at least 12 dB. The post-encode limits are −14 ±0.5 LUFS and ≤−1.5 dBTP.
4. **Listen and inspect.** Have a listener or audio reviewer transcribe the final encode independently, including every code character. Use plain text, preserve contractions and spell numbers as spoken. Review articulation, breathing room, ducking, distortion and the last chime. Rate the mix from 0–10. Inspect every cut, first and last frames, text size and tap placement. Only use a score that came from a real review.

```sh
# Save the independent transcription to heard.txt, then enter the actual rating.
read -r SCORE
cuebloom qa my-film/build/sprig.mp4 --spec my-film --release \
  --transcript heard.txt --listening-score "$SCORE"
```

Release QA fails if either review input is missing, the normalized transcript differs word for word, or the score is below 7. Capitalization, punctuation and hyphenation are normalized. Code characters may be contiguous or space-separated. Automated QA compares the timing provider’s transcript, so an independent transcription is essential for catching mispronunciations. `--media-only` checks external files without using a timeline. Use `--spec` for custom video and audio targets. The CLI returns 0 on success, 1 on QA or dependency failure, and 2 on invalid input or rendering errors.

## How it works

| Stage | Module | Output |
| --- | --- | --- |
| Load and validate | `spec`, `cli` | Typed project with resolved defaults |
| Narrate and schedule | `speech`, `kokoro`, `models`, `captions`, `timeline` | 48 kHz voice stem and sample-timed `timeline.json` |
| Prepare images | `cutout`, `phone` | Alpha-only matte and a source-pixel camera |
| Score and master | `music`, `acestep`, `effects`, `audio` | Ducking, retained stems and a temporary stereo master |
| Draw and encode | `animation`, `background`, `graphics`, `easing`, `render` | Frame-by-frame Pillow RGB24 piped to libx264, CRF 17 medium, yuv420p, faststart, AAC-LC 192 kbps stereo |
| Verify | `media`, `qa` | FFmpeg measurements, per-frame checks, review sheet and reports |

`build/<name>.cuebloom/` contains the timeline, layout JSONL, source avatar, matte, narration and ducked music. Keep it beside the MP4 for full review. `build/.cuebloom-cache/` keeps speech takes with their timings and generated ACE-Step clips. Delete it to force new synthesis. The renderer uses a seed, frame number and compiled timeline so previews can be evaluated directly. New service responses, model samples and codec versions can change the result. Completed outputs replace the prior render only after successful encoding.

Keep local projects, recordings, private screenshots, codes, caches and output folders outside the public source tree. Distribute the approved MP4 separately.

## Contributing

```sh
python -m pip install -e '.[dev]'
ruff check src tests
ruff format --check src tests
pytest -q
python -m build
```

The suite runs offline after installation. It exercises both layouts, synthetic media, a complete recorded-provider render, invalid specs, deliberate audio and video failures, and CLI exit codes. Include a small reproducible storyboard and a regression test for timing or compositing changes. Use synthetic fixtures.

## License

CueBloom code and the included synthetic demo assets are released under the [MIT License](LICENSE). The bundled fonts retain their upstream licenses. [DejaVu](src/cuebloom/fonts/DejaVu-LICENSE.txt) · [DM Sans](src/cuebloom/fonts/DMSans-OFL.txt) · [Caveat](src/cuebloom/fonts/Caveat-OFL.txt)

Third-party services, tools, model weights and user-supplied material retain their own terms.
