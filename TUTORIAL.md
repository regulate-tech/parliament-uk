# The "Regulate Tech" Workshop: Build Your Own Parliamentary Monitor

**Target Audience:** Tech Policy Professionals & Podcast Listeners

**Time Required:** 30–40 Minutes

**Goal:** Identify which UK MPs are genuinely active on AI policy using a custom-built, transparent AI dashboard.

---

### 🎙️ Welcome, Listeners

You’ve heard us discuss the "Black Box" problem of AI on the podcast. Today, we open the box.

We have built a "Parliamentary Intelligence Suite"—a demonstrator app that took about one day of development time to reach this stage. It’s a **Work In Progress (WIP)** hosted on GitHub. We want you to take it, break it, and rebuild it. The *Regulate Tech* team will keep adding features, but today, we want you to get your hands dirty with the v0.1 alpha.

**Why build this locally?**
We *could* have just sent all this data to an online giant like ChatGPT or Claude. However, doing so makes it hard to see *exactly* how the decision is made. By running this locally:

1. **No Hallucinations:** You see the raw Hansard data enter the system.
2. **No Black Box:** You control the prompt and the temperature.
3. **Privacy:** No sensitive policy searches leave your laptop.

---

### 🛠️ Part 1: The Toolbelt (Installation)

*(Time: 15 mins)*

Unlike normal apps where you double-click an icon, we are going to run this from the "Command Line." If you’ve never used it, don’t worry—it’s just a text-based way to talk to your computer.

#### 1. The Command Line Interface (CLI)

The CLI is the "Engine Room" of your computer. It allows you to issue direct commands without graphical buttons getting in the way. Throughout this tutorial, when we say "Run this command," you will type the text into this window and hit **Enter**.

* **🪟 On Windows:** Press the `Windows Key`, type **"PowerShell"**, and select it. You will see a blue or black window with a blinking cursor.
* **🍎 On Mac:** Press `Command + Space`, type **"Terminal"**, and hit Enter. You will see a white or black window.
* **🐧 On Linux:** You likely already know this! (Usually `Ctrl+Alt+T`).

*Tip: To select the folder where you downloaded our code, type `cd` followed by a space, then drag the folder icon from your desktop into the terminal window. It will auto-fill the path. Hit Enter.*

#### 2. The Engine & The Brain

* **Python (3.11+):** Download from [python.org](https://www.python.org/downloads/). This is the language our tool is written in. *Note: On Windows, check the box "Add Python to PATH" during installation.*
* **Ollama:** Download from [ollama.com](https://ollama.com/).
* *Concept:* Think of **Ollama** as a games console (like a PlayStation). It doesn't do anything by itself until you insert a game cartridge. In AI terms, the "cartridges" are the **Models**.
* *The Model:* We will use a model called `qwen3:4b`. It is a small, efficient file that plugs into Ollama to give it intelligence. You can swap this out for other models (like Llama3 or TinyDolphin) just by changing one line of text.



#### 3. The Sandbox (Virtual Environment)

In tech policy, you know the value of containment. We don't want to install software libraries globally where they might break other things. We use a **Virtual Environment (venv)**—a self-contained sandbox for this specific project.

**On Windows (PowerShell):**

```powershell
python -m venv venv
.\venv\Scripts\activate

```

**On Mac/Linux (Terminal):**

```bash
python3 -m venv venv
source venv/bin/activate

```

*Check:* You should see `(venv)` appear at the start of your command prompt line. You are now inside the sandbox.

#### 4. Install Dependencies

We need to equip our sandbox with specific tools (like `streamlit` for the website and `duckdb` for the database). These are listed in the `requirements.txt` file.

Run this command in your CLI:

```bash
pip install -r requirements.txt

```

#### 5. Load the Cartridge

Tell Ollama to download the specific brain we need.

```bash
ollama pull qwen3:4b

```

---

### ⚙️ Part 2: Configuration & The "Debug" View

*(Time: 5 mins)*

Before we launch, let's look at the controls. Open the file `config.toml` in any text editor (Notepad, TextEdit, or VS Code).

You will see a section called `[llm]`:

```toml
[llm]
debug_mode = true       # <--- THIS IS KEY
num_thread = 2

```

**The Debug Flag:**
We have set `debug_mode = true` by default.

* **Off (`false`):** The app looks like a slick, finished product.
* **On (`true`):** The app shows you the "working out." You will see the raw "cURL" commands it sends to the AI, and the raw JSON data it gets back.
* *Why this matters:* For policy professionals, this is how you audit an algorithm. You can see exactly what question the AI was asked.

**Save the file** if you made any changes. Now, run the app from your CLI:

```bash
streamlit run parliament.py

```

Your browser should open to `http://localhost:8501`.

---

### 📥 Part 3: Data Ingestion

*(Time: 5 mins)*

1. Go to the **"📥 Ingestion"** tab.
2. Set the dates to **01/12/2025** to **10/12/2025**.
3. Click **"🚀 Start Deep Sync"**.
* *What's happening?* We are calling the Hansard API. If you were using an online AI, you'd have to pay to upload all this text. Here, it’s free because it's stored in your local `parliament_records.duckdb`.



---

### 🕵️ Part 4: Search, Verify & Audit

*(Time: 10 mins)*

This is where the `debug_mode` shines.

1. Go to **"🔍 Search & AI Verify"**.
2. Search for: `artificial intelligence`.
3. Select **5 checkboxes** from the results.
4. Click **"🤖 AI Verify Selected"**.

**👁️ Look at the Debug Logs:**
Because debug mode is on, a box will expand showing:

1. **Outbound Call:** The exact prompt sent to Ollama.
* *Read it:* "This is content returned from a search... Check that it really does relate...".
* *Insight:* You can see we are explicitly telling the AI to be skeptical (asking for >50% confidence).


2. **Inbound Response:** The raw JSON reply from the model.
* *Read it:* `{"recommended": true, "comment": "..."}`.
* *Audit:* Did the AI follow instructions? Did it hallucinate? The raw log tells the truth.



---

### 📊 Part 5: The "Who's Who"

*(Time: 5 mins)*

Finally, let's see the aggregate results.

1. Go to **"👥 Member Insights"**.
2. Filter for the topic `artificial intelligence`.
3. Click on an MP to read their verified contributions.

You now have a list of MPs who aren't just *saying* "AI"—they are making relevant points about it, verified by your own local model.

---

### 🧠 Recap & Next Steps

You have successfully:

1. **Audited the Code:** By checking `config.toml` and understanding the prompt.
2. **Audited the Execution:** By watching the Debug logs in real-time.
3. **Owned the Data:** By keeping everything on your local machine.

**Where to go from here?**

* **Modify the Prompt:** Open `config.toml` and change `default_prompt`. Try asking the AI to look for "Negative Sentiment" or "Budgetary Concerns" instead of just relevance.
* **Fork the Repo:** Go to the GitHub link provided in the show notes. This is a community project—if you improve the prompt or add a "Lords vs Commons" chart, submit a Pull Request!

*Tune in next week to "Regulate Tech" where we try to break this model with adversarial examples!*