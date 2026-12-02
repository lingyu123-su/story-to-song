# 核心智能体设计

## 产品判断

定制歌曲应能让接收者认出送礼人的心意。姓名与关系提供语境，决定作品的是作者确认的具体事件、人物特点、当时反应与现在想说的话。

爱与珍视包含亲情、友情、敬爱、感激、自我关怀和纪念。表达强弱符合关系、场景和用户语气。审核关注自然、可唱、核心句遵循和情绪流动，避免把创作要求唱进歌词。

## 故事访谈

入口为 SongWorkflow.start(direction, interview=True)。

首道情感问题由本地直接显示。interview_guided 从用户回答后开始，每轮同时判断信息是否足够并决定下一个具体问题。输入包含关系、场景、语气、已确认回答和覆盖情况。GuidedTurn 约束结构化输出。

| 信息 | 判断重点 |
| --- | --- |
| emotion | 作者本人想表达的情感与态度 |
| portrait | 对方性格、习惯、特点或常说的话 |
| event | 印象深刻的事情及发生经过 |
| event_detail | 能看见人物互动的细节 |
| time / place / people | 必要时补充时间、地点和参与者 |

每道问题有五个候选答案，同时支持自由输入。具体经历候选被选中后才成为素材，程序核对信息引用只能落到用户回答。时间、地点、人物可选择暂不补充。

会话最多收集十二次回答，实际轮次由已提供内容决定。直接故事入口可跳过访谈。主要实现为 engine/agents/interview/guided.py 和 prompts/interview_guided.md。

## 总结与忠实度审核

interview_guided_summary 将回答统一改写为界面语言的第一人称总结，包含真实场景、独特细节、作者心情、音乐期望和明确限制。

interview_summary_check 检查增写、遗漏、语义变化与范围错误。具体问题引用总结片段和用户回答。失败时重新总结，最多修复两次。作者通过 confirm_brief 确认或改写后进入作词。

引用核对用于保护用户意图，歌词写作仍允许感官意象、比喻和故事化展开。

## 理解与修改范围

understanding 根据故事、关系、场景、语气和音乐选择建立创作理解。首次直写走理解后进入规划，减少重复问答。修改时通过 target 指定 all、lyrics、prompt，范围不清时可暂停追问，最多五道问题。

lyric_message 是必须放进歌词的核心句。原句遵循、语言一致性和翻译绑定由专门规则处理。用户文本进入固定提示词的数据区，不能改变模型路由、预算或执行工具。

实现集中在 service.py、context.py、contracts.py 和 core_translation.py。

## 规划与生成

planning_generation 一个阶段生成歌名、曲式、歌词和音乐方向。歌词先以结构数组生成，再渲染成音乐模型使用的分段文本。

写作方法关注副歌记忆点、反复唱的价值、韵脚、句长、呼吸和自然语序。主歌呈现人物与事件，副歌集中表达心意，桥段或末遍副歌推进情绪。各段字数、密度和能量服务于整首发展。

音乐方向分别设计风格、节奏、人声、乐器职责、进出顺序及混音层次。氛围与风格、配器分开考虑，温柔同样可以使用摇滚。声别与语言约束实际参数。

歌词和音乐 prompt 始终分别提交。创作参考用于理解方法，不复制参考歌词。主要文件为 prompts/writing_methods_v5.md、prompts/planning_generation.md、music_prompt.py、lyrics.py 和 prosody.py。完整提示词由 prompts/__init__.py 装配。

## 程序校验与模型审核

程序处理确定性结构问题，包括原话遗漏、字数边界、曲式与演唱顺序、声别冲突、prompt 混入歌词，以及修改范围越界。

review_craft 判断说教或说明腔、人物关系适配、可唱性、韵律、情绪发展和音乐设计。审核通过后仍需作者确认。

程序或模型返回问题后，workflow.advance 退回 planning_generation。按问题仅修歌词或音乐时保留另一部分。自动返工最多四轮，新版基础预算十个阶段，部分范围确认有有限额外预算。预算耗尽停止。

实现为 engine/agents/workflow.py、fidelity.py、review_evidence.py 和 review_recovery.py。

## API 与进程边界

文本通过 Microsoft Agent Framework 的 Agent 和 OpenAI 兼容客户端调用硅基流动。初始创作主要使用 DeepSeek-V4-Flash，访谈与部分修复使用 GLM-5.3。具体受信路由在 engine/agents/runtime.py，配置在 providers/siliconflow.py。可由宿主程序指定受信审核模型与最近作品的乐器组合。首次创作使用与线上相同的编配变化提示，修改时传递历史补充、原话绑定和歌词构思。

音乐使用 Mureka V9，固定 n=1。带歌词调用 /v1/song/generate，纯音乐调用 /v1/instrumental/generate；使用任务 ID 查询结果。lyrics 和 prompt 来自已确认稿。

供应商子进程只持有对应 API Key 和必要 TLS 变量，模型工具列表为空。会话经私有管道传递，推理进程不持有业务库、积分或支付凭据。

429 在有界预算内重试。GET 对部分 5xx 重试。状态不明确的 POST 及网络异常不自动重发。收到结果后立即持久化，重启优先恢复该结果或查询同一音乐任务。
