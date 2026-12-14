# AI Downloads Folder Organizer

| | |
| --- | --- |
| **Course number and name** | BA5077 · AIoT產品發展實作 (AIoT Product Development) |
| **Student ID and name** | 115481601 · Arjun |
| **Instructor** | 劉書銘 · 陳炫碩 |
| **Slides** | [AI_Downloads_Folder_Organizer.pptx](AI_Downloads_Folder_Organizer.pptx), presented in class on 10 November 2026 |

## 1. Description of the work (作品說明)

My Downloads folder is full of files with names like `download_27.pdf` or
`1-s2.0-S0167923624000277-main.pdf`. This app cleans it up:

1. It reads the text of each PDF and TXT file in a folder.
2. An AI model (Llama 3.2) suggests a clear name and a folder for each file.
3. It finds exact duplicates.
4. It shows all the changes first, and only renames and moves files when I click **Apply**.
5. **Undo** puts everything back.

The AI only makes suggestions. Ordinary Python code does the file work, so the app never
deletes or overwrites a file. In my test, `download_27.pdf` became
`Assignments/Marketing_Assignment_Deadline_15_Nov.pdf`.

## 2. Relevance to course content (與課程內容的關聯)

- **From concept to working product:** I presented the concept in class on 10 November,
  then built a working prototype and tested it on my own laptop: idea, prototype, testing,
  and lessons for the next version.
- **AI running on the device:** Llama 3.2 runs locally through Ollama, like AI on an AIoT
  device. My files never leave the computer, it works without the cloud, and it costs
  nothing to run. The app can also use OpenAI or Anthropic.
- **AI that takes action:** the AI's answer becomes a real action (renaming and moving
  files), so it has to be reliable. The model must answer in a fixed JSON format (`name`,
  `folder`, `reason`), and the code checks the answer before using it
  ([`ai/parsing.py`](downloads_organizer/ai/parsing.py)).
- **Prompt engineering:** the prompt gives the model rules, an example and a list of
  folders ([`ai/prompt.py`](downloads_organizer/ai/prompt.py)).
- **Safe, user-friendly design:** I approve every change, Undo reverses everything, and if
  the AI isn't available, the app uses simple keyword rules instead.

## 3. How to run it (環境需求、安裝與執行方式)

You need **Python 3.10 or newer** ([python.org](https://www.python.org/downloads/)) and
**[Ollama](https://ollama.com)** for the AI. Without Ollama, the app still works with
simple keyword rules.

On a Mac, in Terminal:

```bash
cd ~/Desktop/ai-downloads-organizer
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull llama3.2
python3 -m downloads_organizer demo demo_downloads
python3 -m downloads_organizer
```

The `demo` line creates a safe test folder, `demo_downloads`, with 10 messy files. The
last line opens the app.

In the window: **Choose folder…** → pick `demo_downloads` (or any folder) → choose
**ollama** as the AI provider → **Scan** → check the list → **Apply**. Click
**Undo last batch** to put everything back.

On Windows, type `python` instead of `python3`, and `.venv\Scripts\activate` instead of
`source .venv/bin/activate`.

## 4. Evidence of results (成果證據)

I ran the app on my MacBook Air (Python 3.15) with Llama 3.2 running locally through
Ollama. I used the demo folder: 10 messy files, including an exact copy of an invoice and
a scanned PDF with no text.

**1. Scan:** the app reads the 10 files (shown in Finder on the right) and asks Llama 3.2
about each one.

![The app scanning the demo folder](evidence/Batch-Scan.png)

**2. Review:** the suggestions appear before anything changes: 8 suggestions, 1 duplicate,
and 1 file skipped because it has no text. The bottom line says
"Suggestions from: Ollama · llama3.2".

![The preview with Llama 3.2's suggestions](evidence/Apply-Changes.png)

**3. Apply:** 9 files organized into 6 folders. The scanned PDF (`scan0004.pdf`) was left
alone.

![After Apply: the files sorted into folders](evidence/Final-Result.png)

**4. Undo:** one click put all 9 files back where they were.

![After Undo: 9 files put back where they were](evidence/Batch-Undo.png)

**What the AI suggested** (from the app's undo log):

| Before | After |
| --- | --- |
| `download_27.pdf` | `Assignments/Marketing_Assignment_Deadline_15_Nov.pdf` |
| `download_28.pdf` | `Notes/CS_210_Lecture_7_Week_7.pdf` |
| `lecture_FINAL_v2.pdf` | `Notes/Computer_Networks_Lecture_9_Routing_Algorithms.pdf` |
| `notes.txt` | `Notes/Statistics_101_Week_6_Lecture_Notes.txt` |
| `Untitled-2.txt` | `Notes/Group_Project_Meeting_Notes_3_Nov_2026.txt` |
| `invoice.pdf` | `Bills/Greenview_Student_Hostel_Invoice_Invoice_date_01_Nov_2026.pdf` |
| `document (3).pdf` | `Other/Internship_Application_Form.pdf` |
| `Order_83621.pdf` | `Receipts/Order_83621.pdf` (same name) |
| `invoice (1).pdf` | `Duplicates/invoice (1).pdf`: an exact copy of `invoice.pdf`, found by code |
| `scan0004.pdf` | Left alone: no readable text |

**Bigger test:** I also ran the app on a folder of 47 PDFs copied from my Downloads folder
(research papers and course handouts). The AI renamed and sorted 38 files, the app found
7 exact duplicates and skipped 2 scanned PDFs, and the scan took about 3 minutes.

## 5. Reflection (遇到的問題、解決方法與學習成果)

**Problems and solutions**

| Problem | What I did |
| --- | --- |
| The AI sometimes adds extra text around its JSON answer. | The code finds the JSON part and checks it. If the answer can't be used, keyword rules name that file instead. |
| An AI can make mistakes or invent details. | Every suggestion is shown first, and I can edit or untick it before anything moves. |
| On my first test, Ollama wasn't installed, so the app quietly used the keyword rules. | The status bar showed "AI unavailable". I installed Ollama and Llama 3.2, then scanned again. |
| Llama 3.2 is a small model, so some names were weak: `Order_83621.pdf` kept its unhelpful name, and one name repeats "Invoice". In the bigger test, one paper became `Don.pdf`, and similar papers went into too many different folders. | The preview let me catch these before applying. Next time I would describe each folder in the prompt, or try a larger model. |

**What I learned**
<!-- Rewrite this part in your own words before you submit. -->

- AI output should be treated as a suggestion and checked by code before it is used.
- Clear rules, an example and a fixed JSON format make the model's answers much more consistent.
- A local model keeps files private and costs nothing, but it is less accurate than large cloud models.

**Use of AI tools:** I used an AI assistant (Claude) to help write the code and this
README. I tested the app myself on my Mac, as shown above.

## Files in this repository

| File or folder | What it is |
| --- | --- |
| [`downloads_organizer/`](downloads_organizer/) | The Python code. The AI part is in [`ai/`](downloads_organizer/ai/). |
| [`AI_Downloads_Folder_Organizer.pptx`](AI_Downloads_Folder_Organizer.pptx) | The project slides |
| [`evidence/`](evidence/) | Screenshots of the app running |
| [`requirements.txt`](requirements.txt) | The one package to install (pypdf) |
| [`.env.example`](.env.example) | Example settings for using OpenAI or Anthropic (no real keys) |

No passwords, API keys or tokens are in this repository. Real keys go in a `.env` file,
which is never uploaded.
