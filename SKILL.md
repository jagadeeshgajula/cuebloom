---
name: cuebloom
description: Turn a launch script, avatar and screenshots into a narrated portrait MP4 with animated captions, music, and delivery QA.
triggers:
  - create a product launch video
  - animate a screenshot walkthrough
  - make a narrated Short or portrait promo
  - check a CueBloom render
---

# CueBloom

Use this skill for voice-led portrait motion graphics. The Python console program renders the frames and audio. The scene spec, source assets and a fresh render are the working deliverables.

## Collect the brief

Get the audience, platform, aspect ratio, language, pronunciation, approved claims, exact on-screen copy, call to action, signature and target runtime. Gather the original character image, an interior face rectangle, screenshots at native resolution, and the intended control for every tap. Confirm that the user has permission to use these inputs. Keep private media and codes in a separate local project. Use synthetic examples for any public sample.

Ask for essential missing material. When a user wants an original demo, start from the bundled fictional Sprig project. For a missing screenshot, make an approved illustration of the UI and label any simulated results accurately. Never represent a generated screen as a capture of a live product.

## Get a working install

Use Python 3.12 with FFmpeg and ffprobe on PATH. A standard install requires no GPU or model weights.

```sh
pipx install 'git+https://github.com/jagadeeshgajula/cuebloom.git'
cuebloom doctor
cuebloom voices
cuebloom init launch
```

For a local checkout, use a virtual environment and `python -m pip install .`. Switch to `cuebloom init launch --template shorts` for 9:16. The default is 1080×1350, 30 fps. Use a new destination. Read the generated `project.yaml` before editing it. Paths resolve beside that file.

## Build the story

1. Write one short, speakable `say` line and a concise `title` per scene. Open with the outcome. Use a `guide` for the hero reveal, a `headline` for a key benefit, numbered `phone` beats for actions, `celebrate` for a reward and `signature` for the close. Each scene length follows the actual audio. Keep one action per phone beat.
2. Use `cuebloom audition "Here's the fun part!" -o test.wav` to check expression. Start with Edge `en-US-AvaNeural`, rate `+8%`, pitch `+0Hz`, volume `+0%`. This is synthetic speech, typically judged about 7–8/10 in the original audition. Try `en-US-AriaNeural` as runner-up. Direct rhythm with exclamations, commas and ellipses. Avoid SSML and pitch shifting. Put a literal `{code}` in the line and `code: EXAMPLE123` in the scene. The program inserts spaces between characters. Commas make spelled codes sound disjointed.
3. Edge sends the text over the network once per uncached line and supplies WordBoundary events. For an offline production use `voice.provider: recorded` with a local `take` and sibling word-timing JSON per scene. Validate timings against the exact recording. Preserve leading silence. Keep the final chunk through the decoded line duration, including long tails. Audition ambiguous digits twice.
4. Give `avatar.face` as [left, top, width, height] in source pixels, inside the face. Use a transparent PNG, `method: birefnet-general` with the cutout extra, or `border` on a uniform background. BiRefNet runs with alpha matting off. Only alpha may change. Check edges over both dark and light plates. Preserve aspect ratio throughout the move to the top-middle guide.
5. Supply phone `image`, `step`, optional `camera` keyframes and `taps` with `point: [x, y]`. Read the target from the original screenshot. A numeric `at` is seconds from that line's start. A word matches its first spoken boundary. Keep the intended control in view before, during and after the press. Use the native 640×1180 card at (220,110), radius 54, with the 616×1164 viewport at (232,118) as design geometry. The renderer resizes or crops the viewport to clear the guide and caption lanes. Choose `phone.layout: window` for larger details. Check edges and type at phone scale.
6. Keep captions high contrast. Defaults are at most two uppercase words, DejaVu Sans Bold 74, white, 6 px black stroke, active gold #FFC93C at 1.06×, bottom inset 110. Group phrases with `chunks` when needed. Counts must cover every word. Protect the full card, avatar, code and signature. Reserve 40 design pixels on all edges for content. The base plate is #0B1026 with blurred tricolour orbs. Use the named curves `ease_out_cubic`, `ease_in_out_cubic`, `ease_out_back` (1.4 overshoot parameter) and `ease_out_elastic` deliberately.
7. Mix voice first. Lines fade 30 ms at each end, resample to 48 kHz and use `loudnorm=I=-16:TP=-2:LRA=11:linear=false` with 0.35 s gaps. Start with the procedural 130 BPM score and timed pops, whooshes, reward sparkles and final chime. The sidechain uses threshold 0.02, ratio 8, attack 20 ms, release 350 ms, mix 0.9 and makeup 1. Master with two-pass linear loudnorm at −14 LUFS, −1.5 dBTP, LRA 11. Keep the bed at least 12 dB below voiced windows.
8. For optional MusicGen use the musicgen extra and `--music musicgen`. The CPU float32 model is `facebook/musicgen-small`, guidance 3.0, temperature 1.0, top_k 250, sampled 300 tokens (about 6 seconds at 50 Hz, use 750 for about 15 seconds). The kick, hats, tambourine and claps run at 130 BPM. Review the loop and adjust BPM to the take. External music loops with a 2-second equal-power crossfade. Review model and music rights for the intended use.

The built-in MusicGen prompt is “energetic upbeat modern electronic pop, tech product launch, punchy four-on-the-floor drums, claps, bright synth chords, driving bass, uplifting and exciting, 124 bpm, instrumental, no vocals”.

The audition behind this preset preferred Ava over Edge Sonia, Neerja, Emma, Ana and Jenny, with Aria closest. The same team passed over gTTS and Kokoro af_bella, af_sky and af_nicole for this production. They found the 82M-parameter, 24 kHz Kokoro voices too mechanical for this script and needed native word events. Evaluate each new language on its own merits.

## Render and iterate

```sh
cuebloom render launch --stills
cuebloom render launch
cuebloom qa launch/build/sprig.mp4 --spec launch
```

Substitute the actual project name for `sprig`. Inspect the preview PNGs and tap coordinates before the full encode. The movie uses Pillow and NumPy frames piped as RGB24 to FFmpeg, H.264 CRF 17 medium, yuv420p, faststart, AAC-LC 192 kbps stereo at 48 kHz. Keep the adjacent `.cuebloom` directory locally. It includes the source character and stems. Use `--frames` only when full PNG inspection is needed.

## Release gate

- Read the QA report and contact sheet. Inspect first and last frames, transitions, every press, code letters, confetti and the signature. Confirm that foreground elements stay clear of the frame edges and the guide never masks the action. Check at normal size and phone size.
- Require the exact resolution, fps and frame count, synchronized audio, zero black or frozen events, matching word boundaries, 0 caption intersections or dropouts, face RGB difference ≤2/255, ≥40 px content inset, integrated −14 ±0.5 LUFS, true peak ≤−1.5 dBTP and ≥12 dB voice separation.
- Have a listener or independent audio reviewer transcribe the encoded audio without seeing the script. Ask for plain words, spoken number forms and separate code characters. Rate clarity, energy, pacing, artifacts, music balance and the ending on a 0–10 scale. Record who reviewed it. Never invent a score, transcribe from the spec, or pass off model feedback as human review.
- Run the release check with the actual transcript and score. For example, set the shell variable `SCORE` to the reviewer’s rating, then run the command below. A score below 7, a missing input, or a word mismatch fails the release check. Investigate the first differing word, including transcription formatting.

```sh
cuebloom qa launch/build/sprig.mp4 --spec launch --release \
  --transcript heard.txt --listening-score "$SCORE"
```

Correct problems in the story, artwork or mix, render again and review the new encode. Deliver the MP4, measured specs and review findings. Disclose skipped checks and any remaining limitations.
