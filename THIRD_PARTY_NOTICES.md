# 第三方来源

创作核心从 heartgift Python 实现抽取，独立命名空间为 story_to_song.engine。来源文件哈希见 docs/extraction.json。

提示词使用以下 MIT 开源创作方法的适配和归纳。

- [music-composition-skills](https://github.com/jtydhr88/music-composition-skills)
- [lyric-writing-skills](https://github.com/jtydhr88/lyric-writing-skills)

保留的原作者许可证、声明和版本清单位于 src/story_to_song/engine/agents/prompts/composition/。清单记录上游来源版本，不代表全部上游目录随项目分发。来源著作和引用归属见该目录 NOTICE。

Microsoft Agent Framework、OpenAI Python SDK、httpx、httpx2、Pydantic 和 pypinyin 通过包管理器安装，各自适用原有许可证。

硅基流动与 Mureka 是 API 供应商。API Key 由使用者配置，调用适用供应商的服务、计费和生成内容使用条款。MIT 许可证不替代供应商关于歌曲权利的约定。
