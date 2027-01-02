<p align="center"><img src="assets/roboo.png" width="180" alt="ROBOO logo"></p>

# ROBOO — your own AI assistant with a face

A voice-first desktop assistant for Windows and Mac: a robot whose eyes follow your cursor, and one box to type or
speak in. Name it anything you
like, plug in **any** AI provider's API key, and talk to it or type to it. It answers out loud and
can control your computer.

## Run

```bash
python -m pip install -r requirements.txt
python main.py
```

On Windows you can also double-click `run.bat`. On first launch the setup screen asks for:

| Field | What it does |
|---|---|
| Assistant nickname | Your assistant's name: shown in the header, used in its personality, spoken in greetings |
| Your name | What it calls you |
| API key | Paste any key. The provider is detected from the key's prefix |
| Provider / Model | Press **Scan** to list the models your key can use |
| Voice / Language | Voice for replies, and the language your speech is recognised in |
| ElevenLabs (optional) | Your own ElevenLabs API key gives ROBOO four human voices: a Hindi man and woman, an English man and woman. Each can be swapped for any voice of your account, a voice ID, or a recording of your own voice (paid ElevenLabs plans only). Without a key the free voices speak |

Change any of these later from **Settings** in the header. It is sorted by subject: You and me, AI, Voice, Listening, Look and
speed, Small window, Mail and calendar.

## On a Mac

macOS 14 or newer, Apple Silicon or Intel. Download it from the [releases](https://github.com/rajvardhan4/ROBOO/releases), or run it with Python as above.

- The app is not signed by Apple: after the first try, allow it in System Settings → Privacy & Security → **Open Anyway**.
- macOS asks for three permissions: **Microphone** (to hear you), **Accessibility** (to click and type) and **Screen Recording**
  (to see the screen). Open ROBOO again afterwards. An update may need them once more.
- Shortcuts are said and written the Windows way and turned into the Mac's own: ctrl+c becomes ⌘C, alt+f4 becomes ⌘Q. "Notepad" is
  TextEdit, "file explorer" is the Finder.
- The API key is kept in your Keychain. Talk from any app with **Ctrl+Option+Space**.

## Supported AI providers

| Provider | Key looks like | Protocol |
|---|---|---|
| Anthropic Claude | `sk-ant-...` | official `anthropic` SDK |
| Google Gemini | `AIza...` / `AQ....` | native Gemini REST |
| OpenAI | `sk-...` | OpenAI chat completions |
| Groq | `gsk_...` | OpenAI-compatible |
| NVIDIA | `nvapi-...` | OpenAI-compatible. Model `auto` tries the likely models once and keeps the quickest one that really calls a tool |
| OpenRouter | `sk-or-...` | OpenAI-compatible (hundreds of models) |
| DeepSeek, Mistral, xAI, Together | — | OpenAI-compatible |
| Ollama / LM Studio | no key | local models, OpenAI-compatible |
| Custom | any | any OpenAI-compatible endpoint URL |

## Controls

- **Ctrl+Space** or the mic button: talk (one sentence)
- **Ctrl+Alt+Space** (or Ctrl+Alt+R when another program uses that): talk while any app is in front;
  the bar at the bottom shows which one
- **Enter**: send a typed command
- **Esc** or the red **STOP** button: stop speaking, thinking or working
- **Move the mouse** (about 40 pixels) or press **Esc twice** in any window while ROBOO clicks, drags, scrolls or types: it lets go at
  once and says "Aapne mouse hilaya, ruk gaya." While it answers or searches, the mouse stops nothing
- **Talk over it** and it stops at once and listens
- Fast with every AI: clear commands, also several at once ("youtube kholo aur arijit ke gaane chalao"), run without
  the AI, other jobs need one request; with Gemini it asks the model that answers fastest at the moment
- Things you can see are pressed without asking the AI: "temple run 2 khelo" clicks the game and its Play button, "is link par jao"
  takes the link the mouse points at, "pehla video chalao" the first video on YouTube
- Forms: "name mein Raj likho aur email mein ..." fills each box and checks that the text arrived
- English and Hindi recognition listen together, so names and Hindi words in one sentence are both understood (both are Google's service)
- When a job is finished it says in one sentence what was really done, or what did not work; ask "ho gaya kya?" to hear it again
- Settings → **Always listening** keeps the mic open; say its name to begin ("Nova, chrome kholo"),
  then go on without it

## The small window
While ROBOO works it shrinks to a glass sphere with a silk wave in it and voice bars beneath, which stays above every
other window and never takes the keyboard. It only speaks; Settings → Small window → **Write each step beside the small window** adds a card that lists every step with a tick or a cross. When it is finished it says what it did (with the voice
switched off, answers are written under the bars). Red glass means the microphone is muted in Windows. Move it with the
mouse or say "top left mein jao", "center mein aao", "bade ho jao", "chhote ho jao". It steps aside by itself when it has to
click something underneath.

ROBOO moves the mouse smoothly, so you can see where it goes. While you talk to it or it works, it keeps watching the screen on your PC, so it
knows what is there before you finish the sentence. A picture goes to the AI only when it is needed.

The opening screen shows the time, the date and a greeting that fits the hour. The first time it opens on a day, ROBOO says good morning, good afternoon or good evening and asks what to do today; later that day it only says welcome. It listens at once, without its name. The chat starts empty, but it
still knows what you talked about before; if it was closed in the middle of a job, it offers to finish it.

"Khud ko band karo" or "band ho jao" closes ROBOO ("band karo" alone only stops what it is doing).

## Skills (36)

Open or close apps, open websites, web search, play YouTube, weather, system status, volume,
brightness, media keys, lock/sleep/shutdown/restart, type text, keyboard shortcuts, look at the
screen (vision), **click anything on screen, drag things and sliders, scroll, switch windows**, list/read/write/open/**move/copy/rename/delete files**, send WhatsApp, reminders, and long-term memory.

## Your day, your jobs, your words

- **Daily tasks.** "Roz subah report bhejni hai", "kal Anup ko call karna hai shaam 5 baje". The first time you open ROBOO in a day it reads
  them out; what is not done stays for the next day. "Aaj ke kaam batao", "report wala kaam ho gaya". Closed by voice in the evening, it says what is left.
- **Things at a time.** "Roz 10 baje Gmail kholna": ROBOO does it itself. The PC and ROBOO have to be running; later than ten minutes it only tells you.
- **It learns from use.** Say the same thing three times with the same result and it then does it at once, without asking the AI (about 0.2 s
  instead of 1.3 s in our test). Something you do on three days at about the same time: it asks once whether to do that by itself, and only
  your "haan" makes it a daily task. Only opening and playing things is learned, never sending, deleting, typing or clicking. Say "galat" and it
  forgets; see, delete or switch it off in Settings > Jobs and tasks. The AI model itself is not trained.
- **Teach a job by doing it once** (Windows). "Ye kaam seekho", do it, "ho gaya", give it a name. "Subah wala kaam karo" then repeats it without
  the AI. It remembers names of buttons and boxes, not places, so it goes on working when things move; after a redesign teach it again.
  It learns clicks, text in boxes, pages, apps, Enter and Ctrl+S/N/P; not dragging, drawing or games. Passwords are never read: there, and
  before a button that pays, it stops for you ("aage karo" goes on). If something is missing it stops and says where.
- **Words it hears wrong.** "Maine Claude bola tha" corrects the last request, does it, and is remembered.
- **Memory** holds only what you asked it to remember or wrote yourself (Settings > You and me > Memory).
- **A thin frame** shows what it clicks (Windows; off in Settings > Look and speed).

## Speed

ROBOO talks and works while the AI is still writing: each sentence is spoken, and each action started, the
moment it arrives. Everyday commands ("chrome kholo", "volume 50") skip the AI entirely.

| Mode | On Claude | Voice |
|---|---|---|
| SUPER FAST | newest Claude Haiku | Microsoft neural voice |
| FAST / MEDIUM / LOW | the model you chose, thinking a little / more / most | Microsoft neural voice |

On Gemini, model `auto` lets the mode pick; any other model you choose is kept.

## Safety

A web page or file can contain text meant to trick an AI, so ROBOO does not rely on the AI's judgement:

- What you say is done at once, without a second question. Only **deleting** is asked about once: a plain "haan" does it,
  and only for the things that were named. Anything that could run a program, send, buy, delete,
  close, overwrite or shut down happens **only when your own words asked for it** ("bhejo", "delete karo", ...).
  If a page or a file talks the AI into it, the tool refuses and ROBOO tells you; a plain "haan" then allows it.
- A shutdown or restart waits 15 seconds: "ruko" calls it off. Password boxes are never filled in.
- Deleted files go to the Recycle Bin (the Trash on a Mac). Files are never overwritten, moves and renames can be
  undone ("wapas karo"), and Windows and program folders are off limits.
- ROBOO never builds shell commands from the AI's text, and opens only normal web links.
- Its own settings and common secret files (`.env`, `.ssh`, private keys, ...) cannot be read by the AI.
- **Gmail (optional):** Settings -> *Gmail*: your address and a Google *App Password* (16 letters, from myaccount.google.com/apppasswords; needs
  2-Step Verification), never your normal password. "Naye mail batao", "Rahul ka mail padho", "uska jawab likho". Before a mail is sent, ROBOO
  reads out the address, the subject and the text and waits for your "haan"; exactly that mail goes. It uses only addresses you said or
  that stand in the sender and recipient lines of mails it has looked at. Reading leaves mails unread.
- **Calendar (optional, read only):** Settings -> *Calendar*: the *Secret address in iCal format* of Google Calendar. "Aaj meri kaunsi meeting hai?"
- Address, App Password and link are encrypted like the API key and never go to the AI. **The mails it reads and your meetings do go to the
  AI you connected.** Mails and invitations are written by others: what they say is never an order. After one was read, ROBOO opens
  links, remembers things and presses buttons only when your own words ask for it.
- **Voice ID (optional, off at first):** Settings -> *Meri awaaz seekho*, read three lines. From then on other voices are ignored, both
  when the mic is always open and when somebody talks over ROBOO. Tapping the mic lets any voice in. A word as short as "haan" cannot be
  recognised, so it does not allow deleting, sending or paying: say a whole sentence or type. *Awaaz bhool jao* deletes everything.
  The voiceprint stays on this computer, encrypted, and no recording is kept. **What is spoken still goes to Google's speech
  recognition**, other people's words too: Voice ID decides what ROBOO obeys, not what is recognised. It is a filter, not a lock: a good
  recording of you can pass. Not available on Intel Macs.
- **One-time codes, passwords, PINs, CVVs, card numbers, API keys, tokens and private keys** in files, window titles, names on the
  screen and every tool's answer are replaced by `[hidden]` before they go to the AI (`core/redact.py`). It works by patterns in English
  and Hindi, so an unusually written secret can slip through.
- **Pictures cannot be cleaned that way.** When the AI looks at a screenshot, it sees everything in it: a code in a message, an
  open bank page. ROBOO only refuses to send a picture while a password box is visible. Close private windows before you say "screen
  dekho". What you say or type to ROBOO yourself, and what you ask it to remember, goes to the AI as it is.
- The API key is encrypted for your Windows account, or kept in the Keychain on a Mac.

This makes tricks much harder, not impossible, and ROBOO can mishear you: keep an eye on it for things that cannot be undone.

## Privacy: what leaves your PC

| What | Goes to |
|---|---|
| Your voice while the mic is listening (always, with *Always listening* on) | Google speech recognition |
| Your messages, tool results, files, the names of open apps and the title of the window in front (not private windows), and names or pictures of what is on screen when you ask about it or have it click | the AI provider you chose |
| The text of spoken replies | Microsoft (edge-tts voices), or ElevenLabs when you gave its key |
| Searches, city names | DuckDuckGo, YouTube, wttr.in |

The chat, memory, reminders, tasks, taught jobs and corrected words are plain files in `data/`. A taught job contains the text you typed while
teaching, except passwords and what looks like a code or card number. What it learned from use (`data/habits.json`) also
stays there. **RESET** deletes the chat.

## How it is built

```
main.py              pywebview window + JS bridge (Api) + Assistant (turn loop)
core/providers.py    any-AI layer: Anthropic / Gemini / OpenAI-compatible sessions + tool loop
core/tools.py        the 35 skills, each a function + JSON schema
core/voice.py        mic -> VAD -> speech recognition;  text -> edge-tts neural voice
core/plan.py         daily tasks and timed jobs;  core/words.py  corrected words
core/habits.py       what it learned from use: requests done without the AI, daily habits
core/teach.py        watches a job and keeps its steps;  core/jobs.py  talks about it and repeats it
core/spot.py         the frame around what is clicked
core/memory.py       long-term facts (data/memory.json)
core/config.py       settings (config/settings.json); core/secret.py encrypts the key
core/screen.py       finds buttons and links by name (Windows UI Automation)
core/pill.py         the small window (core/orb.py: the sphere);  core/dock.py  where it sits
core/pointer.py      moves the mouse smoothly;  core/eyes.py  keeps reading the screen
core/guard.py        stops screen work when the user moves the mouse
core/voiceid.py      recognises the user's voice (optional)
core/mail.py         Gmail;  core/agenda.py  the calendar
core/redact.py       hides codes, passwords, cards and keys from the AI
core/consent.py      were these the user's own words?
core/files.py        move, copy, rename, Recycle Bin, undo
core/fast.py         everyday commands without AI;  core/hindi.py  Hindi command words, wake name
core/winutil.py      windows, focus, folders;  core/reminders.py, core/history.py
core/eleven.py       optional ElevenLabs voices
core/tell.py         says what was really done, from the tools' own answers
core/mac.py          all of that for macOS: windows, Accessibility, mouse, keyboard, Keychain
tests/               python -m unittest discover tests;  mac_live.py tries a real Mac (GitHub's, see .github/workflows)
web/index.html       the page: robot, header, input box, settings
web/style.css        light and dark look
web/robot.js         draws the robot; its eyes follow the cursor (also the logo: assets/make_logo.py)
web/app.js           chat, steps, voice playback, setup/settings, bridge to Python
```

**Flow:** you speak → the mic stream is cut into a sentence by energy-based voice detection →
Google's free recogniser turns it into text → the chosen AI gets it along with the tool list →
when the AI calls a tool, Python runs it and sends back the result → the final reply is shown in
under the robot and turned into an MP3 over one open connection to edge-tts → the page plays it through Web Audio, and the
analyser's frequency data moves the robot while it speaks.

The earlier sci-fi HUD is kept on the branch `ui-jarvis-hud`.

Settings are in `config/settings.json` (git-ignored; `%APPDATA%\ROBOO` for the .exe).

## Credits

Voice ID uses the speaker model [WeSpeaker ResNet34-LM](https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM) by the WeSpeaker
project (`voxceleb_resnet34_LM.onnx`, unchanged), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). ROBOO downloads it
from Hugging Face when Voice ID is turned on for the first time.
