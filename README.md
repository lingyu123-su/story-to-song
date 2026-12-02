# Story to Song

把一个人的故事，写成一首说得出口、唱得出来的歌。

从 heartgift 抽取的独立 Python 创作框架，复用访谈、歌词与音乐方向生成、程序校验、模型审核及 Mureka 调用链路。面向伴侣、家人、朋友、师长、宠物，以及写给自己的作品。

提供 Python SDK 和命令行。支持中文、英语、法语、俄语、日语、韩语的访谈与歌词方向。实际演唱效果取决于音乐供应商。

## 快速开始

需要 Python 3.12+、macOS 或 Linux，以及硅基流动和 Mureka 的 API Key。真实运行按供应商规则付费。

~~~sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .

export SILICONFLOW_API_KEY='你的硅基流动密钥'
export MUREKA_API_KEY='你的Mureka密钥'

story-to-song --session runs/first-song start --input examples/story.json
~~~

完成后显示歌名、歌词和音乐方向，审阅内容后继续。

~~~sh
story-to-song --session runs/first-song approve
story-to-song --session runs/first-song generate
story-to-song --session runs/first-song wait
~~~

wait 查询同一个音乐任务，完成后输出歌曲地址。默认每次请求 **1 首**。歌词通过 lyrics 提交，音乐描述通过 prompt 提交。

审核失败时，流程会在预算内重新规划和生成。预算耗尽则保留检查点和错误，供作者调整素材。

## 没想好故事时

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

## 修改和恢复

~~~sh
story-to-song --session runs/first-song status
story-to-song --session runs/first-song continue
story-to-song --session runs/first-song revise --target lyrics --instruction '副歌更短，保留原话，少讲道理'
~~~

revise 支持 all、lyrics、prompt，复用原有范围校验。每次修改后需要重新审阅并执行 approve。旧稿与已完成音乐保存在该会话的历史快照里。

会话写入本地私有目录，每个目录同时只允许一个进程操作。付费请求超时或进程中断且没有确认结果时，停止自动重发，保留待核查状态。见 [运行与接口](docs/usage.md)。

## 核心智能体

| 智能体 | 要解决的问题 | 主要产物 |
| --- | --- | --- |
| 故事访谈 | 这段关系具体珍贵在哪里，作者真正想表达什么 | 具体问题、候选回答、已确认信息覆盖情况 |
| 访谈总结与审核 | 是否保留作者的情感、人物形象、事件细节和音乐期望 | 可编辑总结，或需修正的具体问题 |
| 创作理解 | 由谁说给谁听，核心句、关系和场景如何影响表达 | 创作理解和修改范围 |
| 规划与生成 | 把故事转成能唱的歌词和可执行的音乐设计 | 歌名、分段歌词、音乐方向和演唱参数 |
| 作品审核 | 歌词是否自然、顺口、有情绪变化，音乐方向是否匹配 | 通过结论，或回到规划生成的修正要求 |

阶段由 Microsoft Agent Framework 执行，各阶段有独立提示词与结构化输出。Python 控制路由、预算、原句检查、音乐参数检查和任务恢复。[智能体详细设计](docs/agents.md)。

~~~mermaid
flowchart TD
    A[用户故事和选择] --> B{已有具体故事?}
    B -->|有| U[创作理解]
    B -->|需要帮助| I[访谈提问与信息审核]
    I --> Q[选项确认或自由填写]
    Q --> I
    I --> S[总结与忠实度审核]
    S --> C[作者确认总结]
    C --> U
    U --> P[规划与生成歌词及音乐方向]
    P --> R[程序规则校验]
    R -->|通过| V[模型作品审核]
    R -->|需修正| P
    V -->|未通过且预算充足| P
    V -->|通过| D[作者审阅确认]
    D --> M[Mureka 单首生成]
    M --> T[查询已提交任务]
    T --> O[歌曲结果]
~~~

## Python 接口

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

## 目录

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

## 验证与许可

~~~sh
python -m unittest discover -s tests -t .
pip wheel --no-deps . -w dist
~~~

框架以本地单用户工具交付。接入多人服务时，需要由宿主应用提供身份认证、会话授权、配额和任务调度。接口及恢复机制见[运行说明](docs/usage.md)，阶段职责见[智能体设计](docs/agents.md)。

采用 MIT 许可证。第三方方法的来源与许可见 [第三方声明](THIRD_PARTY_NOTICES.md)。
