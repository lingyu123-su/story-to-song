# 接入与恢复

## Python 会话接口

所有操作放在 session_lock(directory) 内。每个目录表示一次创作。

| 方法 | 输入 | 结果 |
| --- | --- | --- |
| start(direction, interview=False) | 输入对象 | 创建会话 |
| run() | 无 | 运行到问题、总结或审核完成 |
| answer(text="", option=None) | 自由文字、可选索引 | 确认当前回答 |
| confirm_brief(story=None) | 可选的编辑后总结 | 准备作词 |
| revise(instruction, target="all") | 修改指令与范围 | 保存上一版，开始新版本 |
| approve() | 无 | 固定已通过稿 |
| generate() | 无 | 提交音乐任务 |
| poll() | 无 | 查询已提交任务 |
| state | 属性 | 私有完整状态 |

CLI 的选项从 1 开始，Python 接口从 0 开始。访谈允许选项和文字并用，创作追问填写文字时以自由文字为准。

## 输入字段

examples/story.json 是完整合成案例，examples/interview.json 是访谈启动配置。省略的可选参数由 workflow.DEFAULTS 补齐，选项由 engine/creations/direction.py 定义。

重要字段为 love_moment、lyric_message、recipient、relationship、occasion、expression_tone、music_mode、lyric_language、vocal_type。关系或场景选 other 时，可填写 relationship_custom、occasion_custom。更多语境可直接写进故事。

## 自定义供应商

Gateway.invoke(message) 接收固定消息并返回结构化结果。将自定义实例传入 SongWorkflow(directory, gateway=your_gateway) 即可接入自己的传输和用量记录。

文本路由在 engine/agents/runtime.py，适配其他模型时需核对结构化输出、推理参数和缓存协议。音乐供应商需提供提交和查询操作，保留歌词与方向分离及任务 ID。

当前 Gateway 使用固定硅基流动和 Mureka 地址，从环境变量读取密钥。不会自动加载 .env。

## 请求中断

请求前保存 pending，收到响应先写完整结果，再提交阶段变化。收到结果后中断时，下一次 continue 或 generate 复用已保存响应。

没有确认结果的超时或崩溃停止自动重发。应在供应商后台确认是否受理。若取得歌曲任务 ID，维护者可备份检查点，核对供应商任务后恢复 music_task_id 和 music_pending 状态。当前没有自动检索失落任务的供应商 API。

music_pending 阶段用 wait。临时查询网络异常在等待预算内继续查询原任务。结束等待仍保留原任务，可再次 wait。明确失败保留 music_failed，后续通过 revise 重新创作与确认。

## 私有数据与部署

runs 保存故事、回答、歌词、方向及供应商结果。目录 0700、文件 0600，原子写入。不得放入静态托管或提交仓库。音频链接可能有供应商有效期，需要长期保存时由应用的受控存储处理。

当前是本地 SDK 和 CLI。接入多人公网服务时，需要身份、每用户会话授权、全局配额、跨会话并发控制和队列。会话文件锁仅保护同一个目录。

模型通过与作者认可分别保留，调用者应根据 phase 渲染确认界面，并只向本人返回私有内容。

## 与线上宿主对齐

SongWorkflow 构造函数可接收 review_model_id 和 recent_instruments。前者只能使用受信模型白名单，后者传入该作者最近作品的乐器组合。缺少历史作品时使用空列表，默认审核模型为 DeepSeek-V4-Flash，与此次验收的线上设置相同。

独立项目按固定提示词使用流式文本响应，作者首道情感题在本地生成。修改时继续传递补充信息、歌词构思和核心句绑定。相同用户信息与编配起点下，本轮已用线上镜像核对应用生成的逐阶段消息。
