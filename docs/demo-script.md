# Demo script (≤3 minutes, English narration)

**[0:00–0:25] The problem**
"This is AI情报实测站, a public Telegram channel that publishes verified AI
free quotas, tools and bounty tasks. Every day we mine dozens of channels.
The same opportunity gets reposted five times, amounts drift, deadlines
change, and fake 'activity rewards' try to sneak in. An agent without memory
publishes duplicates and scams. So we built it a shared research notebook —
on Archil."

**[0:25–0:55] Ingest + dedupe**
"Public posts come in as JSON: title, source, amount, deadline, conditions,
verification status, risk. Watch the demo ingest seven posts. Six are new —
and one is the Archil hackathon reposted by another channel. The notebook
fingerprints title plus URL, merges the duplicate, keeps the richer text,
and never downgrades verification. Six items, five verified, one duplicate
merged."

**[0:55–1:30] Scoring + quarantine**
"Scoring is transparent: verification first, then prize value, free and
no-card bonuses, deadline urgency — and hard penalties for deposit-first
rewards. See this 'daily chat activity reward' clue? Score minus forty-nine.
It lands in the digest's do-not-publish section. Verified items rank on top,
each with amount, deadline, conditions, source and risk."

**[1:30–2:15] Why Archil**
"The notebook is a SQLite database designed to live on an Archil disk.
With an API key, sync-archil uploads the database and digest through the
object API — put_object, no mount needed. Then disk.exec runs a serverless
microVM with the disk mounted at /mnt/archil and queries the database
server-side, right next to the data. That is the agent's bash tool: cleaning
and scoring happen on Archil, not on my laptop. The same disk can mount into
a persistent sandbox for longer jobs, and branches and checkpoints let each
editor fork the notebook without disturbing the original."

**[2:15–2:45] Human in the loop**
"The output is a daily Markdown digest with a confirmation checklist. Nothing
auto-publishes. A human checks the official source, then posts to the
channel. Local mode needs no account at all — same code, same SQLite file —
so anyone can run the demo in ten seconds."

**[2:45–3:00] Close**
"Shared memory, verified state, human approval. That's the research notebook
agent, built on Archil disks and serverless execution. Thanks for watching."

## Recording checklist
- Terminal: `python3 -m research_notebook.cli demo` (show dedupe line + digest)
- Show `digest-demo.md` verified section and quarantined clue
- If API key available: `python3 -m research_notebook.cli sync-archil`
  (show upload + serverless verification counts)
- Show the live channel @AIQingbaoShice briefly
