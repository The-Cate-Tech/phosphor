# Pictures and video

Drawing and filming with models on your own computer. Back to the [README](../README.md).

## CH6: pictures and video

**Alt+6** or **▣ PICTURES / VIDEO**. Pick a picture model under MODEL (it is marked *▣ picture model: opens in CH6*), or type `/model N` on CH6, then type what to draw and press **Enter**. The picture appears in the glass, under the scanlines; a video plays there on a loop.

Phosphor runs these with [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) (MIT), the picture-model sibling of llama.cpp:

| Family | Example file | It also needs | Licence of those parts |
|---|---|---|---|
| Z-Image (and Turbo) | `z-anime-base-q8_0.gguf` | Qwen3 4B text encoder (4.3 GB), FLUX VAE (0.3 GB) | Apache-2.0 |
| Qwen Image 2.1 | `qwen-image-2.1-…-BF16.gguf` | Qwen3-VL 8B text encoder (5.0 GB), Qwen Image 2.1 VAE (0.7 GB) | Apache-2.0; the VAE is Qwen's **research licence: non-commercial only** |
| Qwen Image | `Qwen_Image-Q4_K_M.gguf` | Qwen2.5-VL 7B text encoder (4.7 GB), Qwen Image VAE (0.3 GB) | Apache-2.0 |
| Wan 2.2 TI2V 5B (video) | `Wan2.2-TI2V-5B-Q8_0.gguf` | UMT5-XXL encoder (6.0 GB), Wan 2.2 VAE (1.4 GB) | Apache-2.0 |
| MiniMax-H3, e.g. Sulphur-3 (video with sound) | `Sulphur-3-Q5_K_M.gguf` | Qwen3-VL 8B (5.0 GB) with the ClipProj bridge (42 MB), or MiniMax's 32B encoder if you have it; video VAE (5.2 GB), audio VAE (0.6 GB) | encoder Apache-2.0, ClipProj MIT; the VAEs (and the model) **MiniMax-H3 Community License**: free use with restrictions |

A picture model file is only the drawing part. The first time you press Enter, Phosphor checks what else it needs, one step at a time, and **asks before every download**:

1. **stable-diffusion.cpp itself** (37 MB, a pinned release, checked against its SHA-256 and unpacked into `~/Phosphor/engines/stable-diffusion.cpp` with its licence files). It is the Vulkan build: the project publishes no Linux CUDA build, and Vulkan runs on NVIDIA, AMD and Intel cards alike.
2. **The text encoder and VAE.** Copies already anywhere in your models folders are found by name and used. Missing ones are listed with size, source and licence, and go into `picture-parts/` in your models folder, checked against Hugging Face's SHA-256.
3. **Room on the card.** A chat model holding the card is unloaded first, and Phosphor says so (MODEL or ↻ RELOAD brings it back). `free_chat = false` under `[pictures]` keeps it.
4. **The engine** starts on 127.0.0.1 only, on the fastest card that is switched on. Whatever doesn't fit in graphics memory goes to system RAM by itself.

MODEL says what each model makes: *text → text* for chat models, *text → image*, *text → video*, *text → video with sound*. A picture or video model CH6 can't run yet says so and why (Wan's 14B models, which come as a pair, for one), instead of a bare "not a chat model". Looped models (Inkling's `inkling2_loop`) are marked *↻ looped*: they run their layers several times per token, so they think more than their size suggests and are slower per token.

**Files packed for ComfyUI.** Some GGUFs made for ComfyUI (Sulphur-3 is one) store a few tensors flat and keep their real shape in notes only ComfyUI reads, so stable-diffusion.cpp refuses them. CH6 offers to write the real shapes into the file's header: only the first few kilobytes change, the weights don't, ComfyUI still reads it, and the old header is kept beside the file as `NAME.gguf.comfy-header` (the question shows the one `dd` line that puts it back).

Every picture is saved to `~/Pictures/Phosphor` as a PNG with the prompt inside it, and a `.json` beside it with everything that made it (model, size, steps, cfg, seed, seconds), so any picture can be made again. Videos are saved as **WebM** (VP8 video: open and royalty-free, as stable-diffusion.cpp writes it), and play in any browser, VLC or mpv. Videos with sound come from stable-diffusion.cpp as AVI (MJPEG and PCM); with `ffmpeg` installed Phosphor turns them into WebM with VP9 and Opus, and without it keeps the AVI. In the glass they play silently, on a loop; Ctrl+O plays one with sound. To convert one for an editor, `ffmpeg -i in.webm -c:v libvpx-vp9 -crf 30 -b:v 0 out.webm` (VP9) or `-c:v libsvtav1` (AV1).

On CH6, **⤓ SAVE AS…** (top right of the glass, or **Ctrl+S**) saves a copy of the picture or video shown wherever you choose, with its settings file; **▤ FOLDER** opens the folder they're all kept in. With nothing typed: **← →** browse, **Delete** moves the shown one to the trash (after asking), **F5** draws it again with a new seed, **Ctrl+O** opens it, **Ctrl+F** opens the folder, **Esc** or **HUSH** stops a drawing. Commands typed on CH6: `/size 1024x768`, `/steps 30`, `/cfg 4`, `/seed 42` (`/seed random`), `/neg blurry`, `/frames 49` and `/fps 16` for video, `/preview on` (a rough picture every step while it draws), `/stop` (stop the engine and free its memory), `/folder`, `/help`.

Settings, all optional, under `[pictures]` in `config.toml`: `free_chat = false` (don't unload the chat model first), `port = 8199`, `preview = true` (preview while drawing, from the start), `command = "/path/to/sd-server"` (your own build, e.g. a CUDA one you compiled). Pictures go where `[images] folder` says.

stable-diffusion.cpp adds no content filter and no watermark, and Phosphor adds neither, as with any model you bring.
