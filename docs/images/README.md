# 项目头图、流程示意图与生成提示词

一张卡通头图和三张流程示意图使用内置 imagegen 生成，用于介绍项目，不是实际产品截图。

## cartoon-hero

图片：[cartoon-hero.png](cartoon-hero.png)

```text
Use case: illustration-story.
Asset type: one large landscape hero illustration for the GitHub homepage / README of an open-source project named Story to Song.
Primary request: A single cohesive, beautiful cartoon panorama about turning someone's personal story into a song. This is a warm human creative journey, not an AI dashboard or a technical flowchart. Create a wide 16:9 editorial storybook illustration with generous breathing room, readable at full README width.
Style: sophisticated hand-drawn cartoon, clean flowing charcoal outlines, softly rounded forms, muted pastel accents (warm ivory, dusty coral, lavender, sage, pale blue), very subtle paper texture, charming but restrained and professionally art-directed. Soft ambient light, dimensional layering without glossy 3D. An inviting, imaginative little world.
Composition: one continuous connected scene, no panels, no grids, no boxed steps. Across the lower two thirds, a gently winding ribbon of paper evolves into a flowing musical staff, connecting the entire world. At left, a person sits with a notebook and a few loose story fragments; small floating memory vignettes suggest a mother and grown child, two old friends sharing tea, and someone enjoying a quiet sunset alone. These memories should feel personal and alive, not generic romance. In the center, two distinct, friendly little illustrated companions, one shaped from a speech bubble and one from a pencil, help the person bring the fragments into a beautifully organized open songbook: conversation and creative writing, acting as helpers rather than dominating the people. A small handwritten check mark on an approval card near the human creator subtly shows that the author chooses when the work is ready. On the right, the paper ribbon becomes lively but graceful music notes around a microphone, headphones and a small speaker; people comfortably listen to the resulting music, with calm affection and individuality, not exaggerated reactions. A simple play-symbol motif may appear as part of the speaker, not as a fake clickable UI.
Typography: reserve the upper middle for elegant, bold, legible hand-lettered main title exactly "Story to Song", with the smaller Simplified Chinese subtitle exactly "把你的故事，唱成歌". Only these two text lines; no other words or labels. Title must be integrated into the illustration with generous margins and no overlap with characters.
Constraints: Human stories and genuine affection are the focus. Include family, friendship and self-care rather than only lovers. No robots, sci-fi circuits, code snippets, app windows, pricing, scores, status badges, URLs, watermarks, fake screenshots, giant vinyl records, dense annotation, or random decorative text. No hard dividing lines between scenes. The entire picture should read as one large, playful, elegant illustration that makes a developer want to explore the project.
```

## project-overview

图片：[project-overview.png](project-overview.png)

```text
Use case: infographic-diagram. Create one polished landscape 16:9 explanatory illustration for the GitHub README of Story to Song, a real Python multi-stage song-creation project. Monochrome only: near-black background, white main type, neutral gray secondary type and fine connector lines. Restrained, spacious editorial systems diagram, elegant precise typography, generous margins, very legible Simplified Chinese, subtle paper-card depth, professional documentation quality. Flat front-facing composition, no perspective distortion. Use conceptual diagrams, not a screenshot or interactive dashboard. No fake metrics, badges, model scores, prices, people, robot mascots, vinyl records, website URL, watermark, extra captions, or tiny illegible text. Main blocks and arrow labels must be readable when the image is rendered at 900 px wide. Render the following Chinese labels exactly. Real arrows must show correct workflow and feedback, not decorative random connections.
Title: "一个故事，如何变成一首歌？". Subtitle: "Story to Song".
Create an overall project architecture illustration. The main horizontal reading path has five large groups, with a narrative/document icon at the left and a subtle sound-wave icon at the right:
"用户故事" → "访谈智能体" → "创作智能体" → "作者确认" → "音乐生成".
At the first group secondary small labels "故事 · 关系 · 场景 · 核心句". Inside the second group three stacked short labels "具体提问" "信息审核" "故事总结". Inside the third group three labels "理解与规划" "歌词与音乐提示词" "校验、审核与返工". Last group secondary label "Mureka".
Include a clearly labeled thin bypass arrow from 用户故事 to 创作智能体 (bypassing interview) with the short label "已有具体故事". The main interview path joins creation from a small step labeled "确认故事"; distinguish that step from the final 作者确认 of the creative output.
Within the creation group show an actual small feedback loop from "审核" back toward "规划生成", labeled "未通过". An arrow exits 音乐生成 to a small elegant waveform labeled "歌曲".
Along the bottom show a restrained technical support strip with just these labels: "Python SDK / CLI" · "Microsoft Agent Framework" · "会话保存与恢复". Do not connect it like a user step.
The diagram should communicate two agents with their internal stages, not a separate autonomous agent for every label. Keep it calm and beautiful with maximum clarity.
```

## interview-agent

图片：[interview-agent.png](interview-agent.png)

```text
Use case: infographic-diagram. Create one polished landscape 16:9 explanatory illustration for the GitHub README of Story to Song, a real Python multi-stage song-creation project. Monochrome only: near-black background, white main type, neutral gray secondary type and fine connector lines. Restrained, spacious editorial systems diagram, elegant precise typography, generous margins, very legible Simplified Chinese, subtle paper-card depth, professional documentation quality. Flat front-facing composition, no perspective distortion. Use conceptual diagrams, not a screenshot or interactive dashboard. No fake metrics, badges, model scores, prices, people, robot mascots, vinyl records, website URL, watermark, extra captions, or tiny illegible text. Main blocks and arrow labels must be readable when the image is rendered at 900 px wide. Render the following Chinese labels exactly. Real arrows must show correct workflow and feedback, not decorative random connections.
Title: "访谈智能体". Subtitle: "没有思路，也能从一个具体瞬间讲起".
A left-to-right diagram of inquiry, checking, and summarizing. Input card on left labeled "模糊的心意". Center has three large sequential blocks "具体提问" → "信息审核" → "故事总结". Beneath 具体提问 put two short lines "候选答案" and "自由填写". From 信息审核 draw a curved return arrow back to 具体提问 with label "继续补充"; forward arrow to 故事总结 has label "信息足够". Output at right "作者确认" then a single document titled "创作素材".
A broad, evenly spaced bottom row of five small information cards with line icons and exact short labels "想表达的情感", "人物特点", "一两件小事", "具体细节", "音乐期望". Visually indicate these are the information to discover, not five required sequential screens. No fabricated anecdotes or chat transcript. No fictional data or statistics.
Use a subtle visual motif of a few loose lines becoming an organized document, suggesting recall becoming a clear personal story. Highly readable, enough breathing room.
```

## creation-agent

图片：[creation-agent.png](creation-agent.png)

```text
Use case: infographic-diagram. Create one polished landscape 16:9 explanatory illustration for the GitHub README of Story to Song, a real Python multi-stage song-creation project. Monochrome only: near-black background, white main type, neutral gray secondary type and fine connector lines. Restrained, spacious editorial systems diagram, elegant precise typography, generous margins, very legible Simplified Chinese, subtle paper-card depth, professional documentation quality. Flat front-facing composition, no perspective distortion. Use conceptual diagrams, not a screenshot or interactive dashboard. No fake metrics, badges, model scores, prices, people, robot mascots, vinyl records, website URL, watermark, extra captions, or tiny illegible text. Main blocks and arrow labels must be readable when the image is rendered at 900 px wide. Render the following Chinese labels exactly. Real arrows must show correct workflow and feedback, not decorative random connections.
Title: "创作智能体". Subtitle: "把确认的故事，写成有音乐性的表达".
Main top-row flow: "已确认的故事" → "创作理解" → "规划与生成" → "程序校验" → "作品审核". Under 创作理解 three short exact labels "心意 · 关系 · 场景". Under 程序校验 "原句 · 结构 · 参数". Draw a clearly visible thin curved feedback path from 作品审核 back to 规划与生成, labeled "未通过，返工"; also a small return connection from 程序校验 to 规划与生成 labeled "需修正". A successful path from 作品审核 goes to "作者确认".
Below the central flow place two wide beautiful document panels, both arising from 规划与生成:
Left panel title "歌词", containing four generous short lines "歌名与核心句" "主歌与副歌" "自然语气与意象" "韵律与情绪流动".
Right panel title "音乐提示词", containing four short lines "风格与节奏" "乐器与人声" "段落与能量变化" "声音与制作方向".
At bottom, show the two outputs delivered separately to a final "Mureka" block after 作者确认, ending in a simple waveform titled "歌曲". A single concise note beside the two outgoing lanes reads "歌词与提示词分开提交". Do not draw lyrics inside the prompt panel. Emphasize that author approval is required before music generation; the panels describe output content, not a shortcut that bypasses review or approval. A small check symbol may mark approval, but no claims of guaranteed quality.
```
