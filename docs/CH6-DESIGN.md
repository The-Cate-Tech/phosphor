# CH6 PICTURES: design, written before anything is built

> **Built in 0.14.0**, stages B and C together, at Dennis's request and before the
> measurements below were taken. What changed from this plan, and why, is in
> [DECISIONS.md](DECISIONS.md#0140-pictures-and-video-and-a-panel-grouped-by-job):
> stable-diffusion.cpp's prebuilt Vulkan release (no Linux CUDA build exists), parts
> offered for download rather than listed, video kept as stable-diffusion.cpp's WebM, and
> different keys on CH6. The rest of this page is the original plan, kept as written.

Written 2026-11-14 for Dennis to read and decide on. Nothing in this document exists in
Phosphor yet. It answers the request for "a final screen that can generate images or
videos for the models that support it", and Dennis's choice of "images first" and "design
it first".

## The short version

1. **No chat model can draw.** The `.gguf` files Phosphor runs through llama.cpp produce
   text only. Pictures come from a different kind of model (a diffusion model) run by a
   different engine. Phosphor already recognises those files and marks them "not a chat
   model".
2. **Phosphor can already draw, through a server you run.** `/image a lighthouse at dusk`
   and the model's `generate_image` tool have worked since 0.9 with ComfyUI,
   Automatic1111/Forge, or any server that speaks the OpenAI images API. What is missing
   is a screen, and an engine of Phosphor's own.
3. **Build it in three stages**, each useful alone:
   - **Stage A, the screen (0.13.0).** CH6 on top of what exists. Nothing new is
     downloaded or shipped. It can be built and tested here.
   - **Stage B, Phosphor's own picture engine (0.14.0).** stable-diffusion.cpp, fetched
     and kept like llama.cpp, with picture models under MODEL. It needs measurements from
     your card first, and one licensing decision from you (below).
   - **Stage C, video.** Later, and only if stage B's numbers say your card can do it.

## What already exists (and stays)

| piece | where | what it does |
|---|---|---|
| `/image <description>` | `phosphor/ui/commands.py` | draws on CH6 with its own engine (0.16.1+; before that: the first image server that answers) |
| `generate_image` tool | `phosphor/tools.py` | lets the chat model ask for a picture (TOOLS: AUTO) |
| server clients | `phosphor/images.py` | ComfyUI, Automatic1111/Forge/SD.Next, OpenAI images API |
| preview on CH2 | `picture_cells` in `window.py` | the picture in half-block characters, in the transcript |
| saved files | `~/Pictures/Phosphor` | every picture, as a PNG |

Prompts go only to the servers in `[images] servers`, on this computer unless you list
another yourself. That rule doesn't change.

## Stage A: the CH6 screen

**Alt+6, "CH6 PICTURES"**, a sixth channel button beside CH5 VRAM.

- **Left, most of the screen:** the picture itself, drawn at full resolution inside the
  CRT glass (not as characters), with the scanlines over it so it belongs to the screen.
  One key shows it clean.
- **Right, a narrow column:** the prompt, the model or server that drew it, size, steps,
  seed, how long it took, and how much graphics memory it used.
- **Bottom line:** a prompt field. Enter draws. While it draws: a progress bar and HUSH
  stops it.
- **Keys:** ←/→ walk through earlier pictures (the files in `~/Pictures/Phosphor`),
  `R` draws the same prompt again with a new seed, `S` the same seed with your changes,
  `O` opens the file in your image viewer, `F` opens the folder, `D` moves the picture to
  the trash after asking.
- **Each picture's settings are saved beside it** (`name.json`: prompt, model, seed,
  steps, size, seconds), so any picture can be drawn again exactly. This is the
  benchmark side of Phosphor applied to pictures: seconds per picture and memory used,
  on CH6 and in `/copy bench`.
- **When no server answers**, CH6 says so and says what would: the servers it looked
  for, and (after stage B) "press SET UP to get Phosphor's own".

What stage A does not do: fetch an engine, list models, or make video.

Cost: one new screen and its tests. No new dependency, nothing new in the AppImage, no
licence change. I can test it here against the stand-in image servers the tests already
use.

## Stage B: Phosphor's own picture engine

### The engine: stable-diffusion.cpp

| question | answer | checked how |
|---|---|---|
| Licence | MIT, copyright leejet | read its LICENSE file today |
| Fits Phosphor's licence? | Yes. It runs as a separate program, like llama.cpp | same reasoning as docs/LICENSING.md |
| Backends | CPU (AVX2/AVX512), CUDA, Vulkan, Metal, OpenCL, SYCL | its README |
| Model formats | GGUF, safetensors, older checkpoints | its README |
| A server? | Yes, `sd-server`: a native API under `/sdcpp/v1/`, and compatibility APIs under `/v1/` and `/sdapi/v1/` | its server README |
| Picture models it runs | SD 1.x/2.x/XL, SD3/3.5, FLUX.1 and FLUX.2, Chroma, Qwen Image, Z-Image, and more | its README |
| Video models it runs | Wan 2.1/2.2, LTX, HunyuanVideo 1.5 | its README |

Because `sd-server` speaks the same API families Phosphor's image client already
handles, stage B is mostly "fetch it, start it, stop it", which Phosphor already does
for llama.cpp:

- *(As built: there is no `scripts/get-sd.sh`; the engine is fetched by
  `pictures.install_engine` from CH6's own INSTALL button.)* Originally planned: `scripts/get-sd.sh`, modelled on `get-llama.sh`: fetch a release, keep it in
  `~/Phosphor/engines/stable-diffusion.cpp` with its source, keep old builds, pin the
  release Phosphor was tested with.
- Phosphor starts `sd-server` on 127.0.0.1 only when you draw, and stops it after
  (UNLOAD frees it too).
- MODEL gets a **PICTURES** tab listing the picture models in your folders.
- THIRD-PARTY.md, docs/LICENSING.md and the licence tests gain its entry.

**Not yet known, and why stage B waits:**

- **Which Linux builds its releases carry.** The release page wouldn't list its files
  to me. If there is no Linux CUDA build, Phosphor would have to build it from source
  on your computer (cmake and the CUDA toolkit), which is a much heavier SET UP.
- **Its releases have no version numbers.** They are tagged `master-920-2f88688` and
  several appear per day. Pinning one is possible; "latest" will change under you far
  faster than llama.cpp's does.
- **The exact routes.** The README names the API families, not each route. I'd confirm
  them against a running server before writing the client.
- **Real numbers on a 4070 Ti Super:** seconds per picture, memory used.

### Graphics memory: the chat model and the picture model can't share your card

A picture model set is three files, loaded together:

| part | example (Z-Image Turbo) | size |
|---|---|---|
| the diffusion model | `z_image_turbo-Q8_0.gguf` | 6.6 GB (Q4: 3.7 GB) |
| the text encoder | `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` | about 2.5 GB |
| the VAE | `ae.safetensors` | about 0.3 GB |

That is 9 to 10 GB before working memory, on a 16 GB card that usually also holds a
chat model. So stage B has to use what 0.12.1 built:

- Before drawing, Phosphor checks CH5's numbers. If there isn't room, it unloads the
  chat model, draws, and loads it again, saying so each time (and asking the first time).
- The text encoder can stay in system RAM (`--offload-to-cpu`), slower but smaller.
- CH5 VRAM shows the picture engine as its own row.

### Which picture models Phosphor would list: the decision that is yours

Phosphor's rule for **voices** is strict: weights *and* training recordings must be under
a free licence. Applied to picture models, that rule lists **nothing**: no picture model
publishes a fully licensed training set. They are trained on images collected from the
web.

Phosphor's rule for **language models** is the weights' licence only (PICK FOR ME lists
Apache-2.0 models, which are also trained on text collected from the web).

So the question is which rule picture models fall under. Two honest options:

| | option 1: list nothing | option 2: list by the weights' licence, and say so |
|---|---|---|
| What you get | Phosphor runs any picture model you bring; it names none | a short list of Apache-2.0 sets, fetched by `/get` like starters |
| Legitimacy | the strictest position | the same position Phosphor takes on language models, disclosed in `/licence` and docs |
| For newcomers | they must find three matching files themselves | one press |

**My recommendation: option 2**, with the disclosure written as plainly as Kokoro's. The
voice rule exists because a voice is trained on named people's recordings under specific
licences that say what you may do with them. Picture models are in the same position as
language models, and treating them more strictly than the models Phosphor already lists
would be inconsistent rather than more careful. But this is a judgement about the
project's name, so it is yours.

What the weights' licences are today:

| model | weights' licence | list it? | checked how |
|---|---|---|---|
| Z-Image Turbo (6B) | Apache-2.0 | **yes, the default**: small, fast (8 steps), fits your card | the model's GGUF page today |
| FLUX.2 klein 4B | Apache-2.0 | yes | a licence survey read today; to re-read on its own page |
| FLUX.1 schnell | Apache-2.0 | yes (older) | same |
| Qwen-Image (20B) | Apache-2.0 | no: too big for 16 GB beside anything else | same |
| FLUX.1 dev, FLUX.2 dev, FLUX.2 klein 9B | non-commercial | **no** | same |
| SD 1.5, SDXL | OpenRAIL-M family: free, with use restrictions | no (not on Phosphor's allow-list) | from what I know; not re-read today |
| SD 3.5 | Stability's community licence | no | from what I know; not re-read today |

Each set's text encoder and VAE have their own licences. Z-Image's are a Qwen3 4B model
(Apache-2.0) and a VAE whose licence I have not read yet. Every part of a listed set
gets read on its own page before it is listed, as the voices were.

**One more thing to decide with it:** stable-diffusion.cpp has no content filter and adds
no watermark, and Phosphor would add neither. That is consistent with Phosphor running
any language model you bring. I'd say so in the README in one sentence, and not list
models whose stated purpose is explicit content, the same way PICK FOR ME doesn't.

## Stage C: video

Not now, for three reasons I'd rather state than soften:

1. **Your card is below the stated need.** Wan 2.2 TI2V-5B (Apache-2.0), the smallest
   current open video model, is documented by its authors as needing 24 GB, and taking
   "under 9 minutes" for 5 seconds of 720p. Quantized GGUF versions run in less, slower.
   On 16 GB it may work; nobody should promise it.
2. **I can't test it.** No part of video generation can run here, so everything would
   ship untested on real hardware, the first time for a feature this heavy.
3. **It needs a player.** Showing video inside the CRT means Qt's multimedia module (a
   new dependency with its own codecs to audit) or frames stepped by hand. Opening the
   file in your video player is the cheap first version.

If stage B's numbers are good, video becomes "the same engine, another model type, and
a save-and-open button", and the decision is easy.

## What I need from you

1. **Stage A now?** It is safe to build today: the screen, on the image servers
   Phosphor already supports. Say go and it is the next version (0.13.0).
2. **Option 1 or option 2** for listing picture models (stage B).
3. **Ten minutes on your workstation before stage B:** run stable-diffusion.cpp's
   `sd-server` once by hand with Z-Image Turbo, so we have seconds per picture and
   memory used on your card, and I learn which build its releases offer for Linux. I'll
   write the exact commands when you're ready; they depend on what its release page
   shows you, which I couldn't see.

## Sources

- stable-diffusion.cpp: [README](https://github.com/leejet/stable-diffusion.cpp/blob/master/README.md),
  [LICENSE](https://github.com/leejet/stable-diffusion.cpp/blob/master/LICENSE),
  [server README](https://github.com/leejet/stable-diffusion.cpp/blob/master/examples/server/README.md),
  [releases](https://github.com/leejet/stable-diffusion.cpp/releases)
- [Z-Image Turbo GGUF files](https://huggingface.co/leejet/Z-Image-Turbo-GGUF) (licence, sizes, the parts a set needs)
- [Wan 2.2 TI2V-5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B) (licence, memory, time)
- [A survey of open image model licences, August 2026](https://invideo.io/blog/open-source-image-models-licenses/)
  (FLUX.2, Z-Image, Qwen-Image). A secondary source: each licence gets read on the
  model's own page before anything is listed.
