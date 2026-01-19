# The "Regulate Tech" Workshop: Build Your Own Parliamentary Monitor

**Target Audience:** Tech Policy Professionals & Podcast Listeners
**Time Required:** 30–40 Minutes
**Goal:** Identify which UK MPs are genuinely active on AI policy using a custom-built, transparent AI dashboard.

---

### 🎙️ Welcome, Listeners

You’ve heard us discuss the "Black Box" problem of AI on the podcast. Today, we open the box.

We have built a "Parliamentary Intelligence Suite"—a demonstrator app that took about one day of development time to reach this stage. It’s a **Work In Progress (WIP)** hosted on GitHub. We want you to take it, break it, and rebuild it. The *Regulate Tech* team will keep adding features, but today, we want you to get your hands dirty with the v0.1 alpha.

### 🗺️ The Architecture (How it fits together)

Before we start typing commands, it helps to have a mental map of what we are building. Unlike cloud tools where everything happens on a server in California, this entire system lives on your laptop.
```mermaid
flowchart TD
    subgraph "The Internet (Cloud)"
        API["Parliamentary API<br>(Source of Truth)"]
    end

    subgraph "Your Laptop (Localhost)"
        direction TB
        subgraph "The Dashboard"
            App["Streamlit App<br>(parliament.py)"]
        end
        
        subgraph "The Filing Cabinet"
            DB[("DuckDB<br>Database")]
        end
        
        subgraph "The Brain"
            Ollama[Ollama Service]
            Model["Model File<br>(qwen3:4b)"]
        end
    end

    API ==>|1. Deep Sync| App
    App ==>|2. Save Records| DB
    App <==>|3. Search & Browse| DB
    App -.->|4. Verify Text| Ollama
    Ollama -.->|Load| Model
    Ollama -.->|5. Return Analysis| App

    style API fill:#f9f,stroke:#333,stroke-width:2px
    style App fill:#bbf,stroke:#333,stroke-width:2px
    style Ollama fill:#bfb,stroke:#333,stroke-width:2px
```
* **1. Deep Sync:** The App fetches raw debate data from the official Parliament API.
* **2. Save Records:** It stores them in **DuckDB**, a high-speed database that sits on your hard drive (no internet needed after step 1).
* **4. Verify Text:** When you ask to "Verify," the App sends text to **Ollama**, which loads the **Model** (the "cartridge") to read and analyze it.

---

### 🛠️ Part 1: The Toolbelt (Installation)

*(Time: 15 mins)*

Unlike normal apps where you double-click an icon, we are going to run this from the "Command Line." If you’ve never used it, don’t worry—it’s just a text-based way to talk to your computer.

#### 1. The Command Line Interface (CLI)

The CLI is the "Engine Room" of your computer. throughout this tutorial, when we say "Run this command," you will type the text into this window and hit **Enter**.

* **🪟 On Windows:** Press the `Windows Key`, type **"PowerShell"**, and select it.
* **🍎 On Mac:** Press `Command + Space`, type **"Terminal"**, and hit Enter.

#### 2. The Blueprint (Getting the Code)

We store our code on **GitHub**.

* *Concept:* Think of GitHub as the "Library of Congress" for code. It’s where developers store, share, and track changes to their projects.

You need to get our project files onto your laptop. Choose **one** of the methods below:

* **Option A: The Developer Way (via Git)**
If you already have `git` installed, run this command in your terminal:
```bash
git clone https://github.com/regulate-tech/parliament-intelligence.git
cd parliament-intelligence

```


* **Option B: The Direct Download**
If you don't have git:
1. Go to the GitHub page for this project (link in show notes).
2. Click the green **Code** button and select **Download ZIP**.
3. Unzip the folder on your Desktop.
4. In your terminal, navigate to that folder.
* *Tip:* Type `cd` (space), then drag the unzipped folder into the terminal window and hit Enter.





#### 3. The Engine & The Brain

* **Python (3.11+):** Download from [python.org](https://www.python.org/downloads/). This is the engine that runs the code. *Note: On Windows, check the box "Add Python to PATH" during installation.*
* **Ollama:** Download from [ollama.com](https://ollama.com/).
* *Concept:* Think of **Ollama** as a games console. It doesn't do anything by itself until you insert a cartridge. In AI terms, the "cartridges" are the **Models**.



#### 4. UV

In tech policy, you know the value of containment. We don't want to install software libraries globally where they might break other things. We use **UV**—a modern, fast Python package manager that handles everything for us: creating a sandbox, installing the right Python version, and fetching dependencies.

* *Concept:* **UV** is like a smart assistant that sets up your entire Python environment automatically. It reads a "shopping list" called `pyproject.toml` and fetches everything you need in one command.

**Installing UV:**

**On Windows (PowerShell):**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

After installation, **close and reopen PowerShell** for the changes to take effect.

**On Mac/Linux (Terminal):**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

After installation, either restart your terminal or run:
```bash
source $HOME/.local/bin/env
```

*Check:* Type `uv --version` and press Enter. You should see a version number like `uv 0.5.x`. If you see "command not found", try restarting your terminal.

#### 5. Install Dependencies (The "UV Sync" Step)

Now we use UV to create our sandbox and install all the tools we need (like `streamlit` for the website and `duckdb` for the database).

Run this command from inside the project folder:

```bash
uv sync
```

*What just happened?* UV did several things automatically:
1. Created a `.venv` folder (the sandbox)
2. Installed the correct Python version if needed
3. Downloaded and installed all the required libraries

*Check:* You should see output showing packages being installed. When it's done, you'll see something like "Resolved X packages" and "Installed X packages".

#### 6. Load the Cartridge

Tell Ollama to download the specific brain we need (model `qwen3:4b`).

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
uv run streamlit run parliament.py
```

*Note:* We use `uv run` to execute commands inside our sandbox. This ensures Streamlit uses the correct Python environment with all our installed dependencies.

### 🌐 Part 3: Accessing the Dashboard

*(Time: 2 mins)*

Usually, your browser will pop open automatically. If it doesn't, or if you accidentally close it, you need to manually navigate to the "address" of your new app.

**Look at your terminal.** You will see a message like:

> `You can now view your Streamlit app in your browser.`
> `Local URL: http://localhost:8501`

**Understanding the Address:**

* **`localhost`:** This simply means "this computer right here." If the internet is a global road network, `localhost` is your own driveway. It tells the browser not to go out to the web, but to look for a website hosted *inside* your own laptop.
* **`:8501` (The Port):** Think of your computer as a large apartment block. The "web browser" lives at door 80. Your email lives at door 25. Our new Python app has set up shop at door **8501**. You have to tell the browser specifically to knock on that door.

**To Open:**
Copy `http://localhost:8501` and paste it into your browser (Chrome, Edge, Safari, etc.).

---

### 📥 Part 4: Data Ingestion

*(Time: 5 mins)*

1. Go to the **"📥 Ingestion"** tab.
2. Set the dates to **01/12/2025** to **10/12/2025**.
3. Click **"🚀 Start Deep Sync"**.
* *What's happening?* We are calling the Hansard API. If you were using an online AI, you'd have to pay to upload all this text. Here, it’s free because it's stored in your local `parliament_records.duckdb`.



---

### 🕵️ Part 5: Search, Verify & Audit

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

### 📊 Part 6: The "Who's Who"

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
