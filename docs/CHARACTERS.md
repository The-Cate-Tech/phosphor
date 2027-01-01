# Characters and stories

Someone to talk to, role-play, co-writing and screenplays. Back to the [README](../README.md).

### The cast: CH8 (0.20.0)

**CH8 CAST** (Alt+8, or `/cast`; in the Simple view, the face at the top left) is twelve characters to talk to, six animals and six people: Biscuit the dog, Miso the cat, Professor Hoot the owl, Pip the penguin, Fern the frog, Rusty the fox, Brother Anselm (a monk who keeps bees), Captain Marisol, Gus the tinkerer, Nana Jo, Astra the astronaut and Wren the park ranger. Each is drawn from plain shapes, and bobs, blinks and moves its mouth while the model answers.

Click one, or move with the arrows and press Enter. You're back on CH2 and they say hello. It's the model you have loaded, playing a character: a real question still gets a real answer, the tools and the manual stay available, and they say they're a character played by an AI model if you ask. `/cast hoot` picks by name, `/cast list` says what each is good for, **PUT AWAY** or `/cast off` gives the model its own voice back. `cast_motion = false` under `[ui]` keeps the faces still.

They are Phosphor's own characters: nobody from a book, a film or a game, no real person, and no clergy of any faith. A card of your own can use the same style: choose the **chat** mode in **🎭 CHARACTER**.

### Characters and stories (0.18.0)

For role-play, co-writing and screenwriting, **🎭 CHARACTER** (beside STORY, or *Character…* in the Simple view's ⚙ menu, or `/character`) opens a library of **character cards**.

![A role-play on the full panel: the task row's last button shows the character in use, lit](screenshot-story-panel.png)

*A role-play in progress (MODERN look). Picking a character turns the task row's last button into **🎭 ANA RUIZ**, lit while she's in use; the card's opening line starts the scene, and the model's thinking shows dimmed above her answer. Tap the button to open the card; tap CHAT, WRITE or any other task to put her away. (Captured in the test setup: the model is a stand-in that answers with fixed lines, hence the speed.)*

![The character editor: the library on the left, the card on the right, the story buttons along the bottom](screenshot-character-editor.png)

*The editor stays open beside the chat while you write. **The library** (left) lists your cards; ◀ marks the one in use. **The card** (right) is one box per part. Along the bottom:*

| button | what it does |
|---|---|
| **+ NEW** · **IMPORT…** · **DELETE** | start a blank card, load a card or a saved story from a file, remove a card from the library |
| **SAVE** | keeps your changes to the card (it shows **SAVE \*** while there are some) |
| **▶ USE IN THIS CHAT** | the model becomes this character and the conversation so far carries on |
| **NEW STORY** | forgets the conversation and starts again from the scene and the opening line |
| **UPDATE THE STORY SO FAR** | the model writes a short note of what has happened, into the card |
| **SAVE THE STORY…** | the card plus the whole conversation, as one Markdown file |
| **PUT AWAY** | back to the model's own personality |

![The Simple view with the ⚙ menu open: Character… and Save the story…](screenshot-story-simple.png)

*The same story in the Simple view. Its **⚙** menu has **Character: Ana Ruiz…** (opens the editor) and **Save the story…**; the thinking folds away under ▸ Thinking.*

A card holds:

- **who they are**, **how they talk** (a line or two of sample dialogue works best), **what they want** and **what they never do**;
- the **world** and the **scene**;
- **you**: the character you play (role-play), or nothing if you're the writer directing;
- an **opening line**, if the character speaks first;
- **the story so far**: a running note that keeps a long story straight after the model's memory (its context) has let the early parts go. **UPDATE THE STORY SO FAR** has the model write it from the conversation; read it and fix it, the model can get things wrong.

Three modes, because they ask different things of a model:

| mode | the model | you |
|---|---|---|
| role-play | plays the character, in the third person, and never writes your lines or actions (Phosphor also stops it if it starts to) | play your character; `[text in brackets]` directs it |
| co-write | writes the story in prose | are the author and direct it |
| screenplay | writes in standard screenplay format: scene headings, action, names over dialogue | direct it |

**USE IN THIS CHAT** keeps the conversation; **NEW STORY** starts from the scene; **PUT AWAY** (or any task button) gives the model back its own personality. The character stays in use across model changes and restarts.

**Screenplays come out as real scripts.** In screenplay mode, **SAVE THE STORY…** (or `/story screenplay`, or *Save as a screenplay* on the phone) writes a **Fountain** file: the plain-text screenplay standard. Open it in Beat, Highland, Fade In or WriterSolo and you get the industry layout and a PDF. The script is tidied on the way (names in capitals, action out of parentheses, headings set right) without changing a word of the writing, and your bracketed directions are left out.

**A story is one file.** **SAVE THE STORY…** (`/story save`) writes the card, the story so far and the whole conversation into one Markdown document, in `Documents/Phosphor/stories`. It opens in any text editor or on your phone. When a story ran out of room or went somewhere you didn't want, edit the file and load it back (**IMPORT…** or `/story load FILE`): the story continues from what the file says. Cards themselves are Markdown files in Phosphor's data folder (`characters/`), so you can write them in any editor too.

On the phone, **New chat** offers your characters; a chat started with one keeps its own copy of the card, so its story so far is its own. Its menu has *Update the story so far*, *The story so far*, and *Save as a file*, which saves the same Markdown document to wherever you choose.
