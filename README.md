<div align="center">

# 🎶 Story to Song

**有一个故事，怎样把它变成一首歌？**

[🌐 在线体验 heartgift](https://infini-music.top/) · [💡 项目介绍](#the-idea) · [🎧 故事示例](#examples) · [🚀 快速开始](#quick-start)

![Story to Song：把你的故事，唱成歌](docs/images/cartoon-hero.png)

`Python SDK / CLI` · `Microsoft Agent Framework` · `Mureka` · `六种语言`

从不知道怎么讲起，到听见自己的故事。 (｡•̀ᴗ-)✧

</div>

---

<a id="the-idea"></a>

## 💡 有一个故事，如何快速把它变成音乐？

一段一起走过的日子、某个被照顾的瞬间，或者想留给自己的几句话，都可以成为一首歌的起点。但从“我有个故事”到真正听见它，往往有两个难点：不知道从哪里讲起，以及不知道怎样把故事写成有音乐性的作品。

Story to Song 用两个智能体连接这段过程：先帮助作者把心意讲具体，再把确认过的故事转化为歌词、音乐提示词，交给音乐模型生成歌曲。提供 Python SDK 和命令行，支持中文、英语、法语、俄语、日语和韩语。

![项目总览：从故事到歌曲](docs/images/project-overview.png)

### 💬 难点一：没有思路，不知道从哪里讲起

“我想写一首歌”，不等于已经知道该讲哪件事。泛泛地问“你有什么感受”，也很难得到只有这个人才会说出来的故事。

**🗣️ 访谈智能体**根据关系、场景和已经提供的信息，逐步问出具体、实际、可以回答的问题。每道问题既提供候选答案，也允许自由填写；选项经作者选择后才成为已确认的素材。

访谈围绕想表达的情感、人物的性格与习惯、一两件印象深刻的小事，以及时间、地点、人物互动和音乐期望展开。智能体一边提问，一边审核信息是否足够；足够时整理成完整故事，交给作者补充、修改和确认。

> 💬 **提问 → 信息审核 → 补充或总结 → 作者确认**

已经有具体故事？也可以跳过访谈，直接进入创作。

![访谈智能体：把模糊的心意变成具体故事](docs/images/interview-agent.png)

### ✍️ 难点二：把故事写成忠实、自然、有音乐性的表达

把故事换成押韵的句子，并不等于写成了一首歌。歌词需要保留作者真正想说的话，也需要自然的语气、鲜活的表达、主副歌的分工，以及可以随音乐展开的节奏和情绪；音乐提示词则需要把这些意图转成可执行的声音设计。

**🎼 创作智能体**先理解故事、说话人、表达对象、关系与场景，再统一规划和生成歌名、歌词与音乐方向：

- 🧭 **忠实于故事与心意**：参考作者确认的人物和事件，保留指定的核心句；允许诗性表达，避免把新编的共同经历写成作者的真实回忆。
- ✨ **自然且有创意**：用具体动作与意象承载感情，减少套话、说教和素材复述，让歌词像作者想说的话。
- 🎵 **具有音乐性**：安排曲式、韵脚、句长、呼吸与复唱，让主歌、副歌及后续段落形成情绪流动。
- 🎛️ **给出音乐提示词**：设计风格、节奏、乐器职责、人声和段落能量。歌词与音乐提示词独立传递，不把歌词塞进 prompt。

生成后，程序校验确定性的结构与参数，模型审核表达和音乐设计；发现问题则在预算内返回规划与生成阶段修正。作者可以继续修改歌词和音乐方向，确认后才提交 Mureka 生成音乐。

> 🎼 **理解 → 规划生成 → 校验与审核 → 作者确认 → 音乐生成**

审核未通过时，在预算内继续返工。最终仍由作者判断：这首歌，是否表达了自己的心意？

![创作智能体：从故事到歌词与音乐方向](docs/images/creation-agent.png)

---

<a id="examples"></a>

## 🎧 三个故事，三种表达

写给家人、写给老朋友，也可以写给自己。下面是已有作品的实际生成片段。

<details>
<summary>📖 关于示例素材与输出</summary>

下面的素材取自公版诗作的抒情场景，不把诗中经历直接当作诗人传记事实。核心句为示例创作要求，不是原诗引文。歌词是此前实际生成稿的副歌摘录，未手工改写。输入文件已整理成可直接运行的示例；重新生成的结果可能不同。

</details>

### 🧵 01 · 写给母亲｜把牵挂带在身边

**灵感来源**：孟郊《游子吟》　｜　**音乐选择**：民谣

《游子吟》的游子回想临行时母亲密密缝衣，担心他迟迟不归。我现在想感谢她把牵挂缝进衣服，珍惜这份照顾。

**想唱进歌里的话**：每一针每一线，我都带在身边。

**🎵《针脚里的远行》** · 副歌摘录

> 每一针每一线，我都带在身边。<br>
> 风雨再大也裹着你的挂念<br>
> 翻过的山都像你温柔针脚<br>
> 把家轻轻缝进我衣衫

[📄 查看可运行输入](examples/family.json)

### 🥂 02 · 写给老朋友｜今晚先别说再见

**灵感来源**：杜甫《赠卫八处士》　｜　**音乐选择**：爵士

《赠卫八处士》中分别多年后重逢，烛光下感慨彼此变化。朋友的孩子已经长大，问我从哪里来，夜雨中剪春韭，端上黄粱。我珍惜战乱岁月里仍能坐下吃饭聊天的亲近。

**想唱进歌里的话**：今晚先别说再见。

**🎵《先别说完》** · 副歌摘录

> 今晚先别说再见。<br>
> 茶再续满，灯再拨亮一点<br>
> 风雨还远，趁炉火还暖<br>
> 让这一夜慢慢走远

[📄 查看可运行输入](examples/friendship.json)

### 🌿 03 · 写给自己｜不急着解释的傍晚

**灵感来源**：陶渊明《饮酒·其五》　｜　**音乐选择**：Bossa Nova

《饮酒》其五中住在人境而心远，采菊东篱下，悠然见南山，山气日夕佳、飞鸟相还。我想记住一个不急着解释的傍晚，轻松自处，别写成教别人放下。

这个示例没有预设核心句，留给智能体组织表达。

**🎵《不急着解释的傍晚》** · 副歌摘录

> 不急着解释这个傍晚<br>
> 看远山轻轻落在天边<br>
> 心远不必赶路，自在就在身边<br>
> 轻轻把这一刻收好，就很好

[📄 查看可运行输入](examples/self.json)

<details>
<summary>⌨️ 用这三个示例开始创作</summary>

安装并配置密钥后，可以用任意一个输入文件开始创作：

~~~sh
story-to-song --session runs/family start --input examples/family.json
story-to-song --session runs/friendship start --input examples/friendship.json
story-to-song --session runs/self start --input examples/self.json
~~~

这些命令会调用真实模型并产生供应商费用；歌词和音乐方向仍需审阅，音乐生成前仍需执行 `approve`。

</details>

---

<a id="quick-start"></a>

## 🚀 快速开始

**准备好**：Python 3.12+ · macOS / Linux · 硅基流动与 Mureka API Key

### ① 安装、配置并开始创作

真实运行按供应商规则付费。

~~~sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .

export SILICONFLOW_API_KEY='你的硅基流动密钥'
export MUREKA_API_KEY='你的Mureka密钥'

story-to-song --session runs/first-song start --input examples/story.json
~~~

### ② 审阅内容，确认后生成歌曲

完成后显示歌名、歌词和音乐方向，审阅内容后继续。

~~~sh
story-to-song --session runs/first-song approve
story-to-song --session runs/first-song generate
story-to-song --session runs/first-song wait
~~~

wait 查询同一个音乐任务，完成后输出歌曲地址。默认每次请求 **1 首**。歌词通过 lyrics 提交，音乐描述通过 prompt 提交。

审核失败时，流程会在预算内重新规划和生成。预算耗尽则保留检查点和错误，供作者调整素材。

### 💬 还没想好故事？先聊一聊

~~~sh
story-to-song --session runs/interview start --interview --input examples/interview.json
story-to-song --session runs/interview answer --option 2
story-to-song --session runs/interview answer --text '这里写自己的经历，也可以补充选项没有提到的内容'
~~~

每次只展示一道具体问题和五个候选回答。每道问题都可自由填写，选项被选中后才算作者确认的经历。重复 answer，直到得到完整总结。上述回答只是交互示范，应按实际问题填写。

~~~sh
story-to-song --session runs/interview confirm-brief
~~~

也可用 confirm-brief --story-file my-brief.txt 将总结替换为自己编辑的内容。

### 🔄 想再调整？接着改，也能随时恢复

~~~sh
story-to-song --session runs/first-song status
story-to-song --session runs/first-song continue
story-to-song --session runs/first-song revise --target lyrics --instruction '副歌更短，保留原话，少讲道理'
~~~

revise 支持 all、lyrics、prompt，按修改范围保留其余内容。每次修改后需要重新审阅并执行 approve。旧稿与已完成音乐保存在该会话的历史快照里。

会话写入本地私有目录，每个目录同时只允许一个进程操作。付费请求超时或进程中断且没有确认结果时，停止自动重发，保留待核查状态。见 [运行与接口](docs/usage.md)。

---

## 🧩 开发者指南

<details>
<summary>🧠 展开：两个智能体的内部阶段</summary>



| 智能体 | 阶段 | 主要产物 |
| --- | --- | --- |
| 访谈智能体 | 具体提问与信息审核 | 问题、候选回答、已确认的信息 |
| 访谈智能体 | 总结与忠实度检查 | 可编辑的故事总结，交由作者确认 |
| 创作智能体 | 创作理解 | 说话人、对象、核心心意与修改范围 |
| 创作智能体 | 规划与生成 | 歌名、分段歌词、音乐方向和演唱参数 |
| 创作智能体 | 校验、审核与返工 | 通过结论，或具体修正要求 |

各阶段由 Microsoft Agent Framework 执行，使用独立提示词和结构化输出。Python 控制路由、预算、原句检查、音乐参数与异常恢复。详细设计见[智能体设计](docs/agents.md)。

</details>

<details>
<summary>🐍 展开：Python SDK 接口</summary>



~~~python
import json
from story_to_song import SongWorkflow
from story_to_song.storage import session_lock

with session_lock("runs/python-song") as directory:
    workflow = SongWorkflow(directory)
    if workflow.state is None:
        with open("examples/story.json", encoding="utf-8") as source:
            workflow.start(json.load(source))
    workflow.run()
    print(workflow.state["phase"])
~~~

应用通过 state 渲染问题、总结和终稿，由作者操作调用 answer、confirm_brief、approve、generate 和 poll。可注入自定义 Gateway。

</details>

<details>
<summary>🗂️ 展开：项目目录</summary>



~~~text
src/story_to_song/
  workflow.py       会话编排、人工确认、恢复和歌曲任务
  gateway.py        隔离的供应商进程
  storage.py        私有检查点与进程锁
  cli.py            命令行交互
  engine/
    agents/         创作状态机、结构契约、规则和提示词
    creations/      输入选项和语言规范
    generations/    Mureka API 适配与输入校验
    model_retry.py  有界 HTTP 重试
examples/           合成故事与空白访谈示例
tests/              编排、规则、隔离和 SDK 契约回归
~~~

</details>

<details>
<summary>🧪 展开：本地测试与构建</summary>



~~~sh
python -m unittest discover -s tests -t .
pip wheel --no-deps . -w dist
~~~

框架以本地单用户工具交付。接入多人服务时，需要由宿主应用提供身份认证、会话授权、配额和任务调度。接口及恢复机制见[运行说明](docs/usage.md)，阶段职责见[智能体设计](docs/agents.md)。

</details>

---

## 🤝 许可与致谢

采用 [MIT 许可证](LICENSE)。第三方方法的来源与许可见[第三方声明](THIRD_PARTY_NOTICES.md)。

<div align="center">

**愿每个值得记住的故事，都能被轻轻唱出来。** ♡

</div>
