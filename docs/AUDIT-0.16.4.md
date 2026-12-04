# Audit for 0.16.4

A start-to-finish pass over Phosphor 0.16.3, done on 2026-12-04. It covered the Python
package, the install and release scripts, the GitHub workflow, the config, the tests and
the docs. The aim was to find bugs, loose ends, and places where the docs say one thing
and the code does another.

## How it was done

- **Automatic checks.**
  - The full test suite ran offscreen. It had 629 passed and 4 skipped before the audit.
  - `ruff check` ran with the default rules, plus `B` (bugbear), `DTZ` (time zones), `S`
    (security) and `PLW`.
  - `shellcheck` ran on every script in `scripts/` and on `install.sh`.
  - `bash -n` checked every shell script, and `python -m compileall` checked the package.
- **Read by hand.**
  - Every place that removes files (`rm -rf`, `shutil.rmtree`, `unlink`).
  - Every network request: what it sends, where it goes, and its User-Agent.
  - Every background thread that touches the window.
  - The picture path from chat to CH6 and back, from start to finish.
  - The Simple view's lifetime handling.
  - The release workflow.
- **Docs against code.**
  - Every `/command` the README and docs mention was checked against `COMMANDS`.
  - Every config key the code reads was checked against `DEFAULTS` and
    `config.example.toml`.
  - Every pinned version was checked against what it pins.
- **Upstream checks.**
  - The llama.cpp build installed by `get-llama.sh` was checked against what the reference
    workstation runs.
  - Its release page was checked for every file the offline packs list.

## Found and fixed

| # | Where | What was wrong | Fix | Test |
|---|---|---|---|---|
| 1 | `ui/picturech.py` `draw` | Asking for a second picture while one was drawing replaced the first one's reply callback before the busy check. The first picture's "done" then went to the second request, and the first picture never showed in the chat. | The busy check runs first. A request from the chat gets a note on its own reply and leaves the running one alone. | `test_a_second_picture_waits_and_keeps_the_first_ones_reply` |
| 2 | `ui/window.py` `draw_in_chat` | A picture asked for from the chat while CH6 was busy was dropped after the note "Still busy". | It is queued and drawn when the current one finishes. | `test_a_picture_asked_for_while_one_draws_is_queued_then_drawn` |
| 3 | `ui/picturech.py` `_idle` | A queued chat picture waited until the end of the model's *next* turn when CH6 had been drawing one of its own pictures, because only chat pictures drained the queue. | CH6's own draws drain the window's queue when they finish or fail. | same as 2 |
| 4 | `ui/window.py` `draw_in_chat` | With several pictures in one answer, the second `draw_in_chat` reset "which chat model to bring back" to None, because by then the chat model was already unloaded. The chat was left with no model. | The second and later pictures carry the first one's answer forward. | `test_several_pictures_in_one_turn_still_bring_the_chat_model_back` |
| 5 | `ui/picturech.py` `open_model` | With one picture model in the folder, `/image` from the chat chose it with `show=True`, so the screen jumped from the chat to CH6. | `show` is only set when CH6 itself asked. | covered by `test_image_uses_ch6s_engine_and_shows_the_picture_inline` |
| 6 | `ui/simpleview.py` | Past 600 messages the old bubbles were removed, but their row layouts stayed in the list. Each empty row still kept its spacing, so a very long session got slowly heavier. | Each bubble keeps its row, and the row is removed with it. | `test_a_long_session_takes_old_rows_out_with_their_bubbles` |
| 7 | `__init__`, `tools`, `pictures`, `getmodel`, `llamabuilds` | Five different User-Agent strings were in use, some with the version number. That tells sites more than they need, and it breaks the "plain User-Agent" promise. | One `phosphor.USER_AGENT = "Phosphor (local AI front-end)"`, imported everywhere. | `test_every_request_carries_the_same_plain_user_agent` |
| 8 | `scripts/get-phosphor.sh` | `PHOSPHOR_REF` became `$TAG`, and `rm -rf "$DEST/$TAG"` ran with it (shellcheck SC2115 flagged the same line). `PHOSPHOR_REF=..` would have removed `~/.local/share/phosphor` itself. The tag was not checked. | Only `[A-Za-z0-9._-]` is accepted, and not `.` or `..`. Anything else stops the script before any download or removal, and the `rm` uses `${DEST:?}/${TAG:?}` so it can never expand to an empty path. | `test_get_phosphor_refuses_a_tag_that_is_not_a_release_name` (skips as root; the guard was also checked by hand) |
| 9 | `scripts/get-llama.sh`, `scripts/offline_packs.py` | Both pinned b12774, which can't load Qwen 4 (pre-tokenizer `qwen4`, b12969+). Installs and offline packs got a build older than the one the reference workstation runs. | Both now pin b12977. Its release page was checked for all seven files the packs list (cuda-13.5, cudart-13.5, cuda-12.8, cudart-12.8, vulkan, rocm-10.0, cpu). | `test_offline_packs_fetch_the_build_get_llama_installs`, `test_get_llama.py` |
| 10 | `ui/commands.py` | The README and DECISIONS mention `/commands`, but typing it gave "unknown command". | `/commands` is an alias of `/help` and is listed for Tab completion. | `test_commands_is_the_same_as_help` |
| 11 | `config.py`, `config.example.toml` | `window.py` reads `[strata] start_timeout`, but it was missing from both `DEFAULTS` and the example, so nobody could find it. | Default `600`, and documented in the example. | `test_strata_start_timeout_has_a_default_and_is_in_the_example` |
| 12 | `models.py` `projector_for` | The `and`/`or` mix without brackets also counted the first part of a *split projector* as a model. It was hard to read as well. | Bracketed so it reads as intended: not a projector, and either not split or the first part. | existing projector tests |
| 13 | `scripts/get-llama.sh` | The README it writes into the engine archive named b12017 as the build. | It uses a `<tag>` placeholder. | read by hand |
| 14 | `README.md` | The AppImage section said Whisper was fetched on first run (it has been built in since 0.16.1). The engine size was out of date, and the install commands had a version number pinned in them. | Rewritten to match 0.16.x, with the install commands version-independent. The offline example names 0.16.4. | read by hand |
| 15 | `docs/CH6-DESIGN.md` | It described a `scripts/get-sd.sh` that was never built, and an `/image` that "draws through the first image server". | Notes say how it was built: `pictures.install_engine` from CH6's INSTALL, and `/image` drawing on CH6. | read by hand |

## Looked at and not a bug

- **ruff B023 in `tests/test_link.py`.** The lambda that captures a loop variable is
  called inside the same iteration, so it never sees a later value.
- **ruff DTZ011 (`date.today()`).** It is used only for file names and display, where
  local time is what's wanted.
- **shellcheck SC2094 in `scripts/offline-join.sh`.** The same file is read and written
  in one pipeline, but the write goes to a different name and is then renamed.
- **GNU tar and `..` in archives.** GNU tar already drops leading `/` and refuses `..`
  members by default. The source archives come from GitHub and are checked against
  SHA256SUMS.
- **"b12017" left in code comments and help text.** It is used there as an example of
  what a build tag looks like, not as a pin.
- **`residency.resident_in` mapping the whole model file.** `mmap` with `PROT_READ`
  reserves address space without reading anything. `mincore` reads nothing either. On a
  64-bit system, a 200 GB map is fine.

## Left for later, on purpose

- **Real screenshots for the README.** The current ones are made offscreen by the tests.
  Pictures from a real desktop belong to a release with the person who runs it.
- **A cross-check that Strata's start timeout matches Strata's own load time.** 600 s is
  enough for every model on the reference workstation. A slower drive may need more,
  which is why the setting is now documented.

## Numbers

After the audit: **637 passed, 10 skipped** (was 629 and 4). Six of the skips are the get-phosphor tests, which skip when run as root, as in the audit's workspace; on a normal account they run. Ruff
is clean on `F` and `E9`, and every shell script passes `bash -n`.
