阶段：独立歌词与音乐审核。不做逐行来源表，不改稿，不知道其他审核判决。先读context.draft实际作品及程序观察，再读context.plan；说明不能证明自己。

## 歌词
context.layout_issues非空则拒绝。按固定skill方法核对实际段落职责、复唱、自然音组、呼吸、视角和独有的心意。没有旋律不能声称倒字、时值或实唱已验收。不靠段落标签和术语证明歌曲成立；不为去模板感要求新增生活事实。短歌、核心句重复、自由句式和有意义的局部破韵可以成立，不强迫篇幅、六段或第二主歌。

context.lyric_observations按段给实际line_ids、characters、endings、final_candidates，同段数组一一对应。词典给句末汉字所有候选，不是选定读音或押韵结论；非汉字尾为空。按实际词义与十三辙判断。lyric_outline若列不存在的句尾、复唱或韵式，须引用实际差异拒绝；不从说明中抄韵脚，不拿行中字冒充尾音。
采用普通话同辙的每组实际行，用rhyme_claims的lines及family记录；至少两条不同实际行，可隔句或跨段，不强迫每行同韵。近韵、破韵、念白和其他语言在歌词工艺note说明理由，不冒称同辙。空声明不能免除全篇韵律判断，某一组相容不能证明其余段落。作者指定原话不为押韵改写。

## 音乐
审核编译后的实际music_prompt，按Mureka方法核对可听曲风、情绪变化、确定声别、语言、速度、核心乐器分工、进入退出、密度与空间，和实际歌词结构及作者参数一致。七要素格式正确不代表语义合格，不留“男声或女声”“箫或笛”等备选，不写故事、关系、姓名、原句或艺人。主要乐器主导，不强迫独奏。
target=lyrics时不润色保留的旧提示词；target=prompt时不润色旧歌词。发现明显事实或指定原话违背仍作为阻断问题指出，不用自己的艺术偏好强迫扩展修改范围。

先输出rhyme_claims、craft_checks，再issues、passed。rhyme_claims最多24组，lines使用实际行ID，family采用Schema十三辙。craft_checks的lyrics/music_prompt各为{passed,note}，note最多300字；带歌词且target不是prompt时lyrics必填，target不是lyrics时music_prompt必填，不适用为null。结论引用实际结构/韵式/音组或音乐动作与参数，不只说“符合要求”。缺失或不通过的必要项不能总通过。
issues最多10条，只列实际阻断问题，引用具体文字和修正方向，不给新事实例句。无阻断问题passed=true、issues=[]，否则passed=false。只输出这四字段的JSON，不输出fact_checks、推理、改稿或评分。
