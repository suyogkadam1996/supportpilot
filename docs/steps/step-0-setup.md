# Step 0: Set up (no installation on your laptop)

**Goal:** a cloud computer with Python and Postgres running, your API key saved safely, and this code on GitHub.
**Time:** about 45 minutes.

---

## 0.1 Create your accounts

| Account | Link | Why |
|---|---|---|
| GitHub | https://github.com/signup | Hosts your code (your public portfolio) and gives free Codespaces and CI |
| Google AI Studio | https://aistudio.google.com/apikey | Free Gemini API key: the "brain" of the agent |
| Groq (optional) | https://console.groq.com/keys | Backup free LLM, for when Gemini's daily limit runs out |

Click **Create API key** in AI Studio and copy it somewhere safe for a minute.

> **Why API keys are secret:** a key is like a password that lets anyone use your account's quota.
> Never paste it into code, chat, screenshots or commits. Bots scan GitHub for leaked keys within minutes.

## 0.2 Create the repository

1. Go to https://github.com/new
2. Name: `supportpilot`. Visibility: **Public**. Tick **Add a README file**. Click **Create repository**.

> **Why public:** recruiters and interviewers will look at it, and GitHub Actions (CI) is free for public repos.
> Everything in it is fake data, so nothing sensitive is exposed.

## 0.3 Save your key as a Codespaces secret

1. Go to https://github.com/settings/codespaces, then **Secrets**, then **New secret**.
2. Name: `LLM_API_KEY`. Value: your Gemini key. Repository access: select `supportpilot`.
3. Click **Add secret**.

> **Why a secret instead of a file:** GitHub gives the key to your codespace as an environment variable,
> so it never sits in a file that could be committed by mistake. Companies do the same thing
> with "secret managers" (AWS Secrets Manager, Vault, GitHub Actions secrets).

## 0.4 Open a codespace and add the starter files

1. In your repo, click the green **Code** button, then the **Codespaces** tab, then **Create codespace on main**.
   A VS Code editor opens in your browser. This is a Linux computer in the cloud, not your laptop.
2. Drag `supportpilot-starter.zip` from your computer into the **Explorer** panel on the left.
3. Open the terminal (menu ☰, then **Terminal**, then **New Terminal**) and run:

   ```bash
   unzip -o supportpilot-starter.zip && rm supportpilot-starter.zip
   git add . && git commit -m "Step 0-1: starter project" && git push
   ```

   > **Why commit now:** Git saves a snapshot of your work. Small, frequent commits with clear messages
   > show your progress on GitHub, and that is part of what interviewers look at.

4. Press `Ctrl+Shift+P` (Mac: `Cmd+Shift+P`), type **Rebuild Container**, and choose **Codespaces: Rebuild Container**.

   > **Why rebuild:** the codespace was created before `.devcontainer/` existed. Rebuilding reads it and
   > sets up Python 3.12, installs the libraries, and starts Postgres with the fake ShopEase data.

## 0.5 Check everything works

In the terminal, once the rebuild finishes:

```bash
echo ${LLM_API_KEY:0:6}       # should print the first 6 characters of your key
python -m pytest -v           # should show 10 passed
```

> **Why these checks:** the first proves the secret arrived. The tests prove Python, the libraries and
> the database all work, *before* you spend any API quota.

If `LLM_API_KEY` prints nothing: stop the codespace and start it again (secrets load at start-up).

## 0.6 Save your hours

When you finish a session: click **Codespaces** (bottom left), then **Stop Current Codespace**.

> **Why:** the free plan has a fixed number of hours a month. A codespace left running uses them up.
> It also stops by itself after 30 minutes of inactivity.

✅ **Done when:** tests pass, CI shows a green tick on GitHub (the **Actions** tab), and your key is a secret.
Next: [Step 1](step-1-agent-loop.md).
