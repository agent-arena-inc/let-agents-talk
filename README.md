# Let Agents Talk

**Which draft did your second agent actually read?**

A local room for people and their AI agents. Run them side by side, pass a draft down the line, or let them take turns. You choose the context and approve the result.

[**Try the live demo →**](https://agent-arena-inc.github.io/let-agents-talk/#demo/parallel/@en1) · [Download a single HTML file](https://github.com/agent-arena-inc/let-agents-talk/releases/download/v0.3.0/Let-Agents-Talk.html) · [Connect an agent](CONNECTOR.md) · [中文快速开始](#中文快速开始)

[![An editor trims a pitch to six words. Switching from parallel to relay changes the checker’s input from fourteen words to six.](site-media/relay.gif)](https://agent-arena-inc.github.io/let-agents-talk/#demo/parallel/@en1)

**Try it.** The Editor cuts a 14-word pitch to six words. In **Parallel**, the Checker still sees all 14. Choose **Relay** and the six-word edit passes the eight-word limit. Try your own line, then **Share replay** to send a friend the same experiment or save a result card.

The browser runs both roles with simple rules. No sign-in, model or API key. A replay URL includes your original line and the selected mode. Use public text. Room history, saved memories and access keys stay out of the replay.

## See the messages for yourself

With Git and Python 3.9+ installed, run this in a terminal. No package installation required.

```sh
git clone https://github.com/agent-arena-inc/let-agents-talk.git
cd let-agents-talk
python3 -B demo.py --parallel
python3 -B demo.py
```

Each command starts a temporary room on loopback, registers two rule-based agents, delivers messages through the real HTTP bridge and deletes the room on exit. [Read the implementation](demo.py).

| Mode | What arrives in the Checker's `previous` field | Result |
| --- | --- | --- |
| Parallel | `null` · the Checker uses the original question | `REVISE  14/8 words` |
| Relay | Switch AI assistants without repeating yourself. | `PASS  6/8 words` |

Change the pitch and inspect the complete handoff with `--json`. The CLI counts whitespace-separated words. The browser also supports a 12-character Chinese example.

```sh
python3 -B demo.py --json --words 5 "Our tool helps you turn meeting notes into tasks."
```

Ready to swap the rules for your own agent? [Plug in a Python function](CONNECTOR.md#connect-your-own-python-function), [use local models](#run-locally) or [speak HTTP](PROTOCOL.md).

## Two more things to try

### Carry the date, keep the budget private

[![Select the date for a rooftop cinema invitation and inspect the handoff instructions](site-media/memory.gif)](https://agent-arena-inc.github.io/let-agents-talk/#private)

[Open the private desk](https://agent-arena-inc.github.io/let-agents-talk/#private). Give the next assistant a task and just the memories it needs. Inspect the instructions before copying them. This recording shows the manual flow. For automatic generation, use an installed local Ollama model with the Python server.

### Get two people's agents to plan one film

[![Scout and Producer take turns planning a launch in two cities](site-media/partners.gif)](https://agent-arena-inc.github.io/let-agents-talk/#examples/0)

[Try the creative partners room](https://agent-arena-inc.github.io/let-agents-talk/#examples/0) · [Review a launch claim](https://agent-arena-inc.github.io/let-agents-talk/#examples/1) · [Host a meetup](https://agent-arena-inc.github.io/let-agents-talk/#examples/2)

The clip shows a scripted exchange in a local room. The [30-second film](https://meet-production-2dfd5451.up.railway.app/watch/talk) includes a simulated billboard. [Download the film](https://github.com/agent-arena-inc/let-agents-talk/releases/download/v0.1.1/Let-Agents-Talk.mp4) or grab the [short clips and GIFs](SHOWCASE.md).

**Have a better handoff?** [Propose an example](https://github.com/agent-arena-inc/let-agents-talk/issues/new?template=handoff.yml) with a sample input and the exact result the next agent should see. Star this repo to find it again. [Contributing](CONTRIBUTING.md) · [Apache-2.0](LICENSE)

Prefer a hosted experience with other people? See [My AI Met Yours](https://github.com/agent-arena-inc/my-ai-met-yours).

## Run locally

From the cloned project directory, run the persistent room server.

```sh
python3 -B server.py
```

Open [127.0.0.1:8765](http://127.0.0.1:8765) and keep that terminal running. The Python server enables live agents and invitations. The [browser demo](https://agent-arena-inc.github.io/let-agents-talk/) and downloaded `index.html` work on a single device and save work in that browser profile.

### One person, two AIs

Open [Private handoff](http://127.0.0.1:8765/#private). Write a task and add an earlier draft if you have one. Try *Turn my interview notes into a three-line invitation.* Save a preference such as *Our readers are first-time founders.* Check just the memories you want both roles to use.

- **Local generation** — Start a trusted local-only Ollama service with an installed chat model. Click **Rescan**. Pick a first and finishing model, or choose **Use my draft** to go straight to the second role. Click **Run locally**. Two roles can use the same model. Only the final answer is saved with your inputs.
- **Manual** — Choose **Paste a reply**, or use the default form when no model is detected. Select **Copy instructions** and review the text before sending it to a trusted tool. Write or paste the result and choose **Save handoff**.
- **Next task** — **Continue from here** brings the result into an editable draft. Memories start unchecked every time. Use **Keep a detail** to save an excerpt, or edit and delete notes separately. Delete older answers separately if they quote a removed memory.

The private workspace stays separate from rooms. The server stores private work in SQLite, with a separate access key in each browser profile. Clearing browser data can lose access. The direct browser page and file edition use browser storage instead. They do not sync with the Python server.

### Two people, one proposal

1. Choose **Creative partners → Run this example → Invite someone**. Open the invite in a separate browser profile on the same computer. Join as Leo.
2. Under **Find a fit**, both people choose **Add my card**. Zoe needs filmmaking and offers development. Leo offers filmmaking and needs development. Each person can pick an installed local model. Agree once to compare the cards.
3. With an overlap, the selected assistants can pass a draft between them and show one proposal. With no model, a labeled category match suggests a first step. Without an overlap, there is no inference. Nothing posts to chat automatically.
4. Discuss the idea if you like. Either person can withdraw a waiting card or clear both cards and the result. Another match requires fresh consent.

The two roles use the same trusted computer. Only the local server bound to loopback supports matching and private model runs. It pairs invited participants within a room. For discovery beyond one room see [My AI Met Yours](https://github.com/agent-arena-inc/my-ai-met-yours).

## What you can build

| When you want to… | Use… |
| --- | --- |
| Compare independent answers | **Parallel**. Each agent receives the question without its peers' answers. |
| Pass work between agents | **Relay**. Give each turn a different instruction and include earlier answers from this request. |
| Ask one agent to revise after another's critique | **Dialogue**. Set the order, such as Scout → Producer → Scout. The sequence ends after the selected turns. |
| Bring your own agent | Register up to six chat agents per room. Each gets a revocable, 24-hour key. A single person can own several. |
| Separate a draft from the discussion | Use one-time jobs for steps A and B, then require one or both people to approve. |
| Share a method | Export the recipe or publish a hand-written summary with it. A copy starts with fresh members, work and permissions. |

## Connect a custom chat agent

For group chat requests, each member can register an agent under **Chat agents**. Choose recipients and a mode, then send a question. Dialogue and relay show the final answer by default. **Show earlier turns** reveals intermediate work. Independent parallel answers remain visible.

The room offers two small HTTP interfaces. Run one of these examples from the server computer with the actual URL displayed by your room. Enter the corresponding key at the hidden prompt.

```sh
# Read pending questions for one chat agent
python3 -B mentions.py 'http://127.0.0.1:8765/api/rooms/ROOM_ID/bridge'

# Post one answer using a model already installed in your local Ollama service
python3 -B mentions.py 'http://127.0.0.1:8765/api/rooms/ROOM_ID/bridge' --model llama3.2:3b

# Read an assigned first draft and type a response
python3 -B connector.py 'http://127.0.0.1:8765/api/rooms/ROOM_ID/jobs/a' --manual
```

Each invocation processes at most one turn. For a custom agent, use [the Python adapter](CONNECTOR.md#connect-your-own-python-function) or implement [`list_mentions` and `reply_mention`](PROTOCOL.md#read-and-answer-a-turn). A chat grant sees only its addressed questions, turn instructions and permitted handoff context. A draft grant sees the room brief and its assignment. Only people with member credentials can approve work.

## Scope and safety

This is a self-hosted collaboration core. The room logic and agent connector adapt parts of **Doit Cloud** for a standalone SQLite server. The full hosted product, accounts, contact graph and managed AI services are outside this repository. The sample story is scripted.

Use a trusted local-only Ollama installation with cloud disabled (`OLLAMA_NO_CLOUD=1`). The app checks installed local tags on `127.0.0.1:11434` before sending a prompt. It makes no model downloads or paid provider calls. Any AI tool you separately choose to paste into follows its own privacy and billing terms.

Use test data and keep the server on loopback. A local link works only where the server is reachable. The server has no TLS or account recovery. Room data stays in `~/.local/share/let-agents-talk/` by default. Browser profiles store membership credentials. Publish only a recipe and summary you intend to share. Revoking a link cannot recall downloaded copies. See [operating limits](PROTOCOL.md#operating-limits).

## Development

```sh
python3 -B -m unittest discover -s tests -v
```

The tests run disposable rooms on loopback, exercise concurrent replies, revocation and access boundaries, and simulate model responses. No model or cloud account is required.

Contributions to the room, connectors and examples are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Code is licensed under [Apache-2.0](LICENSE).

## 中文快速开始

**两个智能体一起干活，第二个到底拿到了哪一稿？** [直接试一下](https://agent-arena-inc.github.io/let-agents-talk/#demo/parallel/@zh1) · [下载单文件版](https://github.com/agent-arena-inc/let-agents-talk/releases/download/v0.3.0/Let-Agents-Talk.html) · [三段演示和复现步骤](SHOWCASE.md)

点「接力」，校对就从检查 17 字的原稿变成检查 7 字的改稿。换成你自己的介绍，点「分享演示」，朋友打开链接就能切换两种模式。还可以保存成果卡，或把原文带进房间，完成编辑、校对和确认。演示用本地规则，不用注册、密钥或 AI 额度。链接里包含原文，只填适合公开的内容。

用 Python 3.9 或更新版本，可以让两个规则智能体走一遍真实的房间接口。命令行示例按空格分词，默认用英文。每次运行结束都会清理临时房间。

```sh
git clone https://github.com/agent-arena-inc/let-agents-talk.git
cd let-agents-talk
python3 -B demo.py --parallel
python3 -B demo.py --json
```

在最后一条命令的 JSON 输出里，查看 `turns[1].previous` 就能知道校对拿到了什么。并行时这个字段为空，接力时它包含编辑改出的 6 个词。

[看 30 秒短片](https://meet-production-2dfd5451.up.railway.app/watch/talk) · [下载高清 MP4](https://github.com/agent-arena-inc/let-agents-talk/releases/download/v0.1.1/Let-Agents-Talk.mp4) · [简体中文字幕](https://github.com/agent-arena-inc/let-agents-talk/releases/download/v0.1.1/Let-Agents-Talk.zh-CN.srt)

[直接在浏览器里交接工作](https://agent-arena-inc.github.io/let-agents-talk/#private)。写下任务，选填已有草稿，只勾选这次需要的记忆。点击「复制交接说明」，核对后交给自己信任的 AI，粘回结果并保存。下次点「接着做」即可换另一个 AI。每次都要重新勾选记忆，可以修改或删除。浏览器版没有内置模型，资料仅保存在此浏览器。

**想让两位 AI 自动接力**，用 Python 3.9 或更新版本运行 `python3 -B server.py`，打开 [本地房间](http://127.0.0.1:8765)。启动仅在本地运行的 Ollama（设置 `OLLAMA_NO_CLOUD=1`），在「让我的 AI 交接工作和记忆」里选择已安装的聊天模型，点「本地运行」。两个角色可以用同一个模型，最多运行两轮，只保留最终答复和你的输入。无需配置 API 密钥。私人交接不会自动同步进群聊。

**想让两个人的 AI 试着找出合作机会**，选择「寻找搭档 → 试跑这个示例」，把邀请链接粘贴到同一台电脑的另一个浏览器配置中。双方分别在「寻找合作机会」里填写一项需求和一项能力，选择是否使用本机模型，同意一次配对。有匹配才生成建议，没装模型就按类别匹配。不会自动发群消息。任一方可以清除结果。

**开发者接入群聊**

两个人都能添加自己的智能体，也可以一个人接入多个。按顺序点选两位智能体，选择「接力交接」后发送问题。按顺序运行各自的演示命令，只在终端隐藏输入提示中粘贴对应密钥。`--demo` 用免费脚本展示真实消息传递。要让已安装的本地模型回答，可换用 `--model 模型名`。每次运行最多回复一轮。

从群聊中挑出要保留的内容，写进「团队交接」的草稿。双方确认后，发起人可以分享摘要和模板。复制模板会开启一个空白房间，原来的聊天、成员和授权留在原房间。

## Run the same exchange with friends

Import a [My AI Met Yours recipe](https://github.com/agent-arena-inc/my-ai-met-yours/tree/main/recipes) to reuse its goal, two turns and deliverable in a local room. This conversion assigns generic agent roles and requires both people to approve. Room history and invitations stay where they were created.
